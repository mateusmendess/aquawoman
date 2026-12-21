from decimal import Decimal

from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse, HttpResponseBadRequest
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Prefetch
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from apps.produtos.models import Produto
from .carrinho import Carrinho
from .estoque import EstoqueInsuficiente, reservar
from . import google_maps
from .endereco import fora_da_cidade, linhas_do_endereco, montar_endereco, outra_cidade
from .models import Pedido, ItemPedido, rotulo_pagamento
from .pix import codigo_do_pedido, pix_configurado, qr_svg
from .whatsapp import link_do_mapa, link_whatsapp, mensagem_whatsapp
from django.conf import settings
from django.utils import timezone
from django.utils.html import escape
from apps.clientes.models import Cliente
from apps.clientes.sessao import cliente_da_sessao, login_cliente_required
from django.http import JsonResponse
from functools import wraps
import json
import logging
import re
import threading
import time
import uuid
import resend

logger = logging.getLogger(__name__)

AVISOS_NA_SESSAO = 'avisos_carrinho'  # ajustes feitos no checkout, para o carrinho mostrar no topo
POUCAS_UNIDADES = 5  # estoque até aqui: o carrinho mostra "últimas N unidades"


def _mensagens_de_ajuste(carrinho):
    # Lê o carrinho (preço e estoque atuais) e diz o que saiu ou foi ajustado.
    carrinho.itens()
    saiu = [f'{nome or "Um produto"} saiu do carrinho: indisponível.' for nome in carrinho.removidos]
    return saiu + [f'Quantidade de {nome} ajustada ao estoque.' for nome in carrinho.ajustados]


def _avisar_ajustes(request, carrinho):
    for texto in _mensagens_de_ajuste(carrinho):
        messages.info(request, texto)


def _contexto_carrinho(request, carrinho):
    """O que o carrinho (página e pedaço trocado pelo htmx) precisa para se desenhar."""
    avisos = request.session.pop(AVISOS_NA_SESSAO, []) + _mensagens_de_ajuste(carrinho)
    return {
        'carrinho': carrinho,
        'total': carrinho.total(),
        'quantidade_total': len(carrinho),
        'avisos_carrinho': avisos,
        'poucas_unidades': POUCAS_UNIDADES,
    }


def _itens_do_carrinho(request, carrinho):
    """Pedaço trocado pelo htmx; o evento mantém o contador do cabeçalho em dia."""
    response = render(request, 'pedidos/partials/itens_carrinho.html', _contexto_carrinho(request, carrinho))
    response['HX-Trigger'] = f'{{"atualizarContador": "{len(carrinho)}"}}'
    return response


def carrinho_detalhe(request):
    return render(request, 'pedidos/carrinho.html', _contexto_carrinho(request, Carrinho(request)))

QUANTIDADE_MAXIMA_POR_PEDIDO = 99


def _quantidade_do_post(request):
    """Quantidade enviada ao adicionar (padrão 1 se o campo não vier). Só inteiro de 1 a 99; senão None."""
    if 'quantidade' not in request.POST:
        return 1
    texto = request.POST['quantidade'].strip()
    if not (texto.isascii() and texto.isdigit()):
        return None
    quantidade = int(texto)
    return quantidade if 1 <= quantidade <= QUANTIDADE_MAXIMA_POR_PEDIDO else None


@require_POST
def carrinho_adicionar(request, produto_id):
    carrinho = Carrinho(request)
    produto = get_object_or_404(Produto, id=produto_id, ativo=True)
    pedida = _quantidade_do_post(request)
    if pedida is None:
        return HttpResponseBadRequest('Quantidade inválida.')
    coube = carrinho.adicionar(produto, pedida)
    quantidade = len(carrinho)
    response = HttpResponse(f'''
        <span id="carrinho-contador"
              class="absolute -top-2 -right-2 bg-marinho text-white ring-2 ring-white text-xs font-bold w-5 h-5 rounded-full flex items-center justify-center">
            {quantidade}
        </span>
    ''', status=200 if coube else 409)
    eventos = {'atualizarContador': str(quantidade)}
    if not coube:
        # Acima do estoque não é erro: o carrinho ficou no máximo e o cliente é avisado (main.js mostra o aviso).
        if produto.estoque <= 0:
            eventos['avisoCarrinho'] = 'Produto sem estoque.'
        else:
            unidades = f'{produto.estoque} unidade' + ('' if produto.estoque == 1 else 's')
            eventos['avisoCarrinho'] = f'Só há {unidades} em estoque; o carrinho ficou com o máximo.'
    response['HX-Trigger'] = json.dumps(eventos)  # ensure_ascii: acentos viram \uXXXX, seguro num cabeçalho
    return response

@require_POST
def carrinho_remover(request, produto_id):
    carrinho = Carrinho(request)
    produto = get_object_or_404(Produto, id=produto_id)
    carrinho.remover(produto)
    return _itens_do_carrinho(request, carrinho)

@require_POST
def carrinho_atualizar(request, produto_id):
    carrinho = Carrinho(request)
    produto = get_object_or_404(Produto, id=produto_id)
    try:
        quantidade = int(request.POST.get('quantidade', '').strip())
    except ValueError:
        return HttpResponseBadRequest('Quantidade inválida.')
    if quantidade < 0:
        return HttpResponseBadRequest('Quantidade inválida.')
    carrinho.definir_quantidade(produto, quantidade)
    return _itens_do_carrinho(request, carrinho)

def enviar_email_pedido(pedido):
    itens_texto = ''
    for item in pedido.itens.all():
        itens_texto += f'<li>{escape(item.produto.nome)} x{item.quantidade} — R$ {item.subtotal():.2f}</li>'

    recebimento = pedido.get_forma_recebimento_display()
    # Tudo que o cliente digitou passa por escape(): texto com < > não vira HTML no e-mail da loja.
    extras = ''
    if pedido.troco_para is not None:
        extras += f'<p><strong>Troco para:</strong> R$ {pedido.troco_para:.2f}</p>'
    if pedido.observacao:
        extras += f'<p><strong>Observação:</strong> {escape(pedido.observacao)}</p>'

    # Só números já validados entram no link: nada digitado pelo cliente.
    link = link_do_mapa(pedido)
    localizacao = f'<p><strong>Localização:</strong> <a href="{link}">{link}</a></p>' if link else ''

    html = f'''
    <h2>🛒 Novo pedido #{pedido.id} — Aquawoman</h2>
    <p><strong>Cliente:</strong> {escape(pedido.nome)}</p>
    <p><strong>Telefone:</strong> {escape(pedido.telefone)}</p>
    <p><strong>Recebimento:</strong> {recebimento}</p>
    <p><strong>Endereço:</strong> {escape(pedido.endereco)}</p>
    {localizacao}
    <p><strong>Pagamento:</strong> {pedido.rotulo_pagamento}</p>
    {extras}
    <h3>Produtos:</h3>
    <ul>{itens_texto}</ul>
    <p><strong>Total: R$ {pedido.total:.2f}</strong></p>
    <br>
    <a href="https://aquawoman.up.railway.app/painel/">Acessar o painel</a>
    '''

    def enviar():
        try:
            resend.api_key = settings.RESEND_API_KEY
            resend.Emails.send({
                "from": "Aquawoman <onboarding@resend.dev>",
                "to": [settings.EMAIL_DESTINATARIO],
                "subject": f"🛒 Novo pedido #{pedido.id} — Aquawoman",
                "html": html,
            })
            print(f"Email enviado para pedido #{pedido.id}")
        except Exception as e:
            print(f"ERRO ao enviar email pedido #{pedido.id}: {e}")
            import traceback
            traceback.print_exc()

    thread = threading.Thread(target=enviar)
    thread.daemon = True
    thread.start()

OPCOES_PAGAMENTO = [
    # (valor, ícone, detalhe na etapa 2, texto na revisão)
    ('pix_agora', 'qrcode', 'Você recebe o código depois de finalizar', 'O código Pix aparece na próxima tela.'),
    ('dinheiro', 'cash', 'Precisa de troco? Diga na próxima tela', 'Você paga em dinheiro ao receber.'),
    ('cartao', 'credit-card', 'Débito ou crédito na maquininha', 'Você paga na maquininha ao receber.'),
    ('pix', 'qrcode', 'Paga quando receber', 'Você faz o Pix ao receber.'),
]
OBSERVACAO_MAXIMA = 300
LIMITES_ENDERECO = {'rua': 120, 'numero': 10, 'complemento': 60, 'bairro': 80, 'referencia': 120, 'cidade': 60}
ETAPA_DO_CAMPO = {'pagamento': 2, 'troco_para': 3, 'observacao': 3}  # os demais são da etapa 1

# Ponto do mapa: caixa grande em volta do Brasil, só para barrar lixo. Nunca decide preço, estoque ou cidade.
LIMITES_LATITUDE = (Decimal('-34'), Decimal('6'))
LIMITES_LONGITUDE = (Decimal('-74'), Decimal('-28'))
ERRO_PONTO = 'O ponto marcado no mapa não é válido. Escolha o endereço de novo.'
_COORDENADA = re.compile(r'-?[0-9]{1,3}(\.[0-9]{1,20})?')


def _ler_coordenada(texto, limites):
    """Número decimal dentro dos limites, com 6 casas. None se não for."""
    if not _COORDENADA.fullmatch(texto):
        return None
    valor = Decimal(texto)
    if not limites[0] <= valor <= limites[1]:
        return None
    return valor.quantize(Decimal('0.000001'))


def _ponto_da_conta(cliente):
    """Ponto salvo na conta como texto (latitude, longitude); vazio se faltar ou for inválido."""
    if cliente.latitude is None or cliente.longitude is None:
        return '', ''
    latitude = _ler_coordenada(str(cliente.latitude), LIMITES_LATITUDE)
    longitude = _ler_coordenada(str(cliente.longitude), LIMITES_LONGITUDE)
    if latitude is None or longitude is None:
        return '', ''
    return str(latitude), str(longitude)


def _formas_aceitas():
    """Formas que o checkout oferece e aceita agora ("Pix agora" só com a chave configurada)."""
    return [o[0] for o in OPCOES_PAGAMENTO if o[0] != 'pix_agora' or pix_configurado()]


def _linha(post, campo):
    """Texto de uma linha: sem caractere nulo (o PostgreSQL recusa) e sem espaços sobrando."""
    return ' '.join(post.get(campo, '').replace('\x00', '').split())


def _ler_dinheiro(texto):
    """Lê "200", "200,00", "200.00", "R$ 200" ou "1.200,50". None se não for um valor."""
    texto = re.sub(r'^R\$\s*', '', texto.strip(), flags=re.IGNORECASE)
    if re.fullmatch(r'[0-9]{1,3}(\.[0-9]{3})+(,[0-9]{1,2})?', texto):
        texto = texto.replace('.', '')
    elif not re.fullmatch(r'[0-9]{1,8}([.,][0-9]{1,2})?', texto):
        return None
    valor = Decimal(texto.replace(',', '.'))
    return valor if valor < Decimal('100000000') else None  # cabe na coluna (10 dígitos, 2 casas)


def _telefone_valido(telefone):
    digitos = re.sub(r'[^0-9]', '', telefone)
    return len(digitos) in (10, 11) or (len(digitos) in (12, 13) and digitos.startswith('55'))


def _valores_iniciais(cliente):
    usar_salvo = bool(cliente.endereco.strip())
    latitude, longitude = _ponto_da_conta(cliente) if usar_salvo else ('', '')
    return {
        'latitude': latitude,
        'longitude': longitude,
        'nome': cliente.nome,
        'telefone': cliente.telefone,
        'recebimento': 'entrega',
        'usar_endereco_salvo': usar_salvo,
        'rua': '', 'numero': '', 'complemento': '', 'bairro': '', 'referencia': '',
        'cidade': settings.LOJA['cidade'],
        'salvar_endereco': True,
        'pagamento': _formas_aceitas()[0],
        'troco_para': '',
        'observacao': '',
    }


def ler_endereco_novo(post):
    """Endereço que vem do componente (checkout e Editar dados): devolve (valores, dados, erros).

    `valores` volta para a tela como foi digitado; `dados` é {endereco, latitude, longitude} para gravar."""
    erros = {}
    valores = {campo: _linha(post, campo) for campo in (*LIMITES_ENDERECO, 'latitude', 'longitude')}
    faltando = {
        'rua': 'Informe a rua.',
        'numero': 'Informe o número (ou "s/n").',
        'bairro': 'Informe o bairro.',
        'cidade': 'Informe a cidade.',
    }
    for campo, limite in LIMITES_ENDERECO.items():
        # Só pontuação também conta como vazio.
        if campo in faltando and not re.search(r'\w', valores[campo]):
            erros[campo] = faltando[campo]
        elif len(valores[campo]) > limite:
            erros[campo] = f'Use no máximo {limite} caracteres.'
    endereco = montar_endereco(
        valores['rua'], valores['numero'], valores['bairro'], valores['cidade'], valores['referencia'],
        valores['complemento'],
    )
    if 'cidade' not in erros and not entrega_no_endereco(endereco):
        erros['cidade'] = erro_fora_da_cidade()
    latitude, longitude, erro_do_ponto = _ler_ponto(valores)
    if erro_do_ponto:
        erros['ponto'] = erro_do_ponto
    return valores, {'endereco': endereco, 'latitude': latitude, 'longitude': longitude}, erros


def _ler_ponto(valores):
    """(latitude, longitude, erro). O ponto é opcional: vazio não é erro."""
    if not (valores['latitude'] or valores['longitude']):
        return None, None, ''
    latitude = _ler_coordenada(valores['latitude'], LIMITES_LATITUDE)
    longitude = _ler_coordenada(valores['longitude'], LIMITES_LONGITUDE)
    if latitude is None or longitude is None:
        return None, None, ERRO_PONTO
    return latitude, longitude, ''


def entrega_no_endereco(endereco):
    """False se a loja só entrega na cidade dela (settings.LOJA) e o endereço é de outra."""
    return not (settings.LOJA['entrega_so_na_cidade'] and fora_da_cidade(endereco))


def erro_fora_da_cidade():
    return f"Ainda não entregamos neste local. Entregamos só em {settings.LOJA['cidade']}."


def contexto_endereco(cliente, valores, erros):
    """O que o componente de endereço (templates/partials/endereco.html) precisa para se desenhar."""
    salvo = cliente.endereco.strip()
    latitude, longitude = _ponto_da_conta(cliente) if salvo else ('', '')
    tem_mapa = settings.GOOGLE_MAPS_CHAVE_NAVEGADOR and settings.GOOGLE_MAPS_CHAVE_SERVIDOR
    return {
        # Só a chave do navegador. Sem as duas não há mapa nem busca: a tela já nasce no modo "digitar".
        'chave': settings.GOOGLE_MAPS_CHAVE_NAVEGADOR if tem_mapa else '',
        'salvo': linhas_do_endereco(salvo) if salvo else None,
        'salvo_latitude': latitude,
        'salvo_longitude': longitude,
        'valores': valores,
        'erros': erros,
        'com_erro': any(campo in erros for campo in (*LIMITES_ENDERECO, 'ponto')),
    }


def _validar_checkout(post, cliente, total):
    """Confere no servidor tudo o que veio do formulário.

    Devolve (valores, dados, guardar_endereco, erros): `valores` volta para a tela como foi digitado,
    `dados` são os campos do Pedido e `erros` é {campo: mensagem}, na ordem da tela."""
    erros = {}
    valores = {campo: _linha(post, campo) for campo in ('nome', 'recebimento', *LIMITES_ENDERECO, 'pagamento')}
    valores['telefone'] = post.get('telefone', '').replace('\x00', '').strip()
    valores['troco_para'] = post.get('troco_para', '').replace('\x00', '').strip()
    # O navegador envia cada quebra de linha como dois caracteres; o limite conta como a pessoa vê.
    valores['observacao'] = post.get('observacao', '').replace('\x00', '').replace('\r\n', '\n').strip()
    valores['salvar_endereco'] = 'salvar_endereco' in post
    valores['latitude'] = _linha(post, 'latitude')
    valores['longitude'] = _linha(post, 'longitude')
    salvo = cliente.endereco.strip()
    valores['usar_endereco_salvo'] = post.get('usar_endereco_salvo') == '1' and bool(salvo)

    endereco = ''
    endereco_novo = False
    latitude = longitude = None  # na retirada os campos do ponto são ignorados
    if valores['recebimento'] == 'retirada':
        endereco = 'Retirada na loja'
    elif valores['recebimento'] != 'entrega':
        erros['recebimento'] = 'Escolha entre entrega em casa e retirada na loja.'
    elif valores['usar_endereco_salvo']:
        endereco = salvo  # relido da conta: texto de endereço que venha no POST é ignorado
        if not entrega_no_endereco(salvo):
            erros['endereco'] = erro_fora_da_cidade()
        latitude, longitude, erro_do_ponto = _ler_ponto(valores)
        if erro_do_ponto:
            erros['ponto'] = erro_do_ponto
    else:
        endereco_novo = True
        _, novo, erros_do_endereco = ler_endereco_novo(post)
        endereco, latitude, longitude = novo['endereco'], novo['latitude'], novo['longitude']
        erros.update(erros_do_endereco)

    max_nome = Pedido._meta.get_field('nome').max_length
    max_telefone = Pedido._meta.get_field('telefone').max_length
    if not valores['nome']:
        erros['nome'] = 'Informe seu nome.'
    elif len(valores['nome']) > max_nome:
        erros['nome'] = f'O nome pode ter no máximo {max_nome} caracteres.'
    if not valores['telefone']:
        erros['telefone'] = 'Informe seu WhatsApp.'
    elif not _telefone_valido(valores['telefone']) or len(valores['telefone']) > max_telefone:
        erros['telefone'] = 'Confira o WhatsApp: use o DDD e o número, como (94) 9 0000-0000.'

    if valores['pagamento'] not in _formas_aceitas():
        erros['pagamento'] = 'Escolha uma forma de pagamento válida.'

    troco = None
    if valores['pagamento'] == 'dinheiro' and valores['troco_para']:
        troco = _ler_dinheiro(valores['troco_para'])
        if troco is None:
            erros['troco_para'] = 'Confira o valor do troco. Exemplo: 200,00.'
        elif troco < total:
            erros['troco_para'] = 'O troco precisa ser para um valor igual ou maior que o total do pedido.'
    if len(valores['observacao']) > OBSERVACAO_MAXIMA:
        erros['observacao'] = f'A observação pode ter no máximo {OBSERVACAO_MAXIMA} caracteres.'

    dados = {
        'nome': valores['nome'],
        'telefone': valores['telefone'],
        'endereco': endereco,
        'forma_recebimento': valores['recebimento'],
        'forma_pagamento': valores['pagamento'],
        'troco_para': troco,
        'observacao': valores['observacao'],
        'latitude': latitude,
        'longitude': longitude,
    }
    guardar_endereco = endereco_novo and valores['salvar_endereco']
    return valores, dados, guardar_endereco, erros


def _render_checkout(request, carrinho, cliente, valores, erros=None):
    _avisar_ajustes(request, carrinho)
    erros = erros or {}
    formas = _formas_aceitas()
    endereco_salvo = cliente.endereco.strip()
    return render(request, 'pedidos/checkout.html', {
        'carrinho': carrinho,
        'total': carrinho.total(),
        'quantidade_total': len(carrinho),
        'valores': valores,
        'erros': erros,
        'etapa_inicial': min((ETAPA_DO_CAMPO.get(campo, 1) for campo in erros), default=1),
        'endereco_salvo': endereco_salvo,
        'endereco_componente': contexto_endereco(cliente, valores, erros),
        'link_como_chegar': 'https://www.google.com/maps/dir//'
                            f"{settings.LOJA['latitude']},{settings.LOJA['longitude']}",
        'endereco_salvo_fora': fora_da_cidade(endereco_salvo),
        'cidade_fora': bool(valores['cidade']) and outra_cidade(valores['cidade']),
        'opcoes_pagamento': [
            {
                'valor': valor, 'icone': icone, 'detalhe': detalhe, 'revisao': revisao,
                'rotulo': rotulo_pagamento(valor, valores['recebimento']),
                'rotulo_entrega': rotulo_pagamento(valor, 'entrega'),
                'rotulo_retirada': rotulo_pagamento(valor, 'retirada'),
            }
            for valor, icone, detalhe, revisao in OPCOES_PAGAMENTO if valor in formas
        ],
    })


@login_cliente_required
def checkout(request):
    carrinho = Carrinho(request)

    if len(carrinho) == 0:
        messages.error(request, 'Seu carrinho está vazio!')
        return redirect('produtos:lista')

    cliente = request.cliente

    # Lê preço, situação e estoque atuais (no POST, é o que vale para gravar).
    itens = carrinho.itens(recarregar=True)
    if not itens:
        request.session[AVISOS_NA_SESSAO] = _mensagens_de_ajuste(carrinho)
        messages.error(request, 'Nenhum item do seu carrinho está disponível agora.')
        return redirect('pedidos:carrinho')

    if request.method != 'POST':
        # Entrar no checkout não grava nada no cliente (a localização salva continua).
        valores = _valores_iniciais(cliente)
        if 'trocar' in request.GET:  # "Trocar" endereço sem JavaScript
            valores['usar_endereco_salvo'] = False
            valores['latitude'] = valores['longitude'] = ''  # o ponto era do endereço salvo
        return _render_checkout(request, carrinho, cliente, valores)

    total = sum((item['subtotal'] for item in itens), Decimal('0'))
    valores, dados, guardar_endereco, erros = _validar_checkout(request.POST, cliente, total)
    if erros:
        return _render_checkout(request, carrinho, cliente, valores, erros)

    if carrinho.removidos or carrinho.ajustados:
        request.session[AVISOS_NA_SESSAO] = _mensagens_de_ajuste(carrinho)
        messages.error(request, 'Seu carrinho mudou. Confira os itens antes de finalizar.')
        return redirect('pedidos:carrinho')

    try:
        with transaction.atomic():
            pedido = Pedido.objects.create(
                **dados,
                total=total,
                cliente_id=cliente.id,
            )
            for item in itens:
                ItemPedido.objects.create(
                    pedido=pedido,
                    produto=item['produto'],
                    quantidade=item['quantidade'],
                    preco_unitario=item['preco'],
                )
            # Trava os produtos e baixa o estoque; se faltar, nada do pedido é gravado.
            reservar(pedido)
            if guardar_endereco:
                # O ponto vai junto com o endereço; sem ponto, o do endereço antigo é apagado.
                Cliente.objects.filter(id=cliente.id).update(
                    endereco=dados['endereco'], latitude=dados['latitude'], longitude=dados['longitude']
                )
            transaction.on_commit(lambda: enviar_email_pedido(pedido))
    except EstoqueInsuficiente as erro:
        messages.error(request, str(erro))
        return redirect('pedidos:carrinho')

    # Só chega aqui se o pedido e todos os itens foram gravados.
    carrinho.limpar()
    return redirect('pedidos:confirmacao', pedido_id=pedido.id)


@login_cliente_required
def confirmacao(request, pedido_id):
    # Só o dono vê. Pedido de outra pessoa dá o mesmo 404 de um número que não existe.
    pedido = get_object_or_404(Pedido, id=pedido_id, cliente=request.cliente)
    aguardando = pedido.status == 'pendente'
    pix = pedido.forma_pagamento == 'pix_agora' and aguardando  # pago ou cancelado: não mostra mais o código
    codigo = codigo_do_pedido(pedido) if pix and pix_configurado() and pedido.total > 0 else ''
    return render(request, 'pedidos/confirmacao.html', {
        'pedido': pedido,
        'itens': pedido.itens.select_related('produto'),
        'aguardando': aguardando,
        'mostrar_pix': pix,
        'codigo_pix': codigo,
        'qr_pix': qr_svg(codigo) if codigo else '',
        'fora_da_cidade': pedido.forma_recebimento == 'entrega' and fora_da_cidade(pedido.endereco),
        'link_pedido': link_whatsapp(mensagem_whatsapp(pedido)),
    })

def get_progress_steps(status, forma_recebimento='entrega'):
    ordem = ['pendente', 'confirmado', 'em_entrega', 'entregue']
    icones = {
        'pendente': 'clock',
        'confirmado': 'check',
        'em_entrega': 'truck',
        'entregue': 'home',
    }
    if forma_recebimento == 'retirada':
        labels = {
            'pendente': 'Aguardando',
            'confirmado': 'Confirmado',
            'em_entrega': 'Pronto para retirar',
            'entregue': 'Retirado',
        }
    else:
        labels = {
            'pendente': 'Aguardando',
            'confirmado': 'Confirmado',
            'em_entrega': 'Em entrega',
            'entregue': 'Entregue',
        }
    try:
        idx_atual = ordem.index(status)
    except ValueError:
        idx_atual = -1

    steps = []
    for i, step in enumerate(ordem):
        steps.append({
            'label': labels[step],
            'icon': icones[step],
            'done': i < idx_atual,
            'active': i == idx_atual,
        })
    return steps


# Pedidos que ainda vão mudar de situação (o cartão deles se atualiza sozinho); entregue e cancelado são o histórico.
STATUS_EM_ANDAMENTO = ('pendente', 'confirmado', 'em_entrega')
ANTERIORES_POR_PAGINA = 10
ITENS_NO_RESUMO = 2


def _com_itens(consulta):
    """Traz os itens e os produtos junto com os pedidos (2 consultas no total, não importa quantos pedidos)."""
    itens = ItemPedido.objects.select_related('produto').order_by('id')
    return consulta.prefetch_related(Prefetch('itens', queryset=itens))


def _quando(criado_em):
    """"Hoje, 14:32", "Ontem, 09:10" ou a data."""
    momento = timezone.localtime(criado_em)
    dias = (timezone.localdate() - momento.date()).days
    if dias == 0:
        return f'Hoje, {momento:%H:%M}'
    if dias == 1:
        return f'Ontem, {momento:%H:%M}'
    return f'{momento:%d/%m/%Y}'


def _cartao(pedido):
    """Tudo que o cartão do pedido mostra, pronto: o cartão não faz consulta nenhuma por conta própria."""
    itens = list(pedido.itens.all())  # já vieram na consulta da lista (ver _com_itens)
    em_andamento = pedido.status in STATUS_EM_ANDAMENTO
    return {
        'pedido': pedido,
        'em_andamento': em_andamento,
        'progress_steps': get_progress_steps(pedido.status, pedido.forma_recebimento) if em_andamento else [],
        'quando': _quando(pedido.criado_em),
        'itens_resumo': itens[:ITENS_NO_RESUMO],
        'itens_a_mais': max(len(itens) - ITENS_NO_RESUMO, 0),
    }


@login_cliente_required
def meus_pedidos(request):
    do_cliente = Pedido.objects.filter(cliente=request.cliente)
    em_andamento = _com_itens(do_cliente.filter(status__in=STATUS_EM_ANDAMENTO)).order_by('-criado_em', '-id')
    anteriores = _com_itens(do_cliente.exclude(status__in=STATUS_EM_ANDAMENTO)).order_by('-criado_em', '-id')
    # Página que não existe (texto, 0, 99) vira a primeira ou a última: nunca dá erro.
    pagina = Paginator(anteriores, ANTERIORES_POR_PAGINA).get_page(request.GET.get('pagina'))
    cartoes_em_andamento = [_cartao(p) for p in em_andamento]
    cartoes_anteriores = [_cartao(p) for p in pagina]
    return render(request, 'pedidos/meus_pedidos.html', {
        'em_andamento': cartoes_em_andamento,
        'anteriores': cartoes_anteriores,
        'pagina': pagina,
        'sem_pedidos': not cartoes_em_andamento and not cartoes_anteriores,
    })


@login_cliente_required
def pedido_status(request, pedido_id):
    # Mesma regra da confirmação: de outro cliente, sem cliente ou inexistente dá o mesmo 404.
    pedido = get_object_or_404(_com_itens(Pedido.objects), id=pedido_id, cliente=request.cliente)
    return render(request, 'pedidos/partials/pedido_card.html', {'cartao': _cartao(pedido)})

# Endereço pelo Google Maps (pedido R3c). O navegador nunca fala com o Google sobre endereços: pede a estas rotas.
JANELA_DO_ENDERECO = 600  # segundos
TAMANHO_DA_BUSCA = (3, 200)
_ID_DO_LUGAR = re.compile(r'[A-Za-z0-9_-]{1,300}')


def _rota_de_endereco(limite):
    """Só GET e cliente logado (401); no máximo `limite` chamadas ao Google por sessão a cada 10 minutos (429).

    A view devolve a função que chama o Google, ou None se os parâmetros não servem (400). Falha do Google ou
    falta de chave vira 503 com `sem_mapa`: a tela passa a aceitar o endereço só digitado."""
    def decorador(view):
        @require_GET
        @never_cache
        @wraps(view)
        def wrapper(request):
            if cliente_da_sessao(request) is None:
                return JsonResponse({'erro': 'Entre na sua conta para buscar o endereço.'}, status=401)
            consulta = view(request)
            if consulta is None:
                return JsonResponse({'erro': 'Busca inválida.'}, status=400)

            if settings.GOOGLE_MAPS_CHAVE_SERVIDOR:
                chave, agora = f'limite_{view.__name__}', time.time()
                recentes = [hora for hora in request.session.get(chave, []) if agora - hora < JANELA_DO_ENDERECO]
                if len(recentes) >= limite:
                    return JsonResponse({'erro': 'Muitas buscas seguidas. Espere alguns minutos.'}, status=429)
                request.session[chave] = recentes + [agora]
            try:
                return JsonResponse(consulta(), safe=False)
            except google_maps.ErroGoogle as erro:
                # Só o tipo e o código: endereço, coordenadas, id e chave nunca vão para o log.
                logger.warning('%s: falha no Google Maps (%s, HTTP %s)', view.__name__, erro.tipo, erro.http)
                return JsonResponse({'erro': 'A busca e o mapa estão indisponíveis agora.', 'sem_mapa': True}, status=503)
        return wrapper
    return decorador


def _sessao_de_busca(request):
    """Token (UUID) que o navegador cria a cada busca; None se não for um UUID."""
    try:
        return str(uuid.UUID(request.GET.get('sessao', '')))
    except ValueError:
        return None


@_rota_de_endereco(limite=60)
def endereco_sugestoes(request):
    q, sessao = _linha(request.GET, 'q'), _sessao_de_busca(request)
    if sessao is None or not TAMANHO_DA_BUSCA[0] <= len(q) <= TAMANHO_DA_BUSCA[1]:
        return None
    return lambda: google_maps.sugestoes(q, sessao)


@_rota_de_endereco(limite=20)
def endereco_lugar(request):
    id_do_lugar, sessao = request.GET.get('id', ''), _sessao_de_busca(request)
    if sessao is None or not _ID_DO_LUGAR.fullmatch(id_do_lugar):
        return None
    return lambda: google_maps.lugar(id_do_lugar, sessao)


@_rota_de_endereco(limite=40)
def endereco_ponto(request):
    latitude = _ler_coordenada(request.GET.get('lat', ''), LIMITES_LATITUDE)
    longitude = _ler_coordenada(request.GET.get('lng', ''), LIMITES_LONGITUDE)
    if latitude is None or longitude is None:
        return None

    def consulta():
        achado = google_maps.endereco_do_ponto(latitude, longitude)
        # Sem cidade na resposta não dá para afirmar que é fora: a compra segue.
        fora = settings.LOJA['entrega_so_na_cidade'] and bool(achado['cidade']) and outra_cidade(achado['cidade'])
        return {**achado, 'fora_da_area': fora}
    return consulta
