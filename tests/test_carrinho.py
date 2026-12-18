import json
from decimal import Decimal

import pytest

from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


@pytest.fixture
def categoria():
    return Categoria.objects.create(nome="Categoria 1", slug="categoria-1")


@pytest.fixture
def produto(categoria):
    return Produto.objects.create(
        nome="Produto 1", slug="produto-1", preco=Decimal("10.00"), estoque=3, categoria=categoria
    )


def _adicionar(client, produto):
    return client.post(f"/carrinho/adicionar/{produto.id}/")


def _atualizar(client, produto, quantidade):
    return client.post(f"/carrinho/atualizar/{produto.id}/", {"quantidade": quantidade})


def _sessao_carrinho(client):
    return client.session.get("carrinho", {})


def test_preco_vem_do_banco(client, produto):
    _adicionar(client, produto)
    _adicionar(client, produto)
    produto.preco = Decimal("12.50")
    produto.save()
    resposta = client.get("/carrinho/")
    assert resposta.context["total"] == Decimal("25.00")
    assert isinstance(resposta.context["total"], Decimal)
    assert "preco" not in _sessao_carrinho(client)[str(produto.id)]


@pytest.mark.parametrize("estado", ["inativo", "apagado", "sem_estoque"])
def test_produto_indisponivel_sai_do_carrinho(client, produto, categoria, estado):
    outro = Produto.objects.create(
        nome="Produto 2", slug="produto-2", preco=Decimal("5.00"), estoque=5, categoria=categoria
    )
    _adicionar(client, produto)
    _adicionar(client, outro)
    if estado == "inativo":
        produto.ativo = False
        produto.save()
    elif estado == "sem_estoque":
        produto.estoque = 0
        produto.save()
    else:
        produto.delete()
    resposta = client.get("/carrinho/")
    itens = list(resposta.context["carrinho"])
    assert [i["produto"].id for i in itens] == [outro.id]
    assert resposta.context["total"] == Decimal("5.00")
    assert set(_sessao_carrinho(client)) == {str(outro.id)}
    avisos = [str(m) for m in resposta.context["messages"]]
    assert any("saiu do carrinho" in a for a in avisos)


def test_adicionar_nao_passa_do_estoque_e_responde_409(client, produto):
    for _ in range(3):
        assert _adicionar(client, produto).status_code == 200
    resposta = _adicionar(client, produto)
    assert resposta.status_code == 409
    assert _sessao_carrinho(client)[str(produto.id)]["quantidade"] == 3
    assert "3" in resposta.content.decode()


def test_adicionar_sem_estoque_responde_409(client, produto):
    produto.estoque = 0
    produto.save()
    assert _adicionar(client, produto).status_code == 409
    assert _sessao_carrinho(client) == {}


def test_adicionar_inativo_responde_404(client, produto):
    produto.ativo = False
    produto.save()
    assert _adicionar(client, produto).status_code == 404


def test_atualizar_acima_do_estoque_fica_no_estoque(client, produto):
    _adicionar(client, produto)
    resposta = _atualizar(client, produto, 50)
    assert resposta.status_code == 200
    assert _sessao_carrinho(client)[str(produto.id)]["quantidade"] == 3
    assert "3" in resposta["HX-Trigger"]


def test_atualizar_zero_remove(client, produto):
    _adicionar(client, produto)
    assert _atualizar(client, produto, 0).status_code == 200
    assert _sessao_carrinho(client) == {}


@pytest.mark.parametrize("valor", ["abc", "", "-3"])
def test_atualizar_quantidade_invalida_responde_400(client, produto, valor):
    _adicionar(client, produto)
    assert _atualizar(client, produto, valor).status_code == 400
    assert _sessao_carrinho(client)[str(produto.id)]["quantidade"] == 1


def test_atualizar_item_fora_do_carrinho_nao_quebra(client, produto):
    resposta = _atualizar(client, produto, 2)
    assert resposta.status_code == 200
    assert _sessao_carrinho(client) == {}


@pytest.mark.parametrize("rota", ["adicionar", "remover", "atualizar"])
def test_get_nas_rotas_do_carrinho_responde_405(client, produto, rota):
    assert client.get(f"/carrinho/{rota}/{produto.id}/").status_code == 405


def test_sessao_antiga_com_preco_e_nome_e_lida_sem_erro(client, produto):
    sessao = client.session
    sessao["carrinho"] = {str(produto.id): {"quantidade": 2, "preco": "1.00", "nome": "Nome antigo"}}
    sessao.save()
    resposta = client.get("/carrinho/")
    assert resposta.status_code == 200
    assert resposta.context["total"] == Decimal("20.00")
    assert _sessao_carrinho(client) == {str(produto.id): {"quantidade": 2}}


# --- Quantidade ao adicionar (pedido R2) ------------------------------------------------------------

def _adicionar_qtd(client, produto, quantidade):
    return client.post(f"/carrinho/adicionar/{produto.id}/", {"quantidade": quantidade})


def test_adicionar_com_quantidade_valida_soma_e_devolve_contador_e_evento(client, produto):
    resposta = _adicionar_qtd(client, produto, "2")

    assert resposta.status_code == 200
    assert _sessao_carrinho(client)[str(produto.id)]["quantidade"] == 2
    assert 'id="carrinho-contador"' in resposta.content.decode() and ">" in resposta.content.decode()
    assert json.loads(resposta["HX-Trigger"]) == {"atualizarContador": "2"}


def test_adicionar_sem_o_campo_quantidade_continua_somando_1(client, produto):
    assert _adicionar(client, produto).status_code == 200
    assert _sessao_carrinho(client)[str(produto.id)]["quantidade"] == 1


@pytest.mark.parametrize("quantidade", ["0", "-1", "abc", "", "  ", "1.5", "+2", "100", "1000000", "2 3"])
def test_quantidade_invalida_responde_400_e_nao_mexe_no_carrinho(client, produto, quantidade):
    resposta = _adicionar_qtd(client, produto, quantidade)

    assert resposta.status_code == 400
    assert _sessao_carrinho(client) == {}


def test_quantidade_acima_do_estoque_nao_e_erro_fica_no_maximo_e_avisa(client, produto):
    resposta = _adicionar_qtd(client, produto, "50")  # estoque = 3

    assert resposta.status_code == 409
    assert _sessao_carrinho(client)[str(produto.id)]["quantidade"] == 3
    eventos = json.loads(resposta["HX-Trigger"])
    assert eventos["atualizarContador"] == "3"
    assert eventos["avisoCarrinho"] == "Só há 3 unidades em estoque; o carrinho ficou com o máximo."


def test_aviso_no_singular_quando_ha_so_uma_unidade(client, produto):
    produto.estoque = 1
    produto.save()

    resposta = _adicionar_qtd(client, produto, "2")

    assert json.loads(resposta["HX-Trigger"])["avisoCarrinho"] == "Só há 1 unidade em estoque; o carrinho ficou com o máximo."


def test_somar_ao_que_ja_esta_no_carrinho_tambem_respeita_o_estoque(client, produto):
    assert _adicionar_qtd(client, produto, "2").status_code == 200

    resposta = _adicionar_qtd(client, produto, "2")

    assert resposta.status_code == 409
    assert _sessao_carrinho(client)[str(produto.id)]["quantidade"] == 3


def test_quantidade_com_produto_sem_estoque_e_409_com_aviso_proprio(client, produto):
    produto.estoque = 0
    produto.save()

    resposta = _adicionar_qtd(client, produto, "2")

    assert resposta.status_code == 409
    assert _sessao_carrinho(client) == {}
    assert json.loads(resposta["HX-Trigger"])["avisoCarrinho"] == "Produto sem estoque."


def test_quantidade_com_produto_inativo_continua_404(client, produto):
    produto.ativo = False
    produto.save()

    assert _adicionar_qtd(client, produto, "2").status_code == 404
