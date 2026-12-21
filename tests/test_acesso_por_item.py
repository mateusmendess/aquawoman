"""Quem vê o pedido de quem: só o cliente dono, sempre logado (pedido 06)."""
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.test import Client, RequestFactory

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, cliente_da_sessao, marca_da_senha
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]

HTMX = {"HX-Request": "true"}
INEXISTENTE = 999999
ROTAS_DE_UM_PEDIDO = ["/status/{}/", "/confirmacao/{}/"]
PAGINAS_DE_CLIENTE = ["/checkout/", "/meus-pedidos/", "/minha-conta/", "/editar-conta/"]


# --- apoio -----------------------------------------------------------------------------------

@pytest.fixture
def produto():
    categoria = Categoria.objects.create(nome="Categoria 1", slug="categoria-1")
    return Produto.objects.create(
        nome="Produto 1", slug="produto-1", preco=Decimal("10.00"), estoque=5, categoria=categoria
    )


@pytest.fixture
def pessoa_a():
    return _cliente("A")


@pytest.fixture
def pessoa_b():
    return _cliente("B")


def _cliente(letra):
    return Cliente.objects.create(
        nome=f"Pessoa {letra}", email=f"pessoa-{letra.lower()}@exemplo.test", telefone="00000000000",
        senha_hash="hash-ficticio",
    )


def _pedido(cliente, produto):
    pedido = Pedido.objects.create(
        nome="Nome Secreto", telefone="00000000000", endereco="Rua Secreta, 1", total=Decimal("20.00"),
        cliente=cliente,
    )
    ItemPedido.objects.create(pedido=pedido, produto=produto, quantidade=2, preco_unitario=Decimal("10.00"))
    return pedido


def _entrar(client, cliente):
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao["cliente_nome"] = "Pessoa"
    sessao.save()


def _foi_para_o_login(resposta):
    return resposta.status_code == 302 and resposta["Location"] == "/login/"


# --- /status/<id>/ e /confirmacao/<id>/ --------------------------------------------------------

@pytest.mark.parametrize("rota", ROTAS_DE_UM_PEDIDO)
@pytest.mark.parametrize("com_dono", [True, False], ids=["com-dono", "sem-cliente"])
def test_anonimo_vai_para_o_login_e_nao_ve_o_pedido(client, produto, pessoa_a, rota, com_dono):
    pedido = _pedido(pessoa_a if com_dono else None, produto)
    resposta = client.get(rota.format(pedido.id))
    assert _foi_para_o_login(resposta)
    assert b"Produto 1" not in resposta.content and b"Secret" not in resposta.content


@pytest.mark.parametrize("rota", ROTAS_DE_UM_PEDIDO)
def test_anonimo_recebe_a_mesma_resposta_se_o_pedido_nao_existe(client, rota):
    assert _foi_para_o_login(client.get(rota.format(INEXISTENTE)))


@pytest.mark.parametrize("rota", ROTAS_DE_UM_PEDIDO)
def test_de_outro_sem_cliente_e_inexistente_dao_o_mesmo_404(client, produto, pessoa_a, pessoa_b, rota):
    _entrar(client, pessoa_b)
    numeros = [_pedido(pessoa_a, produto).id, _pedido(None, produto).id, INEXISTENTE]
    respostas = [client.get(rota.format(numero)) for numero in numeros]
    assert [r.status_code for r in respostas] == [404, 404, 404]
    assert len({r.content for r in respostas}) == 1, "o 404 não pode revelar se o pedido existe"


@pytest.mark.parametrize("rota", ROTAS_DE_UM_PEDIDO)
def test_dono_ve_o_pedido(client, produto, pessoa_a, rota):
    pedido = _pedido(pessoa_a, produto)
    _entrar(client, pessoa_a)
    resposta = client.get(rota.format(pedido.id))
    assert resposta.status_code == 200
    assert "Produto 1" in resposta.content.decode()


def test_status_para_o_dono_e_so_o_cartao_com_a_atualizacao_automatica(client, produto, pessoa_a):
    pedido = _pedido(pessoa_a, produto)
    _entrar(client, pessoa_a)
    html = client.get(f"/status/{pedido.id}/", headers=HTMX).content.decode()
    assert f'hx-get="/status/{pedido.id}/"' in html
    assert "<html" not in html


# --- htmx sem login ----------------------------------------------------------------------------

@pytest.mark.parametrize("com_dono", [True, False], ids=["com-dono", "sem-cliente"])
def test_htmx_sem_login_manda_o_navegador_para_o_login(client, produto, pessoa_a, com_dono):
    pedido = _pedido(pessoa_a if com_dono else None, produto)
    resposta = client.get(f"/status/{pedido.id}/", headers=HTMX)
    assert (resposta.status_code, resposta.content) == (200, b"")
    assert resposta["HX-Redirect"] == "/login/"
    assert "next" not in client.session  # senão o login devolveria a pessoa a um pedaço de tela solto


@pytest.mark.parametrize("caminho", PAGINAS_DE_CLIENTE)
def test_pagina_sem_login_guarda_para_onde_voltar(client, caminho):
    assert _foi_para_o_login(client.get(caminho))
    assert client.session["next"] == caminho


# --- /meus-pedidos/ ----------------------------------------------------------------------------

def test_meus_pedidos_lista_so_os_do_dono(client, produto, pessoa_a, pessoa_b):
    meu, do_outro, sem_cliente = (_pedido(dono, produto) for dono in (pessoa_a, pessoa_b, None))
    _entrar(client, pessoa_a)
    resposta = client.get("/meus-pedidos/")
    assert [cartao["pedido"] for cartao in resposta.context["em_andamento"]] == [meu]
    assert resposta.context["anteriores"] == []
    html = resposta.content.decode()
    assert f'id="pedido-{meu.id}"' in html
    assert f'id="pedido-{do_outro.id}"' not in html and f'id="pedido-{sem_cliente.id}"' not in html


def test_meus_pedidos_anonimo_vai_para_o_login(client, produto):
    _pedido(None, produto)
    assert _foi_para_o_login(client.get("/meus-pedidos/"))


# --- conta apagada com a sessão aberta -----------------------------------------------------------

@pytest.fixture
def conta_apagada(client, produto, pessoa_a):
    """Sessão de um cliente que não existe mais, com carrinho; devolve o pedido que ficou sem cliente."""
    pedido = _pedido(pessoa_a, produto)
    _entrar(client, pessoa_a)
    sessao = client.session
    sessao["carrinho"] = {str(produto.id): {"quantidade": 2}}
    sessao.save()
    pessoa_a.delete()
    pedido.refresh_from_db()
    assert pedido.cliente_id is None
    return pedido


def _saiu_da_conta_com_o_carrinho(client, produto):
    sessao = client.session
    assert "cliente_id" not in sessao and "cliente_nome" not in sessao
    assert sessao["carrinho"] == {str(produto.id): {"quantidade": 2}}


@pytest.mark.parametrize("metodo", ["get", "post"])
@pytest.mark.parametrize("rota", PAGINAS_DE_CLIENTE + ROTAS_DE_UM_PEDIDO)
def test_conta_apagada_vai_para_o_login_sem_erro(client, conta_apagada, produto, rota, metodo):
    assert _foi_para_o_login(getattr(client, metodo)(rota.format(conta_apagada.id)))
    _saiu_da_conta_com_o_carrinho(client, produto)
    assert Pedido.objects.count() == 1


def test_conta_apagada_no_htmx_vai_para_o_login(client, conta_apagada, produto):
    resposta = client.get(f"/status/{conta_apagada.id}/", headers=HTMX)
    assert (resposta.status_code, resposta.content, resposta["HX-Redirect"]) == (200, b"", "/login/")
    _saiu_da_conta_com_o_carrinho(client, produto)


def test_conta_apagada_na_busca_do_mapa_da_401(client, conta_apagada, produto, monkeypatch):
    def nao_pode(*args, **kwargs):
        raise AssertionError("não pode chamar o serviço de mapas")
    monkeypatch.setattr("urllib.request.urlopen", nao_pode)
    resposta = client.get("/endereco/ponto/", {"lat": "-6.07", "lng": "-49.87"})
    assert resposta.status_code == 401 and resposta.json()["erro"]
    _saiu_da_conta_com_o_carrinho(client, produto)


# --- cliente_da_sessao ---------------------------------------------------------------------------

def _requisicao(**sessao):
    request = RequestFactory().get("/")
    request.session = SessionStore()
    request.session.update(sessao)
    return request


def test_cliente_da_sessao_consulta_o_banco_uma_vez_so(pessoa_a, django_assert_num_queries):
    request = _requisicao(cliente_id=pessoa_a.id, **{MARCA: marca_da_senha(pessoa_a)})
    with django_assert_num_queries(1):
        assert cliente_da_sessao(request) == pessoa_a
        assert cliente_da_sessao(request) == request.cliente == pessoa_a


def test_cliente_da_sessao_sem_login_nao_consulta_o_banco(django_assert_num_queries):
    request = _requisicao()
    with django_assert_num_queries(0):
        assert cliente_da_sessao(request) is None
    assert request.cliente is None


# --- painel (só staff) -----------------------------------------------------------------------------

def _visitante(tipo, cliente):
    visitante = Client()
    if tipo == "cliente":
        _entrar(visitante, cliente)
    elif tipo != "anonimo":
        visitante.force_login(get_user_model().objects.create_user("usuario-teste", is_staff=tipo == "staff"))
    return visitante


@pytest.mark.parametrize("tipo", ["anonimo", "cliente", "usuario-sem-staff"])
def test_painel_fechado_para_quem_nao_e_staff(tipo, produto, pessoa_a):
    pedido = _pedido(pessoa_a, produto)  # nem o dono do pedido muda o status
    visitante = _visitante(tipo, pessoa_a)
    for resposta in (
        visitante.get("/painel/"),
        visitante.post(f"/painel/pedido/{pedido.id}/status/", {"status": "confirmado"}),
    ):
        assert resposta.status_code == 302 and resposta["Location"].startswith("/admin/login/")
    pedido.refresh_from_db()
    assert pedido.status == "pendente"


def test_painel_aberto_para_staff(produto, pessoa_a):
    pedido = _pedido(pessoa_a, produto)
    staff = _visitante("staff", None)
    assert staff.get("/painel/").status_code == 200
    resposta = staff.post(f"/painel/pedido/{pedido.id}/status/", {"status": "confirmado"})
    assert resposta.status_code == 302 and resposta["Location"] == "/painel/"
    pedido.refresh_from_db()
    assert pedido.status == "confirmado"


@pytest.mark.parametrize("tipo", ["anonimo", "cliente", "staff"])
def test_atualizar_status_por_get_da_405(tipo, produto, pessoa_a):
    pedido = _pedido(pessoa_a, produto)
    assert _visitante(tipo, pessoa_a).get(f"/painel/pedido/{pedido.id}/status/").status_code == 405
