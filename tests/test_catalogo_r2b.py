"""Ajustes do catálogo (pedido R2b): WhatsApp só no computador, faixa de categorias do celular,
título e caminho da lista, contagens, painel do celular, home em cartões e ícones válidos."""
import re
from decimal import Decimal
from html.parser import HTMLParser

import pytest

from apps.produtos.context_processors import categorias_com_produtos
from apps.produtos.models import Categoria, Produto
from apps.produtos.templatetags.visual import ICONE_PADRAO, ICONES_POR_SLUG, NOMES_CURTOS, nome_curto_categoria

HX = {"HTTP_HX_REQUEST": "true"}

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]

# Nomes que EXISTEM e desenham algo na fonte Tabler 2.47.0 (conferidos no Chromium no pedido R2b).
# "wash-dry" existe, mas desenha só um quadrado vazio: por isso Lavanderia usa "wash-machine".
ICONES_VALIDOS = {
    "wind", "cup", "candy", "spray", "hand-stop", "sparkles", "toilet-paper", "pool",
    "trash", "brush", "bottle", "wash-machine", "package",
}


class _Leitor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def _tags(html):
    leitor = _Leitor()
    leitor.feed(html)
    return leitor.tags


def _texto(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def _h1(html):
    return _texto(re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S).group(1))


def _faixa(html):
    """O trecho da faixa de pílulas do celular (a <nav> com a classe faixa-categorias)."""
    inicio = html.index("faixa-categorias")
    return html[inicio:html.index("</nav>", inicio)]


def _criar(nome, categoria, estoque=5):
    slug = re.sub(r"[^a-z0-9]+", "-", nome.lower()).strip("-")
    return Produto.objects.create(nome=nome, slug=slug, preco=Decimal("10.00"), estoque=estoque, categoria=categoria)


@pytest.fixture
def duas_categorias():
    a = Categoria.objects.create(nome="Categoria A", slug="categoria-a")
    b = Categoria.objects.create(nome="Categoria B", slug="categoria-b")
    _criar("Alfa", a)
    _criar("Beta", a)
    _criar("Gama", b)
    return a, b


# ── WhatsApp ─────────────────────────────────────────────────────────────────

def test_botao_flutuante_so_aparece_de_md_para_cima(client):
    tags = _tags(client.get("/produtos/").content.decode())
    botao = next(a for t, a in tags if t == "a" and a.get("aria-label") == "Falar no WhatsApp")
    classes = set(botao["class"].split())

    assert "hidden" in classes and "md:flex" in classes
    assert "flex" not in classes  # só "md:flex": sem "flex" puro, que o mostraria no celular


def test_botao_flutuante_continua_ausente_no_checkout_carrinho_e_painel(client, admin_user):
    client.force_login(admin_user)
    for caminho in ("/carrinho/", "/checkout/", "/painel/"):
        assert 'aria-label="Falar no WhatsApp"' not in client.get(caminho).content.decode(), caminho


def test_menu_do_celular_tem_o_whatsapp_e_nenhuma_categoria(client, duas_categorias):
    html = client.get("/produtos/").content.decode()
    inicio = html.index('id="mobile-menu"')
    menu = html[inicio:html.index("</nav>", inicio)]
    links = [a.get("href", "") for t, a in _tags(menu) if t == "a"]

    assert "Falar no WhatsApp" in _texto(menu)
    assert any(h.startswith("https://wa.me/") for h in links)
    assert not any("categoria=" in h for h in links)


def test_pagina_do_produto_nao_tem_mais_tratamento_especial_do_zap(client, duas_categorias):
    produto = Produto.objects.get(nome="Alfa")
    tags = _tags(client.get(produto.get_absolute_url()).content.decode())
    botao = next(a for t, a in tags if t == "a" and a.get("aria-label") == "Falar no WhatsApp")

    assert "max-md:hidden" not in botao["class"]


def test_rodape_tem_o_link_do_whatsapp(client):
    html = client.get("/produtos/").content.decode()
    rodape = html[html.index("<footer"):html.index("</footer>")]

    assert "https://wa.me/" in rodape


# ── Faixa de categorias do celular ───────────────────────────────────────────

@pytest.mark.parametrize("caminho", ["/", "/produtos/"])
def test_faixa_tem_todas_e_uma_pilula_por_categoria_com_nome_curto(client, caminho):
    categorias = categorias_com_produtos()
    html = client.get(caminho).content.decode()
    faixa = _faixa(html)
    links = [a for t, a in _tags(faixa) if t == "a"]

    assert [a["data-categoria"] for a in links] == ["todas"] + [c.slug for c in categorias]
    assert links[0]["href"] == "/produtos/"
    for a, c in zip(links[1:], categorias):
        assert a["href"] == f"/produtos/?categoria={c.slug}"
        assert f">{nome_curto_categoria(c)}</a>" in faixa


def test_faixa_so_existe_abaixo_de_md_e_rola_dentro_do_proprio_bloco(client):
    faixa = next(a for t, a in _tags(client.get("/produtos/").content.decode()) if "faixa-categorias" in a.get("class", ""))
    classes = set(faixa["class"].split())

    assert {"md:hidden", "overflow-x-auto"} <= classes
    assert faixa["aria-label"] == "Categorias"


def test_faixa_na_lista_marca_a_categoria_atual_e_so_ela(client):
    categorias = categorias_com_produtos()
    escolhida = categorias[2].slug
    links = [a for t, a in _tags(_faixa(client.get("/produtos/", {"categoria": escolhida}).content.decode())) if t == "a"]
    ativos = [a["data-categoria"] for a in links if a.get("aria-current") == "page"]

    assert ativos == [escolhida]


def test_faixa_sem_categoria_marca_so_todas_e_com_duas_nao_marca_nenhuma(client):
    categorias = categorias_com_produtos()

    sem = [a for t, a in _tags(_faixa(client.get("/produtos/").content.decode())) if t == "a"]
    assert [a["data-categoria"] for a in sem if a.get("aria-current")] == ["todas"]

    duas = client.get("/produtos/", {"categoria": [categorias[0].slug, categorias[1].slug]}).content.decode()
    assert not [a for t, a in _tags(_faixa(duas)) if t == "a" and a.get("aria-current")]


def test_faixa_na_home_nao_marca_nenhum_item(client):
    assert not [a for t, a in _tags(_faixa(client.get("/").content.decode())) if t == "a" and a.get("aria-current")]


def test_barra_azul_marca_a_mesma_categoria_e_o_mais_quando_ela_esta_dentro(client):
    categorias = categorias_com_produtos()
    html = client.get("/produtos/", {"categoria": categorias[9].slug}).content.decode()
    barra = html[html.index('class="hidden md:block bg-primary'):]
    barra = barra[:barra.index("</nav>")]
    tags = _tags(barra)

    assert [a["data-categoria"] for t, a in tags if t == "a" and a.get("aria-current")] == [categorias[9].slug]
    assert any("data-categoria-mais" in a and a.get("aria-current") == "true" for t, a in tags if t == "summary")


def test_nome_curto_usa_o_dicionario_e_cai_no_nome_inteiro_se_o_slug_e_desconhecido():
    assert nome_curto_categoria(Categoria(nome="Piscina e Tratamento de Água", slug="piscina-e-tratamento-de-agua")) == "Piscina"
    assert nome_curto_categoria(Categoria(nome="Nome Qualquer Completo", slug="nao-existe")) == "Nome Qualquer Completo"
    assert all(len(v) <= 17 for v in NOMES_CURTOS.values())


# ── Home ─────────────────────────────────────────────────────────────────────

def test_home_tem_5_cartoes_de_categoria_mais_ver_todas(client):
    categorias = categorias_com_produtos()
    html = client.get("/").content.decode()
    cartoes = [a for t, a in _tags(html) if t == "a" and "data-categoria-cartao" in a]

    assert [a["data-categoria-cartao"] for a in cartoes] == [c.slug for c in categorias[:5]] + ["todas"]
    assert cartoes[-1]["href"] == "/produtos/"
    assert "Ver todas" in html
    assert all("cartao" in a["class"].split() for a in cartoes)


def test_home_sem_categorias_nao_mostra_a_secao(client):
    Produto.objects.all().delete()
    html = client.get("/").content.decode()

    assert "Compre por categoria" not in html
    assert "data-categoria-cartao" not in html and "faixa-categorias" not in html


# ── Lista: título, caminho, contagens, painel ───────────────────────────────

def test_com_uma_categoria_o_h1_e_o_caminho_levam_o_nome_dela(client, duas_categorias):
    html = client.get("/produtos/", {"categoria": "categoria-a"}).content.decode()
    caminho = re.search(r'<nav aria-label="Você está em".*?</nav>', html, re.S).group(0)

    assert _h1(html) == "Categoria A"
    assert "Categoria A" in _texto(caminho)
    assert "<title>Categoria A — Aquawoman</title>" in html
    assert "hidden" in caminho.split(">")[0] and "md:block" in caminho.split(">")[0]  # some no celular


def test_com_duas_categorias_o_h1_e_produtos(client, duas_categorias):
    html = client.get("/produtos/", {"categoria": ["categoria-a", "categoria-b"]}).content.decode()

    assert _h1(html) == "Produtos"
    assert "<title>Produtos — Aquawoman</title>" in html


def test_com_busca_o_h1_e_resultados_para(client, duas_categorias):
    html = client.get("/produtos/", {"busca": "Alfa", "categoria": "categoria-a"}).content.decode()

    assert _h1(html) == "Resultados para “Alfa”"
    assert "Resultados para “Alfa” — Aquawoman" in html


def test_busca_com_html_sai_escapada_no_titulo(client, duas_categorias):
    html = client.get("/produtos/", {"busca": "<b>x</b>"}).content.decode()

    assert "<b>x</b>" not in _h1(html) and "&lt;b&gt;x&lt;/b&gt;" in html


def test_sem_filtro_o_h1_e_produtos_e_categoria_inexistente_nao_quebra(client, duas_categorias):
    assert _h1(client.get("/produtos/").content.decode()) == "Produtos"
    assert _h1(client.get("/produtos/", {"categoria": "nao-existe"}).content.decode()) == "Produtos"


def test_resposta_htmx_traz_h1_caminho_e_title(client, duas_categorias):
    html = client.get("/produtos/", {"categoria": "categoria-b"}, **HX).content.decode()

    assert "<html" not in html
    assert _h1(html) == "Categoria B"
    assert 'aria-label="Você está em"' in html
    assert "<title>Categoria B — Aquawoman</title>" in html


def test_pagina_inteira_tem_um_so_title(client, duas_categorias):
    html = client.get("/produtos/", {"categoria": "categoria-b"}).content.decode()

    assert html.count("<title>") == 1


def test_lateral_e_painel_mostram_a_contagem_de_cada_categoria(client, duas_categorias):
    html = client.get("/produtos/", {"categoria": "categoria-b"}).content.decode()  # filtro não muda a contagem
    textos = [_texto(h) for h in re.findall(r"<label for=\"[dm]-cat-categoria-[ab]\".*?</label>", html, re.S)]

    assert sorted(textos) == ["Categoria A (2)", "Categoria A (2)", "Categoria B (1)", "Categoria B (1)"]  # lateral + painel


def test_contador_do_celular_fica_dentro_do_summary_do_painel(client, duas_categorias):
    html = client.get("/produtos/", {"categoria": "categoria-a"}).content.decode()
    resumo = next(s for s in re.findall(r"<summary.*?</summary>", html, re.S) if "Filtrar e ordenar" in s)

    assert "2 produtos" in _texto(resumo)


def test_painel_do_celular_tem_rodape_fixo_com_aplicar_e_limpar(client, duas_categorias):
    html = client.get("/produtos/", {"categoria": "categoria-a"}).content.decode()
    painel = html[html.index('id="filtros-m"'):]
    painel = painel[:painel.index("</form>")]
    rodape = next(a for t, a in _tags(painel) if "sticky" in a.get("class", "").split())

    assert "bottom-0" in rodape["class"] and "bg-white" in rodape["class"]
    assert "Aplicar" in _texto(painel[painel.index("sticky"):]) and "Limpar filtros" in _texto(painel[painel.index("sticky"):])


# ── Ícones ───────────────────────────────────────────────────────────────────

def test_todo_icone_de_categoria_esta_na_lista_de_nomes_validos():
    usados = {nome.removeprefix("ti-") for nome in ICONES_POR_SLUG.values()} | {ICONE_PADRAO.removeprefix("ti-")}

    assert usados <= ICONES_VALIDOS, usados - ICONES_VALIDOS
    assert ICONES_POR_SLUG["lavanderia-e-saboes"] == "ti-wash-machine"
