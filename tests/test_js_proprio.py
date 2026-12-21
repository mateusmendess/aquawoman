"""JavaScript só em arquivos próprios (pedido R1b).

Regra: nada de <script> com código nem atributo de evento (onclick etc.) dentro das páginas.
Com isso uma CSP (política de segurança do navegador) poderá recusar script solto sem quebrar o site.
"""
import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.urls import reverse

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto

RAIZ = Path(__file__).resolve().parent.parent
TEMPLATES = sorted((RAIZ / "templates").rglob("*.html"))
JS = RAIZ / "static" / "js"
ARQUIVOS_JS = ["main.js", "busca.js", "produto.js", "produtos-lista.js", "checkout.js", "endereco.js", "confirmacao.js", "painel.js"]

# <script> sem src (a não ser o <script type="application/json"> do json_script).
SCRIPT_INLINE = re.compile(r"<script\b(?![^>]*\bsrc\s*=)(?![^>]*type\s*=\s*[\"']application/json[\"'])", re.I)
# Atributo de evento: espaço + on + letras + "=" (e não "==" de um {% if %}).
ATRIBUTO_EVENTO = re.compile(r"\son[a-z]+\s*=(?!=)", re.I)
# Mesmo atributo escrito dentro de uma string de HTML montado em .js ou .py.
EVENTO_EM_STRING = re.compile(r"\bon(?:click|change|input|submit|keyup|keydown|keypress|load|error|focus|blur)\s*=", re.I)


def _sem_comentarios(texto):
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S)
    texto = re.sub(r"\{#.*?#\}", "", texto, flags=re.S)
    return re.sub(r"\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}", "", texto, flags=re.S)


def _js_carregados(html):
    return re.findall(r"""<script\b[^>]*\bsrc=["'][^"']*?/static/js/([\w.-]+)["']""", html)


# --- (a) varredura do código-fonte -------------------------------------------------------------

def test_a_busca_acha_os_templates():
    assert len(TEMPLATES) >= 10


@pytest.mark.parametrize("arquivo", TEMPLATES, ids=lambda a: a.relative_to(RAIZ).as_posix())
def test_template_sem_script_inline_nem_atributo_de_evento(arquivo):
    texto = _sem_comentarios(arquivo.read_text(encoding="utf-8"))
    assert not SCRIPT_INLINE.search(texto), "tem <script> com código dentro da página: mova para static/js/"
    assert not ATRIBUTO_EVENTO.search(texto), "tem onclick/onchange/oninput...: use data-acao e o arquivo .js"


def test_nenhum_js_nem_python_monta_html_com_onclick():
    fontes = list(JS.glob("*.js")) + [p for p in (RAIZ / "apps").rglob("*.py") if "migrations" not in p.parts]
    for arquivo in fontes:
        assert not EVENTO_EM_STRING.search(arquivo.read_text(encoding="utf-8")), arquivo.name


# --- (c) os arquivos .js ---------------------------------------------------------------------

@pytest.mark.parametrize("nome", ARQUIVOS_JS)
def test_arquivo_js_existe_nao_esta_vazio_e_nao_tem_template(nome):
    arquivo = JS / nome
    assert arquivo.is_file()
    texto = arquivo.read_text(encoding="utf-8")
    assert len(texto.strip()) > 200
    # Arquivo estático não passa pelo template: "{{" ou "{%" ali nunca seria preenchido.
    assert "{{" not in texto and "{%" not in texto


# --- (e) código morto ------------------------------------------------------------------------

def test_main_js_nao_tem_o_setAtivo_morto_e_define_o_csrf():
    texto = (JS / "main.js").read_text(encoding="utf-8")
    assert "setAtivo" not in texto
    assert "function csrfToken()" in texto


def test_nenhum_js_depende_de_funcao_chamada_pelo_html():
    # Os arquivos de página não definem função global: tudo fica dentro de uma função anônima.
    for nome in ["busca.js", "produto.js", "produtos-lista.js", "checkout.js", "endereco.js", "confirmacao.js", "painel.js"]:
        texto = (JS / nome).read_text(encoding="utf-8")
        assert not re.search(r"^(?:function|var|let|const)\s", texto, flags=re.M), nome


# --- (b) e (d) páginas renderizadas ----------------------------------------------------------

@pytest.fixture
def ambiente(client, admin_user):
    """Cliente logado (sessão), carrinho com 1 item, 2 pedidos (com e sem pin) e um usuário da equipe."""
    categoria = Categoria.objects.create(nome="Categoria 1", slug="categoria-1")
    produto = Produto.objects.create(
        nome="Produto 1", slug="produto-1", preco=Decimal("10.00"), estoque=5, categoria=categoria
    )
    cliente = Cliente.objects.create(
        nome="Pessoa 1",
        email="pessoa1@exemplo.test",
        telefone="00000000000",
        endereco="Rua Exemplo, 1",
        latitude=Decimal("-6.100000"),
        longitude=Decimal("-49.900000"),
        senha_hash="hash-ficticio",
    )
    pedidos = []
    for lat, lng in [(Decimal("-6.070000"), Decimal("-49.870000")), (None, None)]:
        pedido = Pedido.objects.create(
            nome="Pessoa 1", telefone="00000000000", endereco="Rua Exemplo, 1", total=Decimal("10.00"),
            latitude=lat, longitude=lng, cliente=cliente, forma_recebimento="entrega",
        )
        ItemPedido.objects.create(pedido=pedido, produto=produto, quantidade=1, preco_unitario=Decimal("10.00"))
        pedidos.append(pedido)
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao["cliente_nome"] = "Pessoa"
    sessao["carrinho"] = {str(produto.id): {"quantidade": 1}}
    sessao.save()
    client.force_login(admin_user)  # painel: usuário da equipe (is_staff)
    return {"pedido": pedidos[0], "categoria": categoria}


PAGINAS = [
    # busca.js (campo de busca do topo e da home) vem logo depois do main.js em toda página da loja; o painel e o checkout não têm busca.
    ("home", lambda a: reverse("produtos:home"), ["main.js", "busca.js"]),
    ("produtos", lambda a: reverse("produtos:lista"), ["main.js", "busca.js", "produtos-lista.js"]),
    ("produtos-categoria", lambda a: reverse("produtos:lista") + "?categoria=categoria-1", ["main.js", "busca.js", "produtos-lista.js"]),
    ("produto", lambda a: reverse("produtos:detalhe", args=["produto-1"]), ["main.js", "busca.js", "produto.js"]),
    ("carrinho", lambda a: reverse("pedidos:carrinho"), ["main.js", "busca.js"]),
    ("checkout", lambda a: reverse("pedidos:checkout"), ["main.js", "checkout.js", "endereco.js"]),
    ("login", lambda a: reverse("clientes:login"), ["main.js", "busca.js", "conta.js"]),
    ("cadastro", lambda a: reverse("clientes:cadastro"), ["main.js", "busca.js", "conta.js"]),
    ("minha-conta", lambda a: reverse("clientes:minha_conta"), ["main.js", "busca.js"]),
    ("editar-conta", lambda a: reverse("clientes:editar_conta"), ["main.js", "busca.js", "conta.js", "endereco.js"]),
    ("meus-pedidos", lambda a: reverse("pedidos:meus_pedidos"), ["main.js", "busca.js"]),
    ("confirmacao", lambda a: reverse("pedidos:confirmacao", args=[a["pedido"].id]), ["main.js", "busca.js", "confirmacao.js"]),
    ("painel", lambda a: reverse("dashboard:home"), ["main.js", "painel.js"]),
]


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
@pytest.mark.parametrize("nome,caminho,esperados", PAGINAS, ids=[p[0] for p in PAGINAS])
def test_pagina_sem_js_solto_e_com_os_arquivos_certos(client, ambiente, nome, caminho, esperados):
    resposta = client.get(caminho(ambiente))
    assert resposta.status_code == 200
    html = resposta.content.decode()

    assert not SCRIPT_INLINE.search(html), f"{nome}: <script> com código dentro da página"
    assert not ATRIBUTO_EVENTO.search(html), f"{nome}: atributo de evento (onclick etc.) na página"
    # Lista exata e em ordem: main.js sempre primeiro e cada arquivo UMA vez só.
    assert _js_carregados(html) == esperados, nome
    assert 'name="csrf-token"' in html


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_checkout_carrega_o_js_uma_vez_e_no_bloco_certo(client, ambiente):
    html = client.get(reverse("pedidos:checkout")).content.decode()
    assert html.count("js/checkout.js") == 1
    # O <script> fica depois do </main> (bloco extra_js do base.html), não dentro do conteúdo.
    assert html.index("js/checkout.js") > html.index("</main>")


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_meta_csrf_traz_o_token_que_o_js_usa(client, ambiente):
    resposta = client.get(reverse("pedidos:checkout"))
    html = resposta.content.decode()
    token = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)
    assert len(token) >= 32
    assert "{{" not in token


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_botoes_do_html_usam_data_acao_que_existe_no_js(client, ambiente):
    """Todo data-acao do HTML tem uma ação com o mesmo nome no .js da página (e vice-versa)."""
    por_pagina = {
        "checkout": (reverse("pedidos:checkout"), "checkout.js"),
        "editar-conta": (reverse("clientes:editar_conta"), "conta.js"),
        "painel": (reverse("dashboard:home"), "painel.js"),
        "produtos": (reverse("produtos:lista"), "produtos-lista.js"),
        "home": (reverse("produtos:home"), "main.js"),
        "produto": (reverse("produtos:detalhe", args=["produto-1"]), "produto.js"),
    }
    for nome, (caminho, arquivo) in por_pagina.items():
        html = client.get(caminho).content.decode()
        usadas = set(re.findall(r'data-acao="([\w-]+)"', html))
        assert usadas, nome
        js = (JS / arquivo).read_text(encoding="utf-8")
        if 'id="endereco"' in html:  # componente de endereço: tem o próprio arquivo
            js += (JS / "endereco.js").read_text(encoding="utf-8")
        # main.js (menu) vale em todas as páginas; o do menu aparece em todas.
        main = (JS / "main.js").read_text(encoding="utf-8")
        for acao in usadas:
            assert f"'{acao}'" in js or f"'{acao}'" in main, f"{nome}: ação {acao} sem código no {arquivo}"
