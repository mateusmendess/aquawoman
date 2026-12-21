"""Identidade visual e acessibilidade do site da loja (pedido 15a)."""
import re
from html.parser import HTMLParser

import pytest
from django.contrib.auth.hashers import make_password
from django.urls import reverse

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


class _Leitor(HTMLParser):
    """Guarda as tags da página com os atributos, para conferir sem depender de ordem."""

    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def _tags(html):
    leitor = _Leitor()
    leitor.feed(html)
    return leitor.tags


def _campos_sem_rotulo(html):
    tags = _tags(html)
    rotulados = {a.get("for") for t, a in tags if t == "label" and a.get("for")}
    return [
        a.get("name")
        for t, a in tags
        if t in ("input", "select", "textarea")
        and a.get("type") not in ("hidden", "submit")
        and a.get("id") not in rotulados
    ]


@pytest.fixture
def produto():
    categoria = Categoria.objects.create(nome="Limpeza", slug="limpeza")
    return Produto.objects.create(
        nome="Detergente Teste",
        slug="detergente-teste",
        descricao="Frasco 500 ml",
        preco="2.99",
        estoque=5,
        categoria=categoria,
    )


@pytest.fixture
def cliente_logado(client):
    cliente = Cliente.objects.create(
        nome="Pessoa Um", email="pessoa1@example.com", senha_hash=make_password("senha-de-teste")
    )
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao["cliente_nome"] = "Pessoa"
    sessao.save()
    return cliente


@pytest.mark.parametrize("caminho", ["/", "/produtos/", "/carrinho/", "/login/", "/cadastro/"])
def test_pagina_principal_tem_um_unico_h1(client, produto, caminho):
    resposta = client.get(caminho)

    assert resposta.status_code == 200
    assert sum(1 for tag, _ in _tags(resposta.content.decode()) if tag == "h1") == 1


@pytest.mark.parametrize("caminho", ["/minha-conta/", "/editar-conta/", "/meus-pedidos/", "/checkout/"])
def test_paginas_do_cliente_tem_um_h1_e_campos_rotulados(client, produto, cliente_logado, caminho):
    client.post(reverse("pedidos:carrinho_adicionar", args=[produto.id]))

    resposta = client.get(caminho)
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert sum(1 for tag, _ in _tags(html) if tag == "h1") == 1
    assert _campos_sem_rotulo(html) == []


@pytest.mark.parametrize("caminho", ["/produtos/", "/login/", "/cadastro/"])
def test_campos_tem_rotulo_ligado_ao_id(client, produto, caminho):
    assert _campos_sem_rotulo(client.get(caminho).content.decode()) == []


@pytest.mark.parametrize("caminho", ["/", "/produtos/"])
def test_sem_ciano_como_texto_e_logo_propria_na_barra(client, produto, caminho):
    html = client.get(caminho).content.decode()
    barra = html[html.index("<nav"):html.index("</nav>")]

    assert not re.search(r"text-(\[#29AADF\]|ciano\b)", html, re.IGNORECASE)
    assert "i.imgur.com" not in barra
    assert "img/logo.png" in barra
    assert "O segredo está na limpeza!" in barra


def test_busca_do_topo_tem_rotulo_ligado_ao_campo_e_e_um_combobox(client):
    html = client.get("/produtos/").content.decode()
    tags = _tags(html)

    assert re.search(r'<label for="busca-topo"[^>]*>\s*Buscar produto\s*</label>', html)
    campo = next(a for t, a in tags if a.get("id") == "busca-topo")
    assert campo["role"] == "combobox"
    assert campo["aria-controls"] == "sugestoes-topo"
    assert campo["aria-autocomplete"] == "list"
    assert campo["aria-expanded"] == "false"
    lista = next(a for t, a in tags if a.get("id") == "sugestoes-topo")
    assert lista["role"] == "listbox"


@pytest.mark.parametrize("caminho", ["/produtos/", "/produtos/?busca=deter"])
def test_botao_do_produto_disponivel(client, produto, caminho):
    html = client.get(caminho).content.decode()

    assert "Adicionar" in html
    assert "hx-post" in html
    assert "+ Carrinho" not in html


def test_botoes_so_com_icone_tem_nome_e_icones_sao_decorativos(client, produto):
    client.post(reverse("pedidos:carrinho_adicionar", args=[produto.id]))

    for caminho in ["/", "/produtos/", "/carrinho/"]:
        tags = _tags(client.get(caminho).content.decode())
        icones = [a for t, a in tags if t == "i" and "ti " in a.get("class", "")]
        assert icones
        assert all(a.get("aria-hidden") == "true" for a in icones), caminho

        menu = next(a for t, a in tags if t == "button" and a.get("id") == "btn-menu")
        assert menu["aria-label"]
        assert menu["aria-expanded"] == "false"
        assert menu["aria-controls"] == "mobile-menu"

    rotulos = {a.get("aria-label") for t, a in _tags(client.get("/carrinho/").content.decode())}
    assert "Diminuir quantidade de Detergente Teste" in rotulos
    assert "Aumentar quantidade de Detergente Teste" in rotulos

    lista = client.get("/produtos/").content.decode()
    buscar = next(a for t, a in _tags(lista) if t == "button" and a.get("aria-label") == "Buscar")
    assert buscar["type"] == "submit"


def test_opcoes_do_checkout_sao_radios_de_verdade(client, produto, cliente_logado, pix_ligado):
    client.post(reverse("pedidos:carrinho_adicionar", args=[produto.id]))

    tags = _tags(client.get("/checkout/").content.decode())
    radios = [a for t, a in tags if t == "input" and a.get("type") == "radio"]

    assert [a["value"] for a in radios if a["name"] == "recebimento"] == ["entrega", "retirada"]
    assert [a["value"] for a in radios if a["name"] == "pagamento"] == ["pix_agora", "dinheiro", "cartao", "pix"]
    assert [a["value"] for a in radios if "checked" in a] == ["entrega", "pix_agora"]
    assert not any("aria-pressed" in a for _, a in tags)


def test_mensagem_de_erro_fica_fixa_com_botao_de_fechar(client, cliente_logado):
    # Carrinho vazio no checkout: erro por messages (o erro do login agora aparece dentro do cartão, ver test_conta_r4.py).
    resposta = client.get("/checkout/", follow=True)
    tags = _tags(resposta.content.decode())

    mensagem = next(a for _, a in tags if "django-message" in a.get("class", "").split())
    assert mensagem["role"] == "alert"
    assert any(t == "button" and a.get("aria-label") == "Fechar mensagem" for t, a in tags)


def test_mensagem_de_sucesso_sai_sozinha(client, cliente_logado):
    resposta = client.post("/logout/", follow=True)
    tags = _tags(resposta.content.decode())

    mensagem = next(a for _, a in tags if "django-message" in a.get("class", "").split())
    assert mensagem["role"] == "status"
    assert not any(a.get("aria-label") == "Fechar mensagem" for _, a in tags)
