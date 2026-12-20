from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.pedidos.carrinho import Carrinho
from apps.pedidos.estoque import EstoqueInsuficiente, devolver, mudar_status, reservar
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


@pytest.fixture
def categoria():
    return Categoria.objects.create(nome="Categoria 1", slug="categoria-1")


@pytest.fixture
def produto(categoria):
    return Produto.objects.create(
        nome="Produto 1", slug="produto-1", preco=Decimal("10.00"), estoque=5, categoria=categoria
    )


@pytest.fixture
def produto2(categoria):
    return Produto.objects.create(
        nome="Produto 2", slug="produto-2", preco=Decimal("4.00"), estoque=5, categoria=categoria
    )


@pytest.fixture
def cliente_logado(client):
    cliente = Cliente.objects.create(
        nome="Pessoa 1", email="pessoa1@exemplo.test", telefone="00000000000", senha_hash="hash-ficticio"
    )
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao.save()
    return cliente


def _pedido(*itens, status="pendente"):
    pedido = Pedido.objects.create(
        nome="Pessoa 1", telefone="00000000000", endereco="Rua Exemplo, 1", status=status
    )
    for produto, quantidade in itens:
        ItemPedido.objects.create(
            pedido=pedido, produto=produto, quantidade=quantidade, preco_unitario=produto.preco
        )
    return pedido


def _estoque(produto):
    return Produto.objects.get(pk=produto.pk).estoque


def _comprar(client, *itens):
    sessao = client.session
    sessao["carrinho"] = {str(p.id): {"quantidade": q} for p, q in itens}
    sessao.save()
    return client.post("/checkout/", {
        "nome": "Pessoa 1",
        "telefone": "00000000000",
        "recebimento": "entrega",
        "rua": "Rua Exemplo",
        "numero": "1",
        "bairro": "Centro",
        "cidade": "Parauapebas",
        "pagamento": "dinheiro",
    })


# --- checkout ---

@pytest.mark.parametrize("quantidade, sobra", [(2, 3), (5, 0)], ids=["parcial", "estoque_exato"])
def test_checkout_baixa_estoque_e_marca_reserva(client, cliente_logado, produto, quantidade, sobra):
    _comprar(client, (produto, quantidade))
    assert Pedido.objects.get().estoque_reservado is True
    assert _estoque(produto) == sobra


def test_estoque_que_muda_antes_de_gravar_nao_cria_pedido(
    client, cliente_logado, produto, produto2, monkeypatch
):
    # Outro cliente leva o Produto 2 depois da última releitura do carrinho e antes da gravação.
    itens_original = Carrinho.itens

    def itens_e_outro_cliente_compra(self, recarregar=False):
        itens = itens_original(self, recarregar=recarregar)
        if recarregar:
            Produto.objects.filter(pk=produto2.pk).update(estoque=1)
        return itens

    monkeypatch.setattr(Carrinho, "itens", itens_e_outro_cliente_compra)
    resposta = _comprar(client, (produto, 2), (produto2, 3))
    assert resposta.status_code == 302
    assert resposta["Location"] == "/carrinho/"
    assert Pedido.objects.count() == 0
    assert ItemPedido.objects.count() == 0
    assert _estoque(produto) == 5
    assert _estoque(produto2) == 1
    assert set(client.session["carrinho"]) == {str(produto.id), str(produto2.id)}
    mensagens = [str(m) for m in client.get("/carrinho/").context["messages"]]
    assert "Sem estoque suficiente de: Produto 2" in mensagens


# --- reservar / devolver ---

def test_reservar_soma_itens_do_mesmo_produto(produto):
    pedido = _pedido((produto, 3), (produto, 3))
    with pytest.raises(EstoqueInsuficiente) as erro:
        reservar(pedido)
    assert erro.value.nomes == ["Produto 1"]
    assert _estoque(produto) == 5

    pedido = _pedido((produto, 3), (produto, 2))
    reservar(pedido)
    assert _estoque(produto) == 0


def test_reservar_e_devolver_duas_vezes_valem_uma(produto):
    pedido = _pedido((produto, 2))
    # Cópia desatualizada: a regra vale pelo que está no banco, não pelo objeto na memória.
    copia = Pedido.objects.get(pk=pedido.pk)
    reservar(pedido)
    reservar(copia)
    assert _estoque(produto) == 3
    copia = Pedido.objects.get(pk=pedido.pk)
    devolver(pedido)
    devolver(copia)
    assert _estoque(produto) == 5


@pytest.mark.skipif(
    connection.vendor != "postgresql", reason="SQLite não tem SELECT ... FOR UPDATE; roda no CI (PostgreSQL)"
)
def test_reserva_trava_pedido_e_produtos_em_ordem(produto, produto2):
    pedido = _pedido((produto2, 1), (produto, 1))
    with CaptureQueriesContext(connection) as consultas:
        reservar(pedido)
    travas = [c["sql"] for c in consultas if "FOR UPDATE" in c["sql"]]
    assert len(travas) == 2
    assert 'FROM "pedidos_pedido"' in travas[0]
    assert 'FROM "produtos_produto"' in travas[1]
    assert 'ORDER BY "produtos_produto"."id" ASC' in travas[1]


# --- mudar_status ---

def test_cancelar_devolve_uma_vez_e_reabrir_reserva_de_novo(produto):
    pedido = _pedido((produto, 2))
    reservar(pedido)
    mudar_status(pedido, "cancelado")
    assert _estoque(produto) == 5
    mudar_status(pedido, "cancelado")
    assert _estoque(produto) == 5
    mudar_status(pedido, "confirmado")
    pedido.refresh_from_db()
    assert (pedido.status, pedido.estoque_reservado) == ("confirmado", True)
    assert _estoque(produto) == 3


def test_cancelar_pedido_sem_reserva_nao_inventa_estoque(produto):
    # Pedidos anteriores a esta regra têm estoque_reservado=False.
    pedido = _pedido((produto, 2))
    mudar_status(pedido, "cancelado")
    assert _estoque(produto) == 5


def test_reabrir_sem_estoque_recusa_e_mantem_cancelado(produto):
    pedido = _pedido((produto, 2), status="cancelado")
    Produto.objects.filter(pk=produto.pk).update(estoque=1)
    with pytest.raises(EstoqueInsuficiente):
        mudar_status(pedido, "pendente")
    pedido.refresh_from_db()
    assert (pedido.status, pedido.estoque_reservado) == ("cancelado", False)
    assert _estoque(produto) == 1


def test_status_invalido_levanta_erro(produto):
    pedido = _pedido((produto, 2))
    with pytest.raises(ValueError):
        mudar_status(pedido, "voando")
    pedido.refresh_from_db()
    assert pedido.status == "pendente"


# --- painel ---

def _mudar_no_painel(cliente_http, pedido, status):
    return cliente_http.post(reverse("dashboard:atualizar_status", args=[pedido.id]), {"status": status})


def _niveis(resposta):
    return [m.level_tag for m in resposta.wsgi_request._messages]


def test_painel_avancar_status_nao_mexe_no_estoque(admin_client, produto):
    pedido = _pedido((produto, 2))
    reservar(pedido)
    for status in ["confirmado", "em_entrega", "entregue", "confirmado", "entregue"]:
        resposta = _mudar_no_painel(admin_client, pedido, status)
        assert resposta["Location"] == "/painel/"
        pedido.refresh_from_db()
        assert pedido.status == status
        assert _estoque(produto) == 3


def test_painel_cancela_e_devolve(admin_client, produto):
    pedido = _pedido((produto, 2))
    reservar(pedido)
    resposta = _mudar_no_painel(admin_client, pedido, "cancelado")
    assert _niveis(resposta) == ["success"]
    assert _estoque(produto) == 5


def test_painel_reabrir_sem_estoque_avisa_e_nao_muda(admin_client, produto):
    pedido = _pedido((produto, 6), status="cancelado")
    resposta = _mudar_no_painel(admin_client, pedido, "pendente")
    assert resposta.status_code == 302
    assert _niveis(resposta) == ["error"]
    pedido.refresh_from_db()
    assert pedido.status == "cancelado"


def test_painel_get_responde_405(admin_client, produto):
    pedido = _pedido((produto, 2))
    resposta = admin_client.get(reverse("dashboard:atualizar_status", args=[pedido.id]))
    assert resposta.status_code == 405


@pytest.mark.parametrize("dados", [{"status": "voando"}, {}], ids=["desconhecido", "ausente"])
def test_painel_status_invalido_nao_muda_nada(admin_client, produto, dados):
    pedido = _pedido((produto, 2))
    resposta = admin_client.post(reverse("dashboard:atualizar_status", args=[pedido.id]), dados)
    assert resposta.status_code == 302
    assert _niveis(resposta) == ["error"]
    pedido.refresh_from_db()
    assert pedido.status == "pendente"


@pytest.mark.parametrize("logado", [False, True], ids=["anonimo", "usuario_comum"])
def test_painel_quem_nao_e_staff_nao_muda_nada(client, django_user_model, produto, logado):
    if logado:
        client.force_login(django_user_model.objects.create_user(username="pessoa1"))
    pedido = _pedido((produto, 2))
    reservar(pedido)
    resposta = _mudar_no_painel(client, pedido, "cancelado")
    assert "/admin/login/" in resposta["Location"]
    pedido.refresh_from_db()
    assert pedido.status == "pendente"
    assert _estoque(produto) == 3


# --- admin do Django ---

def test_admin_pedido_status_e_itens_so_leitura(admin_client, produto):
    pedido = _pedido((produto, 2))
    item = pedido.itens.get()
    url = reverse("admin:pedidos_pedido_change", args=[pedido.id])
    resposta = admin_client.get(url)
    assert resposta.status_code == 200
    assert "status" not in resposta.context["adminform"].form.fields
    assert "estoque_reservado" not in resposta.context["adminform"].form.fields

    # Mesmo forçando os campos no POST, nada muda (e o resto do pedido segue editável).
    resposta = admin_client.post(url, {
        "nome": "Pessoa 2", "telefone": "00000000000", "endereco": "Rua Exemplo, 1",
        "forma_recebimento": "entrega", "forma_pagamento": "dinheiro", "total": "20.00",
        "status": "entregue", "estoque_reservado": "on",
        "itens-TOTAL_FORMS": "1", "itens-INITIAL_FORMS": "1",
        "itens-0-id": item.id, "itens-0-pedido": pedido.id, "itens-0-produto": produto.id,
        "itens-0-quantidade": "9", "itens-0-DELETE": "on",
    })
    assert resposta.status_code == 302
    pedido.refresh_from_db()
    assert (pedido.nome, pedido.status, pedido.estoque_reservado) == ("Pessoa 2", "pendente", False)
    assert pedido.itens.get().quantidade == 2


def test_admin_lista_de_pedidos_nao_edita_status(admin_client, produto):
    _pedido((produto, 2))
    resposta = admin_client.get(reverse("admin:pedidos_pedido_changelist"))
    assert resposta.status_code == 200
    assert resposta.context["cl"].formset is None


def test_admin_item_avulso_so_leitura(admin_client, produto):
    item = _pedido((produto, 2)).itens.get()
    assert admin_client.get(reverse("admin:pedidos_itempedido_add")).status_code == 403
    url = reverse("admin:pedidos_itempedido_change", args=[item.id])
    assert admin_client.get(url).status_code == 200
    assert admin_client.post(url, {"quantidade": "9"}).status_code == 403
    assert admin_client.post(reverse("admin:pedidos_itempedido_delete", args=[item.id]), {"post": "yes"}).status_code == 403
