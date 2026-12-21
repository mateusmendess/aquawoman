"""Teste guardião: toda rota do projeto precisa estar classificada aqui (pedido 06).

Criou uma rota? Ponha o caminho dela em UMA das três listas. As de cliente e as de staff são
testadas sozinhas: se a rota nascer aberta, o teste falha.
"""
import re
import sys
from decimal import Decimal
from types import ModuleType

import pytest
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import Client
from django.urls import get_resolver, path, resolve

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto
from core import urls

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]

# Qualquer pessoa abre, sem login. Nunca pode mostrar pedido nem dado de cliente.
PUBLICAS = {
    "",
    "produtos/",
    "produtos/sugestoes/",
    "produtos/<slug:slug>/",
    "carrinho/",
    "carrinho/adicionar/<int:produto_id>/",
    "carrinho/remover/<int:produto_id>/",
    "carrinho/atualizar/<int:produto_id>/",
    "cadastro/",
    "login/",
    "logout/",
    "sitemap.xml",
    "robots.txt",
    "admin/login/",  # a porta de entrada do staff
}

# Arquivos enviados: o Django só cria esta rota com DEBUG=True (no computador). No CI e em produção não existe.
PUBLICAS_SO_COM_DEBUG = {r"^media/(?P<path>.*)$"}

# Só cliente logado; com número na URL, só o dono (os outros recebem 404).
DE_CLIENTE = {
    "checkout/",
    "confirmacao/<int:pedido_id>/",
    "meus-pedidos/",
    "status/<int:pedido_id>/",
    "endereco/sugestoes/",
    "endereco/lugar/",
    "endereco/ponto/",
    "minha-conta/",
    "editar-conta/",
}

# Só staff. O resto do /admin/ é criado pelo Django (umas 50 rotas, que mudam com os modelos):
# entra pelo prefixo, e cada uma delas é testada do mesmo jeito.
DE_STAFF = {
    "painel/",
    "painel/pedido/<int:pedido_id>/status/",
}
PREFIXO_ADMIN = "admin/"


# --- percorrer as rotas ------------------------------------------------------------------------

def _todas_as_rotas(resolver=None, prefixo=""):
    for padrao in (resolver or get_resolver()).url_patterns:
        texto = str(padrao.pattern)
        rota = prefixo + (texto.removeprefix("^") if prefixo else texto)
        if hasattr(padrao, "url_patterns"):
            yield from _todas_as_rotas(padrao, rota)
        else:
            yield rota


def _rotas_de_staff():
    return DE_STAFF | {r for r in _todas_as_rotas() if r.startswith(PREFIXO_ADMIN) and r not in PUBLICAS}


def _conferir_classificacao():
    rotas = set(_todas_as_rotas())
    conhecidas = PUBLICAS | PUBLICAS_SO_COM_DEBUG | DE_CLIENTE | DE_STAFF
    novas = sorted(r for r in rotas - conhecidas if not r.startswith(PREFIXO_ADMIN))
    assert not novas, (
        f"Rota sem classificação: {novas}. Ponha cada uma em PUBLICAS, DE_CLIENTE ou DE_STAFF, "
        "em tests/test_rotas_guardiao.py."
    )
    sumiram = sorted((PUBLICAS | DE_CLIENTE | DE_STAFF) - rotas)
    assert not sumiram, f"Rota que está na lista mas não existe mais (tire da lista): {sumiram}"


def _url(rota, pedido_id):
    """Endereço de verdade para a rota, com valores que existem no banco."""
    valores = {
        "pedido_id": pedido_id, "object_id": pedido_id, "id": 1, "content_type_id": 1,
        "app_label": "pedidos", "url": "qualquer-coisa",
    }

    def valor(achado):
        nome = achado["regex"] or achado["path"]
        assert nome in valores, f"Diga em _url() que valor usar para <{nome}> na rota {rota!r}."
        return str(valores[nome])

    url = "/" + re.sub(r"\(\?P<(?P<regex>\w+)>[^)]*\)|<(?:\w+:)?(?P<path>\w+)>", valor, rota).rstrip("$")
    assert resolve(url).route == rota, f"{url} não chega na rota {rota!r}"
    return url


# --- apoio --------------------------------------------------------------------------------------

@pytest.fixture
def pedidos():
    """Um pedido com dono e um sem cliente (o caso que vazava)."""
    categoria = Categoria.objects.create(nome="Categoria 1", slug="categoria-1")
    produto = Produto.objects.create(
        nome="Produto 1", slug="produto-1", preco=Decimal("10.00"), estoque=5, categoria=categoria
    )
    criados = []
    for dono in (_cliente("a"), None):
        pedido = Pedido.objects.create(
            nome="Pessoa", telefone="00000000000", endereco="Rua 1", total=Decimal("10.00"), cliente=dono
        )
        ItemPedido.objects.create(pedido=pedido, produto=produto, quantidade=1, preco_unitario=Decimal("10.00"))
        criados.append(pedido)
    return criados


def _cliente(letra):
    return Cliente.objects.create(
        nome=f"Pessoa {letra}", email=f"pessoa-{letra}@exemplo.test", telefone="00000000000", senha_hash="x"
    )


def _logado_como(cliente):
    client = Client()
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao.save()
    return client


def _respostas(client, rota, pedidos):
    for pedido in pedidos:
        url = _url(rota, pedido.id)
        for metodo in ("get", "post"):
            yield f"{metodo.upper()} {url}", getattr(client, metodo)(url)


# --- os testes ------------------------------------------------------------------------------------

def test_toda_rota_esta_classificada():
    _conferir_classificacao()


def test_cada_rota_esta_em_uma_lista_so():
    assert not (PUBLICAS & DE_CLIENTE) and not (PUBLICAS & DE_STAFF) and not (DE_CLIENTE & DE_STAFF)


def test_o_guardiao_pega_uma_rota_nova_nao_classificada(settings, monkeypatch):
    falso = ModuleType("urls_com_rota_de_mentira")
    falso.urlpatterns = [*urls.urlpatterns, path("rota-de-mentira/<int:pedido_id>/", lambda r, pedido_id: HttpResponse())]
    monkeypatch.setitem(sys.modules, falso.__name__, falso)
    settings.ROOT_URLCONF = falso.__name__
    with pytest.raises(AssertionError, match="Rota sem classificação.*rota-de-mentira"):
        _conferir_classificacao()


@pytest.mark.parametrize("rota", sorted(DE_CLIENTE))
def test_rota_de_cliente_fechada_para_anonimo(rota, pedidos):
    for quem, resposta in _respostas(Client(), rota, pedidos):
        if resposta.status_code == 302:
            assert resposta["Location"] == "/login/", quem
        else:
            assert resposta.status_code in (401, 404, 405), f"{quem} respondeu {resposta.status_code} a um anônimo"


@pytest.mark.parametrize("rota", sorted(r for r in DE_CLIENTE if "<" in r))
def test_rota_com_numero_da_404_para_quem_nao_e_o_dono(rota, pedidos):
    for quem, resposta in _respostas(_logado_como(_cliente("b")), rota, pedidos):
        assert resposta.status_code in (404, 405), f"{quem} respondeu {resposta.status_code} a outro cliente"


@pytest.mark.parametrize("visitante", ["anonimo", "cliente", "usuario-sem-staff"])
def test_rotas_de_staff_fechadas_para_os_outros(visitante, pedidos):
    if visitante == "cliente":
        client = _logado_como(pedidos[0].cliente)
    else:
        client = Client()
        if visitante == "usuario-sem-staff":
            client.force_login(get_user_model().objects.create_user("usuario-teste"))

    rotas = _rotas_de_staff()
    assert len(rotas) > 40  # o /admin/ entrou na conta
    for rota in sorted(rotas - {"admin/logout/"}) + ["admin/logout/"]:  # sair por último: encerra a sessão
        for quem, resposta in _respostas(client, rota, pedidos[:1]):
            if resposta.status_code == 302:
                destino = resposta["Location"]
                # Sair do admin sem estar nele só manda para /admin/, que por sua vez pede o login.
                assert destino.startswith("/admin/login/") or (rota, destino) == ("admin/logout/", "/admin/"), quem
            else:
                assert resposta.status_code in (404, 405), f"{quem} respondeu {resposta.status_code}"
