from decimal import Decimal

import pytest

from apps.clientes.models import Cliente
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
        "endereco": "Rua Exemplo, 1",
        "tipo_entrega": "entrega",
        "pagamento": "entrega",
        "forma_pagamento_tipo": "dinheiro",
    }
    dados.update(extra)
    return dados


@pytest.mark.parametrize(
    "extra",
    [
        {"forma_pagamento_tipo": "boleto"},
        {"pagamento": "online", "forma_pagamento_tipo": "dinheiro"},
        {"pagamento": "fiado"},
        {"tipo_entrega": "drone"},
        {"nome": "   "},
        {"telefone": ""},
        {"nome": "x" * 201},
        {"tipo_entrega": "entrega", "endereco": "   "},
    ],
    ids=[
        "forma_invalida", "dinheiro_online", "pagamento_invalido", "tipo_entrega_invalido",
        "nome_vazio", "telefone_vazio", "nome_longo", "entrega_sem_endereco",
    ],
)
def test_dados_invalidos_nao_criam_pedido(client, cliente_logado, produto, extra):
    _por_no_carrinho(client, produto, 2)
    resposta = client.post("/checkout/", _dados(**extra))
    assert resposta.status_code == 200
    assert Pedido.objects.count() == 0
    assert client.session["carrinho"] == {str(produto.id): {"quantidade": 2}}
    assert any(m.level_tag == "error" for m in resposta.context["messages"])


def test_retirada_grava_endereco_da_loja_sem_coordenadas(client, cliente_logado, produto):
    _por_no_carrinho(client, produto, 1)
    resposta = client.post("/checkout/", _dados(tipo_entrega="retirada", endereco=""))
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
    assert pedido.latitude == Decimal("-6.100000")
    item = ItemPedido.objects.get(pedido=pedido)
    assert item.quantidade == 3
    assert item.preco_unitario == Decimal("7.35")
    assert "carrinho" not in client.session


def test_pedido_online_redireciona_para_pagamento(client, cliente_logado, produto):
    _por_no_carrinho(client, produto, 1)
    resposta = client.post("/checkout/", _dados(pagamento="online", forma_pagamento_tipo="cartao"))
    pedido = Pedido.objects.get()
    assert pedido.forma_pagamento == "cartao_online"
    assert resposta["Location"] == f"/pagamento/criar/{pedido.id}/"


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
    assert resposta.context["cliente_lat"] == "-6.100000"
