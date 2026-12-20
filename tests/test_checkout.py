from decimal import Decimal

import pytest

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


@pytest.fixture
def produto():
    categoria = Categoria.objects.create(nome="Categoria 1", slug="categoria-1")
    return Produto.objects.create(
        nome="Produto 1", slug="produto-1", preco=Decimal("10.00"), estoque=5, categoria=categoria
    )


@pytest.fixture
def cliente_logado(client):
    # senha_hash fictício: o login aqui é só pôr o cliente_id na sessão.
    cliente = Cliente.objects.create(
        nome="Pessoa 1",
        email="pessoa1@exemplo.test",
        telefone="00000000000",
        endereco="Rua Exemplo, 1",
        latitude=Decimal("-6.100000"),
        longitude=Decimal("-49.900000"),
        senha_hash="hash-ficticio",
    )
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao.save()
    return cliente


def _por_no_carrinho(client, produto, quantidade):
    sessao = client.session
    sessao["carrinho"] = {str(produto.id): {"quantidade": quantidade}}
    sessao.save()


def _dados(**extra):
    dados = {
        "nome": "Pessoa 1",
        "telefone": "00000000000",
        "recebimento": "entrega",
        "rua": "Rua Exemplo",
        "numero": "1",
        "bairro": "Centro",
        "cidade": "Parauapebas",
        "pagamento": "dinheiro",
    }
    dados.update(extra)
    return dados


@pytest.mark.parametrize(
    "extra",
    [
        {"pagamento": "boleto"},
        {"pagamento": "pix_online"},
        {"pagamento": "cartao_online"},
        {"pagamento": ""},
        {"recebimento": "drone"},
        {"nome": "   "},
        {"telefone": ""},
        {"nome": "x" * 201},
        {"rua": "   "},
    ],
    ids=[
        "forma_invalida", "pix_online_antigo", "cartao_online_antigo", "pagamento_vazio", "recebimento_invalido",
        "nome_vazio", "telefone_vazio", "nome_longo", "entrega_sem_rua",
    ],
)
def test_dados_invalidos_nao_criam_pedido(client, cliente_logado, produto, extra):
    _por_no_carrinho(client, produto, 2)
    resposta = client.post("/checkout/", _dados(**extra))
    assert resposta.status_code == 200
    assert Pedido.objects.count() == 0
    assert client.session["carrinho"] == {str(produto.id): {"quantidade": 2}}
    assert set(resposta.context["erros"]) == set(extra)
    assert 'id="resumo-erros"' in resposta.content.decode()


def test_retirada_grava_endereco_da_loja_sem_coordenadas(client, cliente_logado, produto):
    _por_no_carrinho(client, produto, 1)
    resposta = client.post("/checkout/", _dados(recebimento="retirada", rua=""))
    assert resposta.status_code == 302
    pedido = Pedido.objects.get()
    assert pedido.endereco == "Retirada na loja"
    assert pedido.forma_recebimento == "retirada"
    assert pedido.latitude is None and pedido.longitude is None


def test_quantidade_acima_do_estoque_nao_cria_pedido_nem_limpa_carrinho(client, cliente_logado, produto):
    _por_no_carrinho(client, produto, 2)
    produto.estoque = 1
    produto.save()
    resposta = client.post("/checkout/", _dados())
    assert resposta.status_code == 302
    assert resposta["Location"] == "/carrinho/"
    assert Pedido.objects.count() == 0
    assert str(produto.id) in client.session["carrinho"]


def test_pedido_valido_grava_total_e_precos_atuais(client, cliente_logado, produto):
    _por_no_carrinho(client, produto, 3)
    produto.preco = Decimal("7.35")
    produto.save()
    resposta = client.post("/checkout/", _dados())
    pedido = Pedido.objects.get()
    assert resposta["Location"] == f"/confirmacao/{pedido.id}/"
    assert pedido.total == Decimal("22.05")
    assert pedido.forma_pagamento == "dinheiro"
    assert pedido.latitude is None  # endereço digitado: o pino da conta é de outro endereço
    item = ItemPedido.objects.get(pedido=pedido)
    assert item.quantidade == 3
    assert item.preco_unitario == Decimal("7.35")
    assert "carrinho" not in client.session


def test_falha_ao_gravar_item_nao_deixa_pedido(client, cliente_logado, produto, monkeypatch):
    _por_no_carrinho(client, produto, 1)

    def falhar(*args, **kwargs):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(ItemPedido.objects, "create", falhar)
    with pytest.raises(RuntimeError):
        client.post("/checkout/", _dados())
    assert Pedido.objects.count() == 0
    assert client.session["carrinho"] == {str(produto.id): {"quantidade": 1}}


def test_get_nao_apaga_localizacao_do_cliente(client, cliente_logado, produto):
    _por_no_carrinho(client, produto, 1)
    resposta = client.get("/checkout/")
    assert resposta.status_code == 200
    cliente_logado.refresh_from_db()
    assert cliente_logado.latitude == Decimal("-6.100000")
    assert cliente_logado.longitude == Decimal("-49.900000")
