from decimal import Decimal

from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse, HttpResponseBadRequest
from django.contrib import messages
from django.db import transaction
from django.views.decorators.http import require_POST
from apps.produtos.models import Produto
from .carrinho import Carrinho
from .estoque import EstoqueInsuficiente, reservar
from .endereco import fora_da_cidade, montar_endereco
from .models import Pedido, ItemPedido, rotulo_pagamento
from .pix import codigo_do_pedido, pix_configurado, qr_svg
from .whatsapp import link_whatsapp, mensagem_whatsapp
from django.conf import settings
from django.utils.html import escape
from apps.clientes.models import Cliente
from django.http import JsonResponse
import urllib.request
import urllib.parse
import json
import re
import threading
import resend

def login_cliente_required(view_func):
    def wrapper(request, *args, **kwargs):
        if not request.session.get('cliente_id'):
            request.session['next'] = request.path
            return redirect('clientes:login')
        return view_func(request, *args, **kwargs)
    return wrapper

def _avisar_ajustes(request, carrinho):
    # Lê o carrinho (preço e estoque atuais) e avisa o que saiu ou foi ajustado.
    itens = carrinho.itens()
    for nome in carrinho.removidos:
        messages.info(request, f'{nome or "Um produto"} saiu do carrinho: indisponível.')
    for nome in carrinho.ajustados:
        messages.info(request, f'Quantidade de {nome} ajustada ao estoque.')
    return itens

def carrinho_detalhe(request):
    carrinho = Carrinho(request)
    _avisar_ajustes(request, carrinho)
    context = {
        'carrinho': carrinho,
        'total': carrinho.total(),
        'quantidade_total': len(carrinho),
    }
    return render(request, 'pedidos/carrinho.html', context)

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
    return render(request, 'pedidos/partials/itens_carrinho.html', {
        'carrinho': carrinho,
        'total': carrinho.total(),
    })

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
    response = render(request, 'pedidos/partials/itens_carrinho.html', {
        'carrinho': carrinho,
        'total': carrinho.total(),
    })
    quantidade_total = len(carrinho)
    response['HX-Trigger'] = f'{{"atualizarContador": "{quantidade_total}"}}'
    return response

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

    html = f'''
    <h2>🛒 Novo pedido #{pedido.id} — Aquawoman</h2>
    <p><strong>Cliente:</strong> {escape(pedido.nome)}</p>
    <p><strong>Telefone:</strong> {escape(pedido.telefone)}</p>
    <p><strong>Recebimento:</strong> {recebimento}</p>
    <p><strong>Endereço:</strong> {escape(pedido.endereco)}</p>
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
LIMITES_ENDERECO = {'rua': 120, 'numero': 10, 'bairro': 80, 'referencia': 120, 'cidade': 60}
ETAPA_DO_CAMPO = {'pagamento': 2, 'troco_para': 3, 'observacao': 3}  # os demais são da etapa 1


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
    return {
        'nome': cliente.nome,
        'telefone': cliente.telefone,
        'recebimento': 'entrega',
        'usar_endereco_salvo': bool(cliente.endereco.strip()),
        'rua': '', 'numero': '', 'bairro': '', 'referencia': '',
        'cidade': settings.LOJA['cidade'],
        'salvar_endereco': True,
        'pagamento': _formas_aceitas()[0],
        'troco_para': '',
        'observacao': '',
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
    salvo = cliente.endereco.strip()
    valores['usar_endereco_salvo'] = post.get('usar_endereco_salvo') == '1' and bool(salvo)

    endereco = ''
    endereco_novo = False
    if valores['recebimento'] == 'retirada':
        endereco = 'Retirada na loja'
    elif valores['recebimento'] != 'entrega':
        erros['recebimento'] = 'Escolha entre entrega em casa e retirada na loja.'
    elif valores['usar_endereco_salvo']:
        endereco = salvo  # relido da conta: texto de endereço que venha no POST é ignorado
    else:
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
        endereco_novo = True
        endereco = montar_endereco(
            valores['rua'], valores['numero'], valores['bairro'], valores['cidade'], valores['referencia']
        )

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
    }
    guardar_endereco = endereco_novo and valores['salvar_endereco']
    return valores, dados, guardar_endereco, erros


def _render_checkout(request, carrinho, cliente, valores, erros=None):
    _avisar_ajustes(request, carrinho)
    erros = erros or {}
    formas = _formas_aceitas()
    endereco_salvo = cliente.endereco.strip()
    cidade_digitada = montar_endereco('Rua', '1', 'Bairro', valores['cidade'])
    return render(request, 'pedidos/checkout.html', {
        'carrinho': carrinho,
        'total': carrinho.total(),
        'quantidade_total': len(carrinho),
        'valores': valores,
        'erros': erros,
        'etapa_inicial': min((ETAPA_DO_CAMPO.get(campo, 1) for campo in erros), default=1),
        'endereco_salvo': endereco_salvo,
        'endereco_salvo_fora': fora_da_cidade(endereco_salvo),
        'cidade_fora': fora_da_cidade(cidade_digitada),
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

    cliente = Cliente.objects.get(id=request.session['cliente_id'])

    # Lê preço, situação e estoque atuais (no POST, é o que vale para gravar).
    itens = carrinho.itens(recarregar=True)
    if not itens:
        _avisar_ajustes(request, carrinho)
        messages.error(request, 'Nenhum item do seu carrinho está disponível agora.')
        return redirect('pedidos:carrinho')

    if request.method != 'POST':
        # Entrar no checkout não grava nada no cliente (a localização salva continua).
        valores = _valores_iniciais(cliente)
        if 'trocar' in request.GET:  # "Trocar" endereço sem JavaScript
            valores['usar_endereco_salvo'] = False
        return _render_checkout(request, carrinho, cliente, valores)

    total = sum((item['subtotal'] for item in itens), Decimal('0'))
    valores, dados, guardar_endereco, erros = _validar_checkout(request.POST, cliente, total)
    if erros:
        return _render_checkout(request, carrinho, cliente, valores, erros)

    if carrinho.removidos or carrinho.ajustados:
        _avisar_ajustes(request, carrinho)
        messages.error(request, 'Seu carrinho mudou. Confira os itens antes de finalizar.')
        return redirect('pedidos:carrinho')

    # O pino da conta é do endereço salvo: com endereço digitado agora (ou retirada) o pedido vai sem pino.
    com_pino = dados['forma_recebimento'] == 'entrega' and valores['usar_endereco_salvo']
    try:
        with transaction.atomic():
            pedido = Pedido.objects.create(
                **dados,
                total=total,
                cliente_id=cliente.id,
                latitude=cliente.latitude if com_pino else None,
                longitude=cliente.longitude if com_pino else None,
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
                # O pino guardado era do endereço antigo: sai junto com ele.
                Cliente.objects.filter(id=cliente.id).update(
                    endereco=dados['endereco'], latitude=None, longitude=None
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
    pedido = get_object_or_404(Pedido, id=pedido_id, cliente_id=request.session['cliente_id'])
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


@login_cliente_required
def meus_pedidos(request):
    cliente_id = request.session.get('cliente_id')
    pedidos = Pedido.objects.filter(cliente_id=cliente_id).order_by('-criado_em')
    pedidos_com_steps = [
        {'pedido': p, 'progress_steps': get_progress_steps(p.status, p.forma_recebimento)}
        for p in pedidos
    ]
    return render(request, 'pedidos/meus_pedidos.html', {
        'pedidos_com_steps': pedidos_com_steps,
    })


def pedido_status(request, pedido_id):
    cliente_id = request.session.get('cliente_id')
    pedido = get_object_or_404(Pedido, id=pedido_id, cliente_id=cliente_id)
    return render(request, 'pedidos/partials/pedido_card.html', {
        'pedido': pedido,
        'progress_steps': get_progress_steps(pedido.status, pedido.forma_recebimento),
    })

def geocodificar(request):
    q = request.GET.get('q', '')
    url = 'https://nominatim.openstreetmap.org/search?format=json&q=' + urllib.parse.quote(q) + '&limit=1'
    req = urllib.request.Request(url, headers={'User-Agent': 'Aquawoman/1.0'})
    with urllib.request.urlopen(req) as r:
        data = json.loads(r.read())
    return JsonResponse(data, safe=False)