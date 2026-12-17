import importlib
from decimal import Decimal
from pathlib import Path

import pytest
from django.apps import apps as apps_django
from django.contrib import admin
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.produtos import catalogo
from apps.produtos.catalogo import (
    CATEGORIAS,
    COLUNAS,
    ErroCatalogo,
    carregar_catalogo,
    desfazer_catalogo,
    ler_catalogo,
    slug_do_produto,
)
from apps.produtos.models import Categoria, Produto

CSV_REAL = Path(catalogo.__file__).parent / "dados" / "catalogo_2026_12.csv"


def linha(codigo, nome="Produto novo", categoria="Limpeza Geral", preco="10.00", estoque="5", ativo="1"):
    return dict(zip(COLUNAS, [str(codigo), nome, categoria, preco, estoque, ativo]))


LINHAS = [
    linha(1, "Luva Teste", "Luvas, Toucas e Proteção"),
    linha(2, "Luva Teste", "Luvas, Toucas e Proteção"),
    linha(3, "Bala Teste", "Doces e Variedades", ativo="0"),
]


@pytest.fixture
def banco_antigo(db):
    """Banco como era antes da carga: só um produto e uma categoria antigos."""
    # A migração 0003 já pôs o catálogo real no banco de teste; aqui ele sai de cena.
    Produto.objects.all().delete()
    Categoria.objects.all().delete()
    categoria = Categoria.objects.create(nome="Categoria antiga", slug="categoria-antiga")
    return Produto.objects.create(
        nome="Produto antigo", slug="produto-antigo", preco=Decimal("1.00"), estoque=9, categoria=categoria
    )


def retrato():
    return (
        list(Produto.objects.order_by("slug").values_list("codigo", "slug", "preco", "estoque", "ativo")),
        list(Categoria.objects.order_by("slug").values_list("slug", "ativo")),
    )


# --- arquivo real ---

def test_csv_real_confere_com_os_numeros_da_loja():
    linhas = ler_catalogo(CSV_REAL)
    assert len(linhas) == 143
    assert sum(int(item["estoque"]) for item in linhas) == 4746
    assert {item["categoria"] for item in linhas} == set(CATEGORIAS)
    assert len(CATEGORIAS) == 12
    assert len({item["codigo"] for item in linhas}) == 143
    assert all(Decimal(item["preco"]) > 0 for item in linhas)
    # Nenhuma coluna além das 6 (nada de custo ou margem).
    assert all(list(item) == ["codigo", "nome", "categoria", "preco", "estoque", "ativo"] for item in linhas)


def test_slugs_do_csv_real_cabem_no_campo_e_nao_se_repetem():
    # O PostgreSQL recusa slug acima de 50 caracteres (o SQLite não avisa).
    slugs = {slug_do_produto(item["nome"], item["codigo"]) for item in ler_catalogo(CSV_REAL)}
    assert len(slugs) == 143
    assert max(len(slug) for slug in slugs) <= Produto._meta.get_field("slug").max_length


def test_migracao_carrega_e_volta(banco_antigo):
    migracao = importlib.import_module("apps.produtos.migrations.0003_carga_catalogo_2026_12")

    migracao.carregar(apps_django, None)
    assert Produto.objects.filter(codigo__isnull=False).count() == 143
    assert Produto.objects.filter(ativo=True).count() == 139
    assert Categoria.objects.filter(ativo=True).count() == 11

    migracao.desfazer(apps_django, None)
    assert list(Produto.objects.filter(ativo=True)) == [banco_antigo]
    assert list(Categoria.objects.filter(ativo=True)) == [banco_antigo.categoria]


# --- regras da carga ---

def test_carga_cria_os_novos_e_desativa_os_antigos(banco_antigo):
    resumo = carregar_catalogo(Categoria, Produto, LINHAS, aplicar=True)

    assert resumo == {
        "categorias_criadas": 12,
        "categorias_reaproveitadas": 0,
        "categorias_desativadas": 1,
        "produtos_criados": 3,
        "produtos_atualizados": 0,
        "produtos_desativados": 1,
    }
    banco_antigo.refresh_from_db()
    assert banco_antigo.ativo is False
    assert banco_antigo.categoria.ativo is False
    assert not Produto.objects.get(codigo=3).ativo
    assert not Categoria.objects.get(nome="Doces e Variedades").ativo
    assert Categoria.objects.filter(ativo=True).count() == 11
    assert Produto.objects.get(codigo=1).slug == "luva-teste-1"
    assert Produto.objects.get(codigo=2).slug == "luva-teste-2"


def test_carga_duas_vezes_da_o_mesmo_resultado(banco_antigo):
    carregar_catalogo(Categoria, Produto, LINHAS, aplicar=True)
    antes = retrato()
    resumo = carregar_catalogo(Categoria, Produto, LINHAS, aplicar=True)

    assert retrato() == antes
    assert resumo["produtos_criados"] == 0
    assert resumo["produtos_atualizados"] == 3
    assert resumo["categorias_reaproveitadas"] == 12


def test_recarga_atualiza_preco_e_estoque_e_preserva_a_descricao(banco_antigo):
    carregar_catalogo(Categoria, Produto, LINHAS, aplicar=True)
    Produto.objects.filter(codigo=1).update(descricao="Texto da loja")
    carregar_catalogo(Categoria, Produto, [linha(1, preco="12.34", estoque="7")], aplicar=True)

    produto = Produto.objects.get(codigo=1)
    assert (produto.preco, produto.estoque, produto.descricao) == (Decimal("12.34"), 7, "Texto da loja")


@pytest.mark.parametrize("ruim, mensagem", [
    (linha(9, preco="abc"), "preço"),
    (linha(9, preco="0.00"), "preço"),
    (linha(9, preco="-5.00"), "preço"),
    (linha(9, preco="10.5"), "preço"),
    (linha(9, estoque="-1"), "estoque"),
    (linha(9, categoria="Categoria inventada"), "categoria"),
    (linha(9, nome="  "), "nome"),
    (linha(9, ativo="sim"), "ativo"),
    (linha("x"), "código"),
    (linha(0), "código"),
    (linha(1), "repetido"),
    ({**linha(9), "custo": "1.00"}, "colunas"),
])
def test_linha_invalida_nao_grava_nada(banco_antigo, ruim, mensagem):
    antes = retrato()
    with pytest.raises(ErroCatalogo, match=f"Linha 3: .*{mensagem}"):
        carregar_catalogo(Categoria, Produto, [linha(1), ruim], aplicar=True)
    assert retrato() == antes


def test_arquivo_sem_produtos_nao_desativa_o_catalogo(banco_antigo):
    with pytest.raises(ErroCatalogo):
        carregar_catalogo(Categoria, Produto, [], aplicar=True)
    banco_antigo.refresh_from_db()
    assert banco_antigo.ativo


def test_desfazer_reativa_os_antigos_e_desativa_os_novos(banco_antigo):
    carregar_catalogo(Categoria, Produto, LINHAS, aplicar=True)
    desfazer_catalogo(Categoria, Produto, [1, 2, 3])

    assert list(Produto.objects.filter(ativo=True)) == [banco_antigo]
    assert list(Categoria.objects.filter(ativo=True)) == [banco_antigo.categoria]
    assert Produto.objects.count() == 4  # nada foi apagado


def test_categoria_antiga_com_o_mesmo_slug_e_reaproveitada_e_volta(banco_antigo):
    Categoria.objects.filter(pk=banco_antigo.categoria_id).update(slug="limpeza-geral", ativo=False)
    resumo = carregar_catalogo(Categoria, Produto, [linha(1)], aplicar=True)

    assert resumo["categorias_reaproveitadas"] == 1
    assert Produto.objects.get(codigo=1).categoria_id == banco_antigo.categoria_id
    assert Categoria.objects.get(slug="limpeza-geral").ativo

    desfazer_catalogo(Categoria, Produto, [1])
    assert Categoria.objects.get(slug="limpeza-geral").ativo  # guarda produto antigo


# --- comando ---

@pytest.fixture
def arquivo(tmp_path):
    caminho = tmp_path / "catalogo.csv"
    caminho.write_text("codigo,nome,categoria,preco,estoque,ativo\n1,Produto novo,Limpeza Geral,10.00,5,1\n", "utf-8")
    return caminho


def test_comando_sem_aplicar_so_simula(banco_antigo, arquivo, capsys):
    antes = retrato()
    call_command("importar_catalogo", str(arquivo))
    assert retrato() == antes
    saida = capsys.readouterr().out
    assert "SIMULAÇÃO" in saida
    assert "produtos criados: 1" in saida


def test_comando_com_aplicar_grava(banco_antigo, arquivo):
    call_command("importar_catalogo", str(arquivo), "--aplicar")
    assert list(Produto.objects.filter(ativo=True).values_list("codigo", flat=True)) == [1]


def test_comando_recusa_coluna_a_mais(banco_antigo, arquivo):
    arquivo.write_text("codigo,nome,categoria,preco,estoque,ativo,custo\n", "utf-8")
    with pytest.raises(CommandError, match="Nada foi gravado"):
        call_command("importar_catalogo", str(arquivo), "--aplicar")


# --- admin ---

@pytest.fixture
def tela(banco_antigo, admin_client, estaticos_simples):
    """Abre a tela do produto no admin e devolve (endereço, dados do formulário)."""
    url = reverse("admin:produtos_produto_change", args=[banco_antigo.pk])
    form = admin_client.get(url).context["adminform"].form
    dados = {campo: form[campo].value() for campo in form.fields}
    return url, {campo: valor for campo, valor in dados.items() if valor not in (None, False, "")}


def test_admin_recusa_estoque_desatualizado(banco_antigo, admin_client, tela):
    url, dados = tela
    Produto.objects.filter(pk=banco_antigo.pk).update(estoque=4)  # um pedido baixou o estoque

    resposta = admin_client.post(url, {**dados, "preco": "2.00"})

    assert resposta.status_code == 200
    assert (
        "O estoque deste produto mudou desde que você abriu a página (agora: 4). Recarregue e salve de novo."
        in resposta.content.decode()
    )
    banco_antigo.refresh_from_db()
    assert (banco_antigo.estoque, banco_antigo.preco) == (4, Decimal("1.00"))


def test_admin_recusa_sem_o_estoque_de_abertura(banco_antigo, admin_client, tela):
    url, dados = tela
    del dados["estoque_ao_abrir"]
    assert admin_client.post(url, {**dados, "estoque": "50"}).status_code == 200
    banco_antigo.refresh_from_db()
    assert banco_antigo.estoque == 9


def test_admin_salva_com_o_estoque_atual(banco_antigo, admin_client, tela):
    url, dados = tela
    assert admin_client.post(url, {**dados, "estoque": "20"}).status_code == 302
    banco_antigo.refresh_from_db()
    assert banco_antigo.estoque == 20


def test_admin_cria_produto_novo(banco_antigo, admin_client):
    resposta = admin_client.post(reverse("admin:produtos_produto_add"), {
        "nome": "Produto 3", "slug": "produto-3", "preco": "3.00", "estoque": "2",
        "categoria": banco_antigo.categoria_id, "ativo": "on",
    })
    assert resposta.status_code == 302
    assert Produto.objects.get(slug="produto-3").estoque == 2


def test_admin_estoque_fora_da_lista_editavel_e_codigo_so_leitura():
    tela_admin = admin.site._registry[Produto]
    assert "estoque" not in tela_admin.list_editable
    assert "codigo" in tela_admin.list_display
    assert "codigo" in tela_admin.search_fields
    assert "codigo" in tela_admin.readonly_fields
