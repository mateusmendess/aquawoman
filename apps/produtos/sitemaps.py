from urllib.parse import urlencode

from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from .context_processors import categorias_com_produtos
from .models import Produto

class ProdutoSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return Produto.objects.filter(ativo=True)

    def location(self, item):
        return item.get_absolute_url()

class StaticSitemap(Sitemap):
    changefreq = 'monthly'
    priority = 0.5

    def items(self):
        return ['produtos:lista', 'pedidos:meus_pedidos']

    def location(self, item):
        return reverse(item)


class CategoriaSitemap(Sitemap):
    # A lista já filtrada por categoria (cada uma tem produtos, senão nem entra).
    changefreq = 'weekly'
    priority = 0.6

    def items(self):
        return categorias_com_produtos()

    def location(self, item):
        return f"{reverse('produtos:lista')}?{urlencode({'categoria': item.slug})}"
