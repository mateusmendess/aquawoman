"""Quem está logado na loja: o único lugar que lê o `cliente_id` da sessão para liberar uma tela."""
from functools import wraps

from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache

from .models import Cliente

MARCA = 'cliente_marca'


def marca_da_senha(cliente):
    """Código derivado da senha, guardado na sessão: trocou a senha, as sessões com a marca antiga caem."""
    return salted_hmac('apps.clientes.sessao.marca', cliente.senha_hash, algorithm='sha256').hexdigest()


def primeiro_nome(cliente):
    return (cliente.nome.split() or [''])[0]


def entrar_na_conta(request, cliente):
    """Grava o cliente na sessão com uma chave nova (a antiga deixa de valer; o carrinho continua)."""
    request.session.cycle_key()
    request.session['cliente_id'] = cliente.id
    request.session['cliente_nome'] = primeiro_nome(cliente)
    request.session[MARCA] = marca_da_senha(cliente)
    request.cliente = cliente


def cliente_da_sessao(request):
    """Devolve o Cliente logado ou None, e guarda em `request.cliente` (uma consulta só por requisição)."""
    if hasattr(request, 'cliente'):
        return request.cliente

    cliente_id = request.session.get('cliente_id')
    cliente = Cliente.objects.filter(id=cliente_id).first() if cliente_id else None
    if cliente and not constant_time_compare(request.session.get(MARCA, ''), marca_da_senha(cliente)):
        cliente = None
    if cliente is None and cliente_id:
        # Conta apagada ou senha trocada em outro lugar: sai da conta, mas o carrinho continua (por isso não é flush).
        for chave in ('cliente_id', 'cliente_nome', MARCA):
            request.session.pop(chave, None)
    request.cliente = cliente
    return cliente


def login_cliente_required(view_func):
    """Só entra cliente logado; dentro da view, ele está em `request.cliente`. Nada fica em cache."""
    @never_cache
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if cliente_da_sessao(request) is not None:
            return view_func(request, *args, **kwargs)
        if request.headers.get('HX-Request'):
            # O htmx seguiria um redirect comum e colaria a página de login dentro da tela; este cabeçalho
            # faz o navegador ir para lá. Não guarda `next`: o endereço é de um pedaço de tela, não de uma página.
            return HttpResponse(headers={'HX-Redirect': reverse('clientes:login')})
        request.session['next'] = request.path
        return redirect('clientes:login')
    return wrapper
