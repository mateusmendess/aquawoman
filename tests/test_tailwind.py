"""CSS compilado e arquivos de fora com versão fixa (pedido 15b)."""
import re
from pathlib import Path

import pytest
from django.urls import reverse

RAIZ = Path(__file__).resolve().parent.parent
CSS = RAIZ / "static" / "css" / "tailwind.css"
TEMPLATES = sorted((RAIZ / "templates").rglob("*.html"))


def _externos():
    """Todos os <script src> e <link href> dos templates que apontam para fora do site."""
    achados = []
    for arquivo in TEMPLATES:
        for tag in re.findall(r"<(?:script|link)\b[^>]*>", arquivo.read_text(encoding="utf-8")):
            url = re.search(r"""\b(?:src|href)\s*=\s*["']((?:https?:)?//[^"']+)""", tag)
            if url:
                achados.append((arquivo.name, url.group(1), tag))
    return achados


@pytest.mark.django_db
@pytest.mark.usefixtures("estaticos_simples")
def test_home_usa_o_css_compilado_e_nao_o_cdn(client):
    html = client.get(reverse("produtos:home")).content.decode()
    assert "cdn.tailwindcss.com" not in html
    assert "@latest" not in html
    assert "css/tailwind.css" in html


@pytest.mark.parametrize(
    "seletor",
    [
        ".bg-primary{",
        ".bg-marinho{",
        ".text-marinho{",  # títulos e preços (era .ring-ciano, que saiu do cartão de pedido no R4)
        ".opcao:has(input:checked)",  # CSS próprio do checkout
        r".text-\[\#1A3FAA\]{",  # classe do contador do carrinho, montada em Python
    ],
)
def test_css_compilado_tem_as_classes_do_site(seletor):
    assert CSS.is_file(), "gere o static/css/tailwind.css (README, 'Mudar o visual')"
    assert seletor in CSS.read_text(encoding="utf-8")


def test_arquivos_de_fora_tem_versao_fixa_e_sri():
    externos = _externos()
    assert externos, "a busca não achou nenhum arquivo externo: confira o teste"
    for arquivo, url, tag in externos:
        assert re.search(r"@\d+\.\d+\.\d+/", url), f"sem versão fixa em {arquivo}: {url}"
        assert 'integrity="sha384-' in tag, f"sem SRI em {arquivo}: {url}"
        assert 'crossorigin="anonymous"' in tag, f"sem crossorigin em {arquivo}: {url}"


def test_nenhum_template_depende_do_tailwind_no_navegador():
    # Sem o CDN, um bloco text/tailwindcss seria ignorado em silêncio pelo navegador.
    for arquivo in TEMPLATES:
        assert "text/tailwindcss" not in arquivo.read_text(encoding="utf-8"), arquivo.name
