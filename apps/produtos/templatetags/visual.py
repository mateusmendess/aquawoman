"""Ícone provisório das categorias (pedido R1a). Será trocado pelas fotos dos produtos."""
from django import template

register = template.Library()

ICONE_PADRAO = 'ti-package'

# Slug da categoria -> ícone do Tabler. Categoria que não está aqui usa o ícone padrão.
ICONES_POR_SLUG = {
    'aromatizantes-e-odorizadores': 'ti-wind',
    'descartaveis': 'ti-cup',
    'doces-e-variedades': 'ti-candy',
    'lavanderia-e-saboes': 'ti-wash-machine',
    'limpeza-geral': 'ti-spray',
    'luvas-toucas-e-protecao': 'ti-hand-stop',
    'panos-esponjas-e-fibras': 'ti-sparkles',
    'papeis-e-dispensers': 'ti-toilet-paper',
    'piscina-e-tratamento-de-agua': 'ti-pool',
    'sacos-de-lixo-e-lixeiras': 'ti-trash',
    'utensilios-rodos-e-mops': 'ti-brush',
    'alcool-sabonetes-e-higiene': 'ti-bottle',
}


# Nome curto para as pílulas do celular (o nome completo não cabe). Slug desconhecido usa o nome inteiro.
NOMES_CURTOS = {
    'aromatizantes-e-odorizadores': 'Aromatizantes',
    'descartaveis': 'Descartáveis',
    'doces-e-variedades': 'Doces',
    'lavanderia-e-saboes': 'Lavanderia',
    'limpeza-geral': 'Limpeza Geral',
    'luvas-toucas-e-protecao': 'Luvas e Proteção',
    'panos-esponjas-e-fibras': 'Panos e Esponjas',
    'papeis-e-dispensers': 'Papéis',
    'piscina-e-tratamento-de-agua': 'Piscina',
    'sacos-de-lixo-e-lixeiras': 'Sacos de Lixo',
    'utensilios-rodos-e-mops': 'Utensílios',
    'alcool-sabonetes-e-higiene': 'Higiene',
}


@register.filter
def icone_categoria(categoria):
    """Recebe a categoria (ou só o slug) e devolve a classe do ícone, ex.: 'ti-pool'."""
    slug = getattr(categoria, 'slug', categoria)
    return ICONES_POR_SLUG.get(slug, ICONE_PADRAO)


@register.filter
def nome_curto_categoria(categoria):
    """Recebe a categoria e devolve o nome curto (ex.: 'Piscina'); slug desconhecido devolve o nome inteiro."""
    return NOMES_CURTOS.get(getattr(categoria, 'slug', categoria), getattr(categoria, 'nome', categoria))
