"""Catálogo da loja (pedido R2): lista com filtros, busca com sugestões, página do produto, home e base."""
import json
import re
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.produtos.models import Categoria, Produto

RAIZ = Path(__file__).resolve().parent.parent
HX = {"HTTP_HX_REQUEST": "true"}
WHATSAPP = "https://wa.me/5594984000463"

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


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


def _criar(nome, categoria, preco="10.00", estoque=5, **extra):
    slug = re.sub(r"[^a-z0-9]+", "-", nome.lower()).strip("-")
    return Produto.objects.create(nome=nome, slug=slug, preco=Decimal(preco), estoque=estoque, categoria=categoria, **extra)


@pytest.fixture
def cat_a():
    return Categoria.objects.create(nome="Categoria A", slug="categoria-a")


@pytest.fixture
def cat_b():
    return Categoria.objects.create(nome="Categoria B", slug="categoria-b")


def _nomes(resposta):
    return [p.nome for p in resposta.context["produtos"]]


# --- Lista ---------------------------------------------------------------------------------------

def test_lista_e_uma_grade_plana_sem_agrupar_por_categoria(client, cat_a, cat_b):
    _criar("Alfa", cat_a)
    _criar("Beta", cat_b)

    resposta = client.get("/produtos/", {"categoria": ["categoria-a", "categoria-b"]})
    html = resposta.content.decode()

    assert _nomes(resposta) == ["Alfa", "Beta"]
    assert html.count('id="grade-produtos"') == 1
    assert "categorias_com_produtos" not in resposta.context


def test_filtros_combinados_categoria_busca_estoque_e_ordem(client, cat_a, cat_b):
    _criar("Cloro Barato", cat_a, preco="5.00")
    _criar("Cloro Caro", cat_a, preco="50.00")
    _criar("Cloro Esgotado", cat_a, preco="9.00", estoque=0)
    _criar("Cloro de Outra", cat_b, preco="7.00")
    _criar("Detergente", cat_a, preco="3.00")

    resposta = client.get("/produtos/", {"categoria": "categoria-a", "busca": "cloro", "estoque": "1", "ordem": "maior-preco"})

    assert _nomes(resposta) == ["Cloro Caro", "Cloro Barato"]
    assert resposta.context["total"] == 2
    # Sem o filtro de estoque o esgotado volta; com duas categorias a outra também.
    resposta = client.get("/produtos/", {"categoria": ["categoria-a", "categoria-b"], "busca": "cloro"})
    assert set(_nomes(resposta)) == {"Cloro Barato", "Cloro Caro", "Cloro Esgotado", "Cloro de Outra"}


def test_ordem_de_preco_e_de_destaques(client, cat_a):
    _criar("Nome Z", cat_a, preco="1.00")
    _criar("Nome M", cat_a, preco="30.00", destaque=True)
    _criar("Nome A", cat_a, preco="20.00")

    def nomes(ordem):
        return _nomes(client.get("/produtos/", {"categoria": "categoria-a", "ordem": ordem}))

    assert nomes("nome") == ["Nome A", "Nome M", "Nome Z"]
    assert nomes("menor-preco") == ["Nome Z", "Nome A", "Nome M"]
    assert nomes("maior-preco") == ["Nome M", "Nome A", "Nome Z"]
    assert nomes("destaques") == ["Nome M", "Nome A", "Nome Z"]
    assert nomes("ordem-que-nao-existe") == ["Nome A", "Nome M", "Nome Z"]


def test_so_estoque_vem_desligado_por_padrao(client, cat_a):
    _criar("Com", cat_a)
    _criar("Sem", cat_a, estoque=0)

    padrao = client.get("/produtos/", {"categoria": "categoria-a"})
    ligado = client.get("/produtos/", {"categoria": "categoria-a", "estoque": "1"})

    assert _nomes(padrao) == ["Com", "Sem"]
    assert _nomes(ligado) == ["Com"]
    assert not re.search(r'name="estoque"[^>]*\bchecked\b', padrao.content.decode())
    assert re.search(r'name="estoque"[^>]*\bchecked\b', ligado.content.decode())


def test_inativos_nunca_aparecem_na_lista(client, cat_a):
    _criar("Visivel", cat_a)
    _criar("Escondido", cat_a, ativo=False)
    inativa = Categoria.objects.create(nome="Categoria Inativa", slug="categoria-inativa", ativo=False)
    _criar("Em Categoria Inativa", inativa)

    assert _nomes(client.get("/produtos/", {"busca": "Visivel"})) == ["Visivel"]
    assert _nomes(client.get("/produtos/", {"busca": "Escondido"})) == []
    assert _nomes(client.get("/produtos/", {"busca": "Em Categoria Inativa"})) == []
    assert _nomes(client.get("/produtos/", {"categoria": "categoria-inativa"})) == []


def test_paginacao_de_24_em_24_e_botao_mostrar_mais_some_no_fim(client, cat_a):
    for i in range(30):
        _criar(f"Item {i:02d}", cat_a)

    primeira = client.get("/produtos/", {"categoria": "categoria-a"})
    assert len(_nomes(primeira)) == 24
    assert "Mostrar mais" in primeira.content.decode()
    assert "pagina=2" in primeira.context["url_proxima"]

    # O htmx pede a página 2: só os 6 cartões que faltam, sem layout, e o botão novo vem vazio (some).
    segunda = client.get("/produtos/", {"categoria": "categoria-a", "pagina": "2"}, **HX)
    html2 = segunda.content.decode()
    assert _nomes(segunda) == [f"Item {i:02d}" for i in range(24, 30)]
    assert "<html" not in html2
    assert html2.count("<article") == 6
    assert 'id="mais-produtos"' in html2 and 'hx-swap-oob="true"' in html2
    assert "Mostrar mais" not in html2

    # A URL compartilhada com pagina=2 abre direto com tudo desde o começo.
    direta = client.get("/produtos/", {"categoria": "categoria-a", "pagina": "2"})
    assert len(_nomes(direta)) == 30
    assert "Mostrar mais" not in direta.content.decode()


@pytest.mark.parametrize("pagina", ["abc", "0", "-3", "", "999"])
def test_numero_de_pagina_invalido_nao_quebra(client, cat_a, pagina):
    for i in range(30):
        _criar(f"Item {i:02d}", cat_a)

    resposta = client.get("/produtos/", {"categoria": "categoria-a", "pagina": pagina})

    assert resposta.status_code == 200
    assert len(_nomes(resposta)) in (24, 30)


def test_mostrar_mais_depois_do_fim_nao_repete_cartoes(client, cat_a):
    _criar("Unico", cat_a)

    resposta = client.get("/produtos/", {"categoria": "categoria-a", "pagina": "5"}, **HX)

    assert resposta.status_code == 200
    assert "<article" not in resposta.content.decode()


def test_htmx_devolve_so_o_pedaco_e_a_resposta_avisa_os_caches(client, cat_a):
    _criar("Alfa", cat_a)

    parcial = client.get("/produtos/", {"categoria": "categoria-a"}, **HX)
    inteira = client.get("/produtos/", {"categoria": "categoria-a"})

    assert "<html" not in parcial.content.decode()
    assert 'id="grade-produtos"' in parcial.content.decode()
    assert "<html" in inteira.content.decode()
    for resposta in (parcial, inteira):
        assert "HX-Request" in resposta["Vary"]


def test_voltar_do_navegador_pede_a_pagina_inteira(client, cat_a):
    # Com o cache do histórico desligado, o htmx refaz o pedido ao voltar e manda este cabeçalho extra.
    _criar("Alfa", cat_a)

    resposta = client.get(
        "/produtos/", {"categoria": "categoria-a"}, HTTP_HX_REQUEST="true", HTTP_HX_HISTORY_RESTORE_REQUEST="true"
    )

    assert "<html" in resposta.content.decode()
    assert "hx-history-elt" in resposta.content.decode()
    assert "HX-History-Restore-Request" in resposta["Vary"]


def test_estado_vazio_tem_texto_e_botao_limpar_filtros(client, cat_a):
    resposta = client.get("/produtos/", {"categoria": "categoria-a", "busca": "nada-parecido"})
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert "Nenhum produto encontrado" in html
    assert "Limpar filtros" in html
    assert 'id="grade-produtos"' not in html


def test_contagem_mostra_a_categoria_quando_ha_uma_so(client, cat_a, cat_b):
    _criar("Alfa", cat_a)
    _criar("Beta", cat_a)
    _criar("Gama", cat_b)

    uma = client.get("/produtos/", {"categoria": "categoria-a"}).content.decode()
    duas = client.get("/produtos/", {"categoria": ["categoria-a", "categoria-b"]}).content.decode()

    assert "2 produtos</b> em Categoria A" in uma
    assert "3 produtos</b>" in duas and "</b> em Categoria" not in duas


def test_lista_sem_consulta_em_loop(client, cat_a):
    for i in range(20):
        _criar(f"Item {i:02d}", cat_a)

    with CaptureQueriesContext(connection) as poucos:
        client.get("/produtos/", {"categoria": "categoria-a"})
    for i in range(20, 24):
        _criar(f"Item {i:02d}", cat_a)
    with CaptureQueriesContext(connection) as muitos:
        client.get("/produtos/", {"categoria": "categoria-a"})

    # Mais produtos não geram mais consultas (a categoria vem junto, por select_related).
    assert len(muitos) == len(poucos)
    assert len(muitos) <= 8


def test_filtros_da_pagina_tem_ids_unicos_e_rotulos(client, cat_a):
    _criar("Alfa", cat_a)
    tags = _tags(client.get("/produtos/", {"categoria": "categoria-a"}).content.decode())

    ids = [a["id"] for _, a in tags if "id" in a]
    assert len(ids) == len(set(ids)), "id repetido na página"
    rotulados = {a.get("for") for t, a in tags if t == "label"}
    sem_rotulo = [
        a.get("id") for t, a in tags
        if t in ("input", "select") and a.get("type") not in ("hidden", "submit") and a.get("id") not in rotulados
    ]
    assert sem_rotulo == []


# --- Cartão ---------------------------------------------------------------------------------------

def test_cartao_selos_de_estoque_e_destaque(client, cat_a):
    _criar("Muito", cat_a, estoque=50, destaque=True)
    _criar("Poucos", cat_a, estoque=3)
    _criar("Ultimo", cat_a, estoque=1)
    _criar("Nenhum", cat_a, estoque=0)

    html = client.get("/produtos/", {"categoria": "categoria-a"}).content.decode()
    cartoes = {re.search(r"<h3[^>]*>\s*<a[^>]*>([^<]+)</a>", c).group(1).strip(): c for c in html.split("<article")[1:]}

    assert "Destaque" in cartoes["Muito"] and "ti-star-filled" in cartoes["Muito"] and "⭐" not in html
    assert "Últimas 3" in cartoes["Poucos"]
    assert "Última unidade" in cartoes["Ultimo"]
    assert "Sem estoque" in cartoes["Nenhum"] and "disabled" in cartoes["Nenhum"] and "hx-post" not in cartoes["Nenhum"]
    assert "hx-post" in cartoes["Muito"]
    assert "line-clamp-2" in cartoes["Muito"] and "whitespace-nowrap" in cartoes["Muito"]


def test_cartao_leva_para_a_pagina_do_produto_e_nao_mostra_descricao(client, cat_a):
    produto = _criar("Com Descricao", cat_a, descricao="Texto longo que nao entra no cartao")

    html = client.get("/produtos/", {"categoria": "categoria-a"}).content.decode()

    assert f'href="{produto.get_absolute_url()}"' in html
    assert "Texto longo" not in html


# --- Busca e sugestões -----------------------------------------------------------------------------

def test_sugestoes_com_menos_de_2_caracteres_devolvem_vazio(client, cat_a):
    _criar("Cloro", cat_a)

    for q in ("", "c", " c "):
        resposta = client.get("/produtos/sugestoes/", {"q": q})
        assert resposta.status_code == 200
        assert resposta.content.decode().strip() == ""


def test_sugestoes_no_maximo_5_so_ativos_e_link_ver_todos_com_a_contagem(client, cat_a):
    for i in range(8):
        _criar(f"Zeta {i}", cat_a)
    _criar("Zeta Inativo", cat_a, ativo=False)

    html = client.get("/produtos/sugestoes/", {"q": "zeta"}).content.decode()

    assert html.count('role="option"') == 6  # 5 produtos + "Ver todos"
    assert "Zeta Inativo" not in html
    assert "Ver todos os 8 resultados →" in html
    assert 'href="/produtos/?busca=zeta"' in html
    assert "<html" not in html


def test_sugestoes_sem_resultado_e_com_resultado_unico(client, cat_a):
    _criar("Zeta Unico", cat_a)

    vazio = client.get("/produtos/sugestoes/", {"q": "zzzz"}).content.decode()
    um = client.get("/produtos/sugestoes/", {"q": "zeta unico"}).content.decode()

    assert "Nenhum produto encontrado para “zzzz”" in vazio
    assert "Ver todos" not in vazio
    assert "Zeta Unico" in um and "Ver o resultado" in um


def test_busca_exige_todas_as_palavras_no_nome_sem_diferenciar_maiuscula(client, cat_a):
    _criar("Zeta Granulado 10 kg", cat_a)
    _criar("Zeta Tablete", cat_a)
    _criar("Granulado de Soda", cat_a)

    assert _nomes(client.get("/produtos/", {"busca": "GRANULADO zeta"})) == ["Zeta Granulado 10 kg"]
    html = client.get("/produtos/sugestoes/", {"q": "granulado ZETA"}).content.decode()
    assert "Zeta Granulado 10 kg" in html and "Zeta Tablete" not in html


def test_busca_so_com_numero_procura_tambem_o_codigo_exato(client, cat_a):
    _criar("Produto de codigo", cat_a, codigo=987654)
    _criar("Detergente 987654 ml", cat_a)
    _criar("Outro", cat_a, codigo=9876543)

    nomes = set(_nomes(client.get("/produtos/", {"busca": "987654"})))

    assert nomes == {"Produto de codigo", "Detergente 987654 ml"}  # o código 9876543 não é igual a 987654


def test_busca_com_numero_enorme_nao_estoura(client, cat_a):
    _criar("Produto", cat_a)

    assert client.get("/produtos/", {"busca": "9" * 40}).status_code == 200
    assert client.get("/produtos/sugestoes/", {"q": "9" * 40}).status_code == 200


def test_nome_com_script_sai_escapado_nas_sugestoes_e_na_lista(client, cat_a):
    _criar("<script>alert(1)</script> Zeta", cat_a)

    sugestoes = client.get("/produtos/sugestoes/", {"q": "zeta"}).content.decode()
    lista = client.get("/produtos/", {"busca": "zeta"}).content.decode()
    ecoado = client.get("/produtos/sugestoes/", {"q": "<script>x</script>"}).content.decode()

    for html in (sugestoes, lista, ecoado):
        assert "<script>alert" not in html and "<script>x" not in html
    assert "&lt;script&gt;" in sugestoes
    assert "&lt;script&gt;x" in ecoado


def test_so_um_campo_de_busca_por_pagina_com_ids_diferentes(client, cat_a):
    produto = _criar("Alfa", cat_a)

    for caminho in ["/", "/produtos/", produto.get_absolute_url(), "/carrinho/", "/login/"]:
        tags = _tags(client.get(caminho).content.decode())
        assert len([a for _, a in tags if a.get("role") == "combobox"]) == 1, caminho
        ids = [a["id"] for _, a in tags if "id" in a]
        assert len(ids) == len(set(ids)), caminho
    assert [a["id"] for _, a in _tags(client.get("/").content.decode()) if a.get("role") == "combobox"] == ["busca-home"]
    assert [a["id"] for _, a in _tags(client.get("/produtos/").content.decode()) if a.get("role") == "combobox"] == ["busca-topo"]


def test_campo_de_busca_usa_o_padrao_combobox_e_o_htmx_com_atraso(client):
    campo = next(a for _, a in _tags(client.get("/produtos/").content.decode()) if a.get("role") == "combobox")

    assert campo["aria-controls"] == "sugestoes-topo" and campo["aria-autocomplete"] == "list"
    assert campo["hx-get"] == "/produtos/sugestoes/"
    assert campo["hx-trigger"] == "input changed delay:250ms"
    assert campo["hx-target"] == "#sugestoes-topo"


# --- Página do produto -----------------------------------------------------------------------------

def test_pagina_do_produto_200_e_um_so_h1(client, cat_a):
    produto = _criar("Detergente Teste", cat_a, preco="13.98", codigo=77)

    resposta = client.get(produto.get_absolute_url())
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert produto.get_absolute_url() == "/produtos/detergente-teste/"
    assert sum(1 for t, _ in _tags(html) if t == "h1") == 1
    assert "<title>Detergente Teste — Aquawoman</title>" in html
    assert "R$ 13,98" in html and "Código 77" in html
    assert "Entrega grátis em Parauapebas" in html and "Retirada na loja" in html


def test_produto_inativo_ou_inexistente_da_404(client, cat_a):
    _criar("Escondido", cat_a, ativo=False)

    assert client.get("/produtos/escondido/").status_code == 404
    assert client.get("/produtos/nao-existe/").status_code == 404


def test_rota_de_sugestoes_nao_e_engolida_pelo_slug(client):
    assert client.get("/produtos/sugestoes/", {"q": "ab"}).status_code == 200


@pytest.mark.parametrize("estoque,texto,nao_deve", [
    (0, "Sem estoque", "Em estoque"),
    (3, "Últimas 3 unidades", "Em estoque"),
    (6, "Em estoque", "Últimas"),
    (500, "Em estoque", "500 unidades"),
])
def test_selo_de_estoque_da_pagina_do_produto(client, cat_a, estoque, texto, nao_deve):
    produto = _criar("Produto Selo", cat_a, estoque=estoque)

    html = client.get(produto.get_absolute_url()).content.decode()
    area = html[html.index("<h1"):html.index("Perguntar sobre")]

    assert texto in area
    assert nao_deve not in area


def test_seletor_de_quantidade_vai_de_1_ao_estoque_e_sem_estoque_nao_tem_botao_de_adicionar(client, cat_a):
    com = _criar("Com Estoque", cat_a, estoque=4)
    sem = _criar("Sem Estoque", cat_a, estoque=0)

    tags = _tags(client.get(com.get_absolute_url()).content.decode())
    campo = next(a for _, a in tags if a.get("id") == "produto-quantidade")
    html_sem = client.get(sem.get_absolute_url()).content.decode()
    html_sem = html_sem[:html_sem.index("Produtos parecidos")]  # os "parecidos" têm os botões deles

    assert campo["min"] == "1" and campo["max"] == "4" and campo["name"] == "quantidade"
    assert "produto-quantidade" not in html_sem and "hx-post" not in html_sem
    assert "Sem estoque" in html_sem


def test_quantidade_maxima_do_seletor_para_no_99(client, cat_a):
    produto = _criar("Muito Estoque", cat_a, estoque=500)

    tags = _tags(client.get(produto.get_absolute_url()).content.decode())

    assert next(a for _, a in tags if a.get("id") == "produto-quantidade")["max"] == "99"


def test_botao_adicionar_envia_a_quantidade_do_campo(client, cat_a):
    produto = _criar("Produto Add", cat_a)

    botao = next(a for _, a in _tags(client.get(produto.get_absolute_url()).content.decode()) if "hx-post" in a)

    assert botao["hx-post"] == f"/carrinho/adicionar/{produto.id}/"
    assert botao["hx-include"] == "#produto-quantidade"


def test_link_do_whatsapp_leva_o_texto_codificado(client, cat_a):
    produto = _criar("Cloro & Soda 5 L", cat_a, codigo=123)

    html = client.get(produto.get_absolute_url()).content.decode()

    esperado = (
        f"{WHATSAPP}?text=Ol%C3%A1%21%20Tenho%20uma%20d%C3%BAvida%20sobre%3A%20"
        "Cloro%20%26%20Soda%205%20L%20%28c%C3%B3d.%20123%29"
    )
    assert esperado in html


def test_whatsapp_sem_codigo_nao_escreve_cod_vazio(client, cat_a):
    produto = _criar("Sem Codigo", cat_a)

    html = client.get(produto.get_absolute_url()).content.decode()

    assert "Sem%20Codigo" in html and "%28c%C3%B3d" not in html


def test_meta_tags_com_descricao_e_sem_descricao(client, cat_a):
    com = _criar("Com Descricao", cat_a, descricao="D" * 300)
    sem = _criar("Sem Descricao", cat_a, preco="13.98")

    html_com = client.get(com.get_absolute_url()).content.decode()
    html_sem = client.get(sem.get_absolute_url()).content.decode()

    descricao = re.search(r'<meta name="description" content="([^"]*)"', html_com).group(1)
    assert descricao.startswith("D" * 150) and len(descricao) <= 160
    assert 'content="Sem Descricao por R$ 13,98 na Aquawoman. Entrega grátis em Parauapebas."' in html_sem
    assert '<meta property="og:title" content="Sem Descricao — Aquawoman">' in html_sem
    assert 'og:image" content="https://i.imgur.com/zcuKAhS.png"' in html_sem  # sem foto: a imagem padrão


def test_og_image_usa_a_foto_do_produto_quando_existe(client, cat_a, settings):
    # Armazenamento simples: a imagem não é lida, só a URL dela.
    settings.STORAGES = {**settings.STORAGES, "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}}
    settings.MEDIA_URL = "/media/"
    produto = _criar("Com Foto", cat_a)
    Produto.objects.filter(pk=produto.pk).update(foto="produtos/foto-falsa.jpg")

    html = client.get(produto.get_absolute_url()).content.decode()

    assert 'og:image" content="http://testserver/media/produtos/foto-falsa.jpg"' in html
    assert 'alt="Com Foto"' in html


def test_produto_sem_foto_e_sem_descricao_nao_quebra(client, cat_a):
    produto = _criar("Pelado", cat_a)

    resposta = client.get(produto.get_absolute_url())
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert "Descrição" not in html  # a seção some
    assert 'role="img"' in html and "bg-agua" in html  # ícone da categoria no quadro azul-claro


def test_descricao_aparece_quando_existe(client, cat_a):
    produto = _criar("Falante", cat_a, descricao="Frasco de 500 ml")

    assert "Frasco de 500 ml" in client.get(produto.get_absolute_url()).content.decode()


def test_parecidos_excluem_o_proprio_e_inativos_e_esgotados_vao_depois(client, cat_a, cat_b):
    atual = _criar("Atual", cat_a)
    _criar("Parecido B", cat_a)
    _criar("Parecido A Esgotado", cat_a, estoque=0)
    _criar("Parecido Destaque", cat_a, destaque=True)
    _criar("Parecido Inativo", cat_a, ativo=False)
    _criar("Outra Categoria", cat_b)

    resposta = client.get(atual.get_absolute_url())
    html = resposta.content.decode()
    nomes = [p.nome for p in resposta.context["parecidos"]]

    assert nomes == ["Parecido Destaque", "Parecido B", "Parecido A Esgotado"]
    assert "Produtos parecidos" in html
    assert "Parecido Inativo" not in html and "Outra Categoria" not in html


def test_parecidos_no_maximo_4_e_secao_some_quando_vazio(client, cat_a):
    for i in range(7):
        _criar(f"Irmao {i}", cat_a)
    sozinho = Produto.objects.get(slug="irmao-0")
    Produto.objects.exclude(pk=sozinho.pk).filter(categoria=cat_a).update(ativo=False)

    vazio = client.get(sozinho.get_absolute_url()).content.decode()
    Produto.objects.filter(categoria=cat_a).update(ativo=True)
    cheio = client.get(sozinho.get_absolute_url())

    assert "Produtos parecidos" not in vazio
    assert len(cheio.context["parecidos"]) == 4


def test_sitemap_usa_a_url_de_cada_produto_e_inclui_categorias(client, cat_a):
    produto = _criar("No Sitemap", cat_a)

    xml = client.get("/sitemap.xml").content.decode()

    assert f"http://testserver{produto.get_absolute_url()}" in xml
    assert "http://testserver/produtos/?categoria=categoria-a" in xml
    assert "<loc>http://testserver/</loc>" not in xml


# --- Home -----------------------------------------------------------------------------------------

def test_home_destaques_primeiro_os_marcados_e_completa_com_os_em_estoque(client, cat_a):
    Produto.objects.all().delete()
    _criar("Marcado 1", cat_a, destaque=True)
    _criar("Marcado Esgotado", cat_a, destaque=True, estoque=0)
    _criar("Comum A", cat_a)
    _criar("Comum B", cat_a)
    _criar("Comum C", cat_a)
    _criar("Comum Esgotado", cat_a, estoque=0)

    nomes = [p.nome for p in client.get("/").context["destaques"]]

    assert nomes == ["Marcado 1", "Comum A", "Comum B", "Comum C"]


def test_home_com_5_marcados_mostra_so_4(client, cat_a):
    Produto.objects.all().delete()
    for i in range(5):
        _criar(f"Marcado {i}", cat_a, destaque=True)
    _criar("Aaa Comum", cat_a)

    nomes = [p.nome for p in client.get("/").context["destaques"]]

    assert nomes == [f"Marcado {i}" for i in range(4)]


def test_home_com_foto_vem_primeiro_na_complementacao(client, cat_a):
    Produto.objects.all().delete()
    _criar("Aaa Sem Foto", cat_a)
    _criar("Zzz Com Foto", cat_a, foto="produtos/x.jpg")

    nomes = [p.nome for p in client.get("/").context["destaques"]]

    assert nomes == ["Zzz Com Foto", "Aaa Sem Foto"]


def test_home_sem_produtos_esconde_destaques_e_categorias(client):
    Produto.objects.all().delete()

    resposta = client.get("/")
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert "Destaques" not in html and "Compre por categoria" not in html


def test_home_tem_o_conteudo_novo_e_nenhum_bloco_antigo(client, cat_a):
    _criar("Alfa", cat_a)

    html = client.get("/").content.decode()

    assert "O segredo está na limpeza!" in html
    assert "Tudo para sua casa e sua empresa. Entrega grátis em Parauapebas." in html
    assert "Compre por categoria" in html and "Destaques" in html
    assert "Falar no WhatsApp" in html
    for antigo in ("Qualidade garantida", "Pix e cartão", "Entregas rápidas", "Fale conosco pelo WhatsApp", "Fazemos entregas"):
        assert antigo not in html, antigo
    # Faixa única de 3 avisos.
    assert html.count("Pix ou pague na entrega") == 1
    assert html.count("Retirada na loja") == 1
    assert sum(1 for t, _ in _tags(html) if t == "h1") == 1


def test_pilulas_de_categoria_da_home_so_com_produto(client, cat_a):
    Categoria.objects.create(nome="Categoria Vazia", slug="categoria-vazia")
    _criar("Alfa", cat_a)

    html = client.get("/").content.decode()

    assert "?categoria=categoria-a" in html
    assert "categoria-vazia" not in html


# --- Dados da loja, base e menu ---------------------------------------------------------------------

def test_nenhum_template_escreve_telefone_ou_whatsapp_a_mao():
    for arquivo in (RAIZ / "templates").rglob("*.html"):
        texto = arquivo.read_text(encoding="utf-8")
        assert "984000463" not in texto and "98400-0463" not in texto, arquivo.name
        assert "wa.me/55" not in texto, arquivo.name


def test_nenhum_python_nem_js_escreve_o_telefone_fora_do_settings():
    fontes = list((RAIZ / "apps").rglob("*.py")) + list((RAIZ / "static" / "js").glob("*.js"))
    for arquivo in fontes:
        if "migrations" not in arquivo.parts:
            assert "984000463" not in arquivo.read_text(encoding="utf-8"), arquivo.name


def test_rodape_com_entrega_gratis_e_whatsapp_como_link(client):
    html = client.get("/").content.decode()
    rodape = html[html.index("<footer"):html.index("</footer>")]

    assert "Entrega grátis em Parauapebas" in rodape
    assert "© 2026 Aquawoman · Limpeza e Descartáveis" in rodape
    assert f'href="{WHATSAPP}"' in rodape
    assert "(94) 98400-0463" in rodape
    assert "Fazemos entregas" not in html


def test_meta_tags_do_site_dizem_entrega_gratis(client):
    html = client.get("/login/").content.decode()
    metas = re.findall(r'<meta (?:name|property)="(?:description|og:description|twitter:description)" content="([^"]*)"', html)

    assert len(metas) == 3
    assert all("Entrega grátis em Parauapebas" in m for m in metas)


def test_botao_flutuante_do_whatsapp_na_loja(client, cat_a):
    produto = _criar("Alfa", cat_a)

    for caminho in ("/", "/produtos/", produto.get_absolute_url(), "/login/"):
        tags = _tags(client.get(caminho).content.decode())
        botao = next(a for t, a in tags if t == "a" and a.get("aria-label") == "Falar no WhatsApp")
        assert botao["href"] == f"{WHATSAPP}?text=Ol%C3%A1%21%20Vim%20pelo%20site%20da%20Aquawoman."
        assert {"h-14", "w-14", "bg-whatsapp"} <= set(botao["class"].split())


def test_botao_flutuante_nao_aparece_no_carrinho_checkout_e_painel(client, admin_user, cat_a):
    produto = _criar("Alfa", cat_a)
    cliente = Cliente.objects.create(nome="Pessoa 1", email="pessoa1@exemplo.test", senha_hash="x")
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao["carrinho"] = {str(produto.id): {"quantidade": 1}}
    sessao.save()
    client.force_login(admin_user)

    for caminho in ("/carrinho/", "/checkout/", "/painel/"):
        resposta = client.get(caminho)
        assert resposta.status_code == 200, caminho
        assert 'aria-label="Falar no WhatsApp"' not in resposta.content.decode(), caminho


def test_barra_de_categorias_na_loja_e_nao_no_painel(client, admin_user, cat_a):
    _criar("Alfa", cat_a)

    loja = client.get("/produtos/").content.decode()
    assert 'aria-label="Categorias"' in loja
    assert "?categoria=categoria-a" in loja

    client.force_login(admin_user)
    painel = client.get("/painel/").content.decode()
    assert 'aria-label="Categorias"' not in painel
    assert 'role="combobox"' not in painel and "data-busca" not in painel
    assert "busca.js" not in painel and "?categoria=" not in painel


def test_barra_royal_tem_todas_sete_categorias_e_mais(client):
    # O banco de teste já traz as 11 categorias do catálogo novo.
    html = client.get("/produtos/").content.decode()
    barra = html[html.index('aria-label="Categorias"'):]
    barra = barra[:barra.index("</nav>")]

    assert ">Todas</a>" in barra
    # 7 links na barra + as 8 restantes no "Mais" (as de índice 4 a 7 repetem, para os telas estreitas).
    assert barra.count("?categoria=") == 7 + 8
    assert "<details" in barra and "Mais" in barra
    assert "bg-primary" in barra
    assert "border-ciano" not in barra  # sem filete entre as faixas


def test_menu_mobile_nao_leva_mais_as_categorias(client, cat_a):
    # R2b: as categorias saíram do hambúrguer (ficam na faixa de pílulas); o menu ganhou o WhatsApp.
    _criar("Alfa", cat_a)

    html = client.get("/produtos/").content.decode()
    inicio = html.index('id="mobile-menu"')
    menu = html[inicio:html.index("</nav>", inicio)]

    assert "?categoria=" not in menu and "Categorias" not in menu


def test_item_da_categoria_atual_fica_sublinhado(client):
    # "limpeza-geral" já existe no catálogo do banco de teste e está entre as 7 da barra.
    tags = _tags(client.get("/produtos/", {"categoria": "limpeza-geral"}).content.decode())
    atuais = [
        a for t, a in tags
        if t == "a" and a.get("href") == "/produtos/?categoria=limpeza-geral" and a.get("aria-current") == "page"
    ]

    outras = [
        a for t, a in tags
        if t == "a" and "?categoria=" in a.get("href", "") and a["href"] != "/produtos/?categoria=limpeza-geral"
        and a.get("aria-current") == "page"
    ]

    assert atuais  # a da barra (e a cópia dela no "Mais", usada nas telas estreitas)
    assert outras == []


def test_categorias_do_menu_ordenadas_por_quantidade_com_uma_consulta(cat_a, cat_b):
    from apps.produtos.context_processors import categorias_com_produtos

    for i in range(3):
        _criar(f"B {i}", cat_b)
    _criar("A 0", cat_a)
    Categoria.objects.create(nome="Vazia", slug="vazia")

    with CaptureQueriesContext(connection) as consultas:
        itens = categorias_com_produtos()
    por_nome = [(c.nome, c.total) for c in itens]

    assert len(consultas) == 1
    assert por_nome.index(("Categoria B", 3)) < por_nome.index(("Categoria A", 1))
    assert all(nome != "Vazia" for nome, _ in por_nome)
    totais = [t for _, t in por_nome]
    assert totais == sorted(totais, reverse=True)


def test_painel_nao_gasta_consulta_com_o_menu_de_categorias(client, admin_user):
    client.force_login(admin_user)

    with CaptureQueriesContext(connection) as consultas:
        client.get("/painel/")

    assert not any("COUNT" in q["sql"].upper() and "produtos_categoria" in q["sql"] for q in consultas)


def test_aviso_no_lugar_do_toast_com_emoji(client):
    html = client.get("/produtos/").content.decode()
    aviso = next(a for _, a in _tags(html) if a.get("id") == "aviso")

    assert aviso["role"] == "status" and aviso["aria-live"] == "polite"
    assert 'id="toast"' not in html and "🛒" not in html


def test_logo_do_topo_ficou_maior_e_sem_deformar(client):
    logo = next(a for t, a in _tags(client.get("/produtos/").content.decode()) if t == "img" and "img/logo.png" in a.get("src", ""))

    assert "h-14" in logo["class"] and "md:h-[72px]" in logo["class"]
    assert logo["width"] == "500" and logo["height"] == "500"
    assert "object-contain" in logo["class"]


def test_aviso_do_carrinho_vai_em_json_ascii_no_cabecalho(client, cat_a):
    produto = _criar("Alfa", cat_a, estoque=2)

    resposta = client.post(f"/carrinho/adicionar/{produto.id}/", {"quantidade": "5"})

    cabecalho = resposta["HX-Trigger"]
    assert cabecalho.isascii()
    assert json.loads(cabecalho)["avisoCarrinho"] == "Só há 2 unidades em estoque; o carrinho ficou com o máximo."
