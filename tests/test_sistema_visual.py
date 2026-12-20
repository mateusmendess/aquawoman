"""Sistema visual da direção B (pedido R1a): fonte própria, componentes e mensagens."""
from pathlib import Path

import pytest
from django.contrib.auth.hashers import make_password

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.produtos.models import Categoria, Produto
from apps.produtos.templatetags.visual import ICONE_PADRAO, ICONES_POR_SLUG, icone_categoria

RAIZ = Path(__file__).resolve().parent.parent
CSS = RAIZ / "static" / "css" / "tailwind.css"
FONTES = RAIZ / "static" / "fonts"
PESOS = ("400", "700", "800")



@pytest.mark.parametrize("peso", PESOS)
def test_arquivos_da_fonte_nunito_existem(peso):
    arquivo = FONTES / f"nunito-latin-{peso}-normal.woff2"

    assert arquivo.is_file()
    assert arquivo.read_bytes()[:4] == b"wOF2"  # assinatura de um woff2 de verdade


def test_licenca_da_fonte_acompanha_os_arquivos():
    texto = (FONTES / "LICENSE-Nunito.txt").read_text(encoding="utf-8")

    assert "SIL Open Font License" in texto


@pytest.mark.parametrize("peso", PESOS)
def test_css_compilado_declara_a_nunito_com_o_arquivo_do_site(peso):
    css = CSS.read_text(encoding="utf-8")

    assert f"nunito-latin-{peso}-normal.woff2" in css
    assert "font-family:Nunito" in css
    assert "font-display:swap" in css


@pytest.mark.parametrize(
    "seletor",
    [".btn-primario", ".btn-secundario", ".btn-claro", ".btn-zap", ".campo", ".campo-erro",
     ".texto-erro", ".rotulo", ".cartao", ".cartao-produto", ".alerta-ok", ".alerta-erro", ".alerta-info"],
)
def test_css_compilado_tem_os_componentes(seletor):
    assert seletor in CSS.read_text(encoding="utf-8")


@pytest.fixture
def produto():
    # A migração do catálogo novo já cria esta categoria.
    categoria, _ = Categoria.objects.get_or_create(slug="limpeza-geral", defaults={"nome": "Limpeza Geral"})
    return Produto.objects.create(
        nome="Detergente Teste", slug="detergente-teste", preco="2.99", estoque=5, categoria=categoria,
    )


@pytest.mark.parametrize("caminho", ["/", "/produtos/", "/carrinho/", "/login/", "/cadastro/"])
@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_paginas_respondem_e_nao_usam_fonte_externa(client, produto, caminho):
    resposta = client.get(caminho)
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert "fonts.googleapis.com" not in html
    assert "fonts.gstatic.com" not in html


@pytest.mark.parametrize("arquivo", sorted((RAIZ / "templates").rglob("*.html")), ids=lambda a: a.name)
def test_nenhum_template_nem_o_css_pede_fonte_externa(arquivo):
    assert "fonts.googleapis.com" not in arquivo.read_text(encoding="utf-8")
    assert "fonts.gstatic.com" not in CSS.read_text(encoding="utf-8")


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_erro_no_cadastro_aparece_uma_vez_so(client):
    Cliente.objects.create(nome="Pessoa Um", email="pessoa1@example.com", senha_hash=make_password("x"))

    resposta = client.post(
        "/cadastro/",
        {"nome": "Pessoa Dois", "email": "pessoa1@example.com", "telefone": "", "senha": "senha-de-teste"},
    )
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert html.count("Este email já está cadastrado.") == 1
    assert 'role="alert"' in html


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_erro_em_editar_conta_aparece_uma_vez_so(client):
    cliente = Cliente.objects.create(nome="Pessoa Um", email="pessoa1@example.com", senha_hash=make_password("x"))
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao.save()

    resposta = client.post("/editar-conta/", {"nome": "Pessoa Um", "senha_atual": "errada", "senha_nova": "nova-senha-1"})
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert html.count("Senha atual incorreta.") == 1


def test_categoria_desconhecida_usa_o_icone_padrao():
    assert icone_categoria(Categoria(nome="Nova", slug="categoria-que-nao-existe")) == ICONE_PADRAO
    assert icone_categoria("outro-slug") == ICONE_PADRAO
    assert icone_categoria(None) == ICONE_PADRAO


def test_categorias_do_catalogo_novo_tem_icone_proprio():
    assert icone_categoria(Categoria(nome="Piscina", slug="piscina-e-tratamento-de-agua")) == "ti-pool"
    assert all(icone.startswith("ti-") for icone in ICONES_POR_SLUG.values())


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_produto_sem_foto_mostra_o_icone_da_categoria_e_nao_quebra_o_preco(client, produto):
    html = client.get("/produtos/?busca=Detergente Teste").content.decode()

    assert "ti ti-spray" in html
    assert "whitespace-nowrap" in html
    assert "Adicionar" in html


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_produto_sem_estoque_continua_indisponivel_e_desativado(client, produto):
    Produto.objects.filter(pk=produto.pk).update(estoque=0)

    # O banco de teste já traz o catálogo novo: a busca isola o produto desta prova.
    html = client.get("/produtos/?busca=Detergente Teste").content.decode()

    assert "Detergente Teste" in html
    assert "hx-post" not in html
    assert '<button type="button" disabled' in html
    assert "Sem estoque" in html


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_contador_do_carrinho_volta_com_as_classes_do_novo_topo(client, produto):
    resposta = client.post(f"/carrinho/adicionar/{produto.id}/")
    html = resposta.content.decode()

    assert 'id="carrinho-contador"' in html
    assert "bg-marinho" in html and "text-white" in html
    assert "bg-white" not in html
