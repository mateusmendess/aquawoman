from decimal import Decimal

from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse, HttpResponseBadRequest
from django.contrib import messages
from django.db import transaction
from django.views.decorators.http import require_POST
from apps.produtos.models import Produto
from .carrinho import Carrinho
from .estoque import EstoqueInsuficiente, reservar
from .models import Pedido, ItemPedido
from django.conf import settings
from apps.clientes.models import Cliente
from django.http import JsonResponse
import urllib.request
import urllib.parse
import json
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
        itens_texto += f'<li>{item.produto.nome} x{item.quantidade} — R$ {item.subtotal():.2f}</li>'

    recebimento = pedido.get_forma_recebimento_display()
    pagamento = pedido.get_forma_pagamento_display()

    html = f'''
    <h2>🛒 Novo pedido #{pedido.id} — Aquawoman</h2>
    <p><strong>Cliente:</strong> {pedido.nome}</p>
    <p><strong>Telefone:</strong> {pedido.telefone}</p>
    <p><strong>Recebimento:</strong> {recebimento}</p>
    <p><strong>Endereço:</strong> {pedido.endereco}</p>
    <p><strong>Pagamento:</strong> {pagamento}</p>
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

LOJA_LAT = '-6.066532'
LOJA_LNG = '-49.866094'
FORMAS_NA_ENTREGA = {'dinheiro', 'pix', 'cartao'}
FORMAS_ONLINE = {'pix': 'pix_online', 'cartao': 'cartao_online'}


def _validar_checkout(post):
    """Confere no servidor tudo o que veio do formulário. Devolve (dados, erros)."""
    erros = []
    nome = post.get('nome', '').strip()
    telefone = post.get('telefone', '').strip()
    endereco = post.get('endereco', '').strip()
    tipo_entrega = post.get('tipo_entrega', '')
    pagamento = post.get('pagamento', '')
    forma_tipo = post.get('forma_pagamento_tipo', '')

    max_nome = Pedido._meta.get_field('nome').max_length
    max_telefone = Pedido._meta.get_field('telefone').max_length
    if not nome:
        erros.append('Informe seu nome.')
    elif len(nome) > max_nome:
        erros.append(f'O nome pode ter no máximo {max_nome} caracteres.')
    if not telefone:
        erros.append('Informe seu telefone.')
    elif len(telefone) > max_telefone:
        erros.append(f'O telefone pode ter no máximo {max_telefone} caracteres.')

    if tipo_entrega == 'entrega':
        if not endereco:
            erros.append('Por favor, informe o endereço de entrega.')
    elif tipo_entrega == 'retirada':
        endereco = 'Retirada na loja'
    else:
        erros.append('Escolha entre entrega em casa e retirada na loja.')

    forma_pagamento = None
    if pagamento == 'online':
        forma_pagamento = FORMAS_ONLINE.get(forma_tipo)
    elif pagamento == 'entrega':
        forma_pagamento = forma_tipo if forma_tipo in FORMAS_NA_ENTREGA else None
    if forma_pagamento is None:
        erros.append('Escolha uma forma de pagamento válida.')

    dados = {
        'nome': nome,
        'telefone': telefone,
        'endereco': endereco,
        'forma_recebimento': tipo_entrega,
        'forma_pagamento': forma_pagamento,
        'online': pagamento == 'online',
    }
    return dados, erros


def _render_checkout(request, carrinho, cliente):
    _avisar_ajustes(request, carrinho)
    context = {
        'carrinho': carrinho,
        'total': carrinho.total(),
        'cliente': cliente,
        'cliente_lat': str(cliente.latitude) if cliente.latitude is not None else LOJA_LAT,
        'cliente_lng': str(cliente.longitude) if cliente.longitude is not None else LOJA_LNG,
    }
    return render(request, 'pedidos/checkout.html', context)


@login_cliente_required
def checkout(request):
    carrinho = Carrinho(request)

    if len(carrinho) == 0:
        messages.error(request, 'Seu carrinho está vazio!')
        return redirect('produtos:lista')

    cliente = Cliente.objects.get(id=request.session['cliente_id'])

    if request.method != 'POST':
        # Entrar no checkout não grava nada no cliente (a localização salva continua).
        return _render_checkout(request, carrinho, cliente)

    dados, erros = _validar_checkout(request.POST)
    if erros:
        for erro in erros:
            messages.error(request, erro)
        return _render_checkout(request, carrinho, cliente)

    # Relê preço, situação e estoque logo antes de gravar.
    itens = carrinho.itens(recarregar=True)
    if carrinho.removidos or carrinho.ajustados or not itens:
        _avisar_ajustes(request, carrinho)
        messages.error(request, 'Seu carrinho mudou. Confira os itens antes de finalizar.')
        return redirect('pedidos:carrinho')

    retirada = dados['forma_recebimento'] == 'retirada'
    total = sum((item['subtotal'] for item in itens), Decimal('0'))

    try:
        with transaction.atomic():
            pedido = Pedido.objects.create(
                nome=dados['nome'],
                telefone=dados['telefone'],
                endereco=dados['endereco'],
                forma_recebimento=dados['forma_recebimento'],
                forma_pagamento=dados['forma_pagamento'],
                total=total,
                cliente_id=request.session.get('cliente_id'),
                latitude=None if retirada else cliente.latitude,
                longitude=None if retirada else cliente.longitude,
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
            if not dados['online']:
                transaction.on_commit(lambda: enviar_email_pedido(pedido))
    except EstoqueInsuficiente as erro:
        messages.error(request, str(erro))
        return redirect('pedidos:carrinho')

    # Só chega aqui se o pedido e todos os itens foram gravados.
    carrinho.limpar()

    if dados['online']:
        return redirect(f'/pagamento/criar/{pedido.id}/')

    messages.success(request, f'Pedido #{pedido.id} realizado com sucesso!')
    return redirect('pedidos:confirmacao', pedido_id=pedido.id)

def confirmacao(request, pedido_id):
    pedido = get_object_or_404(Pedido, id=pedido_id)
    return render(request, 'pedidos/confirmacao.html', {'pedido': pedido})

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
            'pendente': 'Pendente',
            'confirmado': 'Confirmado',
            'em_entrega': 'Pronto para retirar',
            'entregue': 'Retirado',
        }
    else:
        labels = {
            'pendente': 'Pendente',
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