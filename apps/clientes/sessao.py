"""Quem está logado na loja: o único lugar que lê o `cliente_id` da sessão para liberar uma tela."""
from functools import wraps

from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse

from .models import Cliente


def cliente_da_sessao(request):
    """Devolve o Cliente logado ou None, e guarda em `request.cliente` (uma consulta só por requisição)."""
    if hasattr(request, 'cliente'):
        return request.cliente

    cliente_id = request.session.get('cliente_id')
    cliente = Cliente.objects.filter(id=cliente_id).first() if cliente_id else None
    if cliente is None and cliente_id:
        # A conta foi apagada com a sessão aberta: sai da conta, mas o carrinho continua (por isso não é flush).
        request.session.pop('cliente_id', None)
        request.session.pop('cliente_nome', None)
    request.cliente = cliente
    return cliente


def login_cliente_required(view_func):
    """Só entra cliente logado; dentro da view, ele está em `request.cliente`."""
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
