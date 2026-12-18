"""Dados que todo template da loja recebe (pedido R2): os dados da loja e as categorias do menu."""
from django.conf import settings
from django.db.models import Count, Q
from django.utils.functional import SimpleLazyObject

from .models import Categoria


def categorias_com_produtos():
    """Categorias ativas com pelo menos 1 produto ativo, com a contagem em `total`.
    Mais produtos primeiro, depois por nome. UMA consulta (a contagem vem no mesmo SELECT)."""
    return list(
        Categoria.objects.filter(ativo=True)
        .annotate(total=Count('produtos', filter=Q(produtos__ativo=True)))
        .filter(total__gt=0)
        .order_by('-total', 'nome')
    )


CATEGORIA_ATIVA_TODAS = '__todas__'


def categoria_ativa(request):
    """Qual item das barras de categoria está ativo, só em /produtos/: '__todas__' (nenhuma categoria na URL),
    o slug (exatamente uma) ou '' (duas ou mais, ou outra página). O main.js repete a mesma regra depois do htmx."""
    if request.path != '/produtos/':
        return ''
    slugs = {s for s in request.GET.getlist('categoria') if s}
    if not slugs:
        return CATEGORIA_ATIVA_TODAS
    return next(iter(slugs)) if len(slugs) == 1 else ''


def loja_e_categorias(request):
    # Preguiçoso: a consulta só roda se o template usar `categorias_menu` (o painel não usa).
    return {
        'LOJA': settings.LOJA,
        'categorias_menu': SimpleLazyObject(categorias_com_produtos),
        'categoria_ativa': categoria_ativa(request),
    }
