import math
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.vary import vary_on_headers

from .consultas import (
    ORDEM_PADRAO,
    ORDENS,
    destaques_da_home,
    filtrar_por_busca,
    ordenar,
    produtos_da_loja,
    produtos_parecidos,
)
from .models import Categoria, Produto

POR_PAGINA = 24
SUGESTOES_MAXIMO = 5
SUGESTOES_MINIMO_CARACTERES = 2
TAMANHO_META_DESCRICAO = 160

ORDENS_ROTULOS = [
    ('nome', 'Nome A–Z'),
    ('menor-preco', 'Menor preço'),
    ('maior-preco', 'Maior preço'),
    ('destaques', 'Destaques primeiro'),
]


def _numero_da_pagina(texto):
    """Número da página pedido na URL. Texto, vazio, zero ou negativo viram 1."""
    try:
        return max(1, int(texto))
    except (TypeError, ValueError):
        return 1


def home(request):
    return render(request, 'home.html', {'destaques': destaques_da_home()})


# Resposta muda conforme o htmx (parte da página ou página inteira): avisa os caches.
@vary_on_headers('HX-Request', 'HX-History-Restore-Request')
def lista_produtos(request):
    slugs = list(dict.fromkeys(s for s in request.GET.getlist('categoria') if s))
    busca = request.GET.get('busca', '').strip()[:100]
    so_estoque = request.GET.get('estoque') == '1'
    ordem = request.GET.get('ordem')
    if ordem not in ORDENS:
        ordem = ORDEM_PADRAO

    produtos = produtos_da_loja()
    if slugs:
        produtos = produtos.filter(categoria__slug__in=slugs)
    produtos = filtrar_por_busca(produtos, busca)
    if so_estoque:
        produtos = produtos.filter(estoque__gt=0)
    produtos = ordenar(produtos, ordem)

    total = produtos.count()
    ultima_pagina = max(1, math.ceil(total / POR_PAGINA))
    pagina_pedida = _numero_da_pagina(request.GET.get('pagina'))
    pagina = min(pagina_pedida, ultima_pagina)

    # O htmx pede só um pedaço; a volta pelo botão "voltar" (HX-History-Restore-Request) quer a página inteira.
    pedido_htmx = request.headers.get('HX-Request') and not request.headers.get('HX-History-Restore-Request')
    mostrar_mais = bool(pedido_htmx) and pagina_pedida > 1
    if mostrar_mais:
        # "Mostrar mais": só os cartões da página pedida (nada, se passou do fim).
        itens = [] if pagina_pedida > ultima_pagina else list(produtos[(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA])
    else:
        # Página inteira ou filtro novo: tudo desde o começo até a página pedida (a URL compartilhada mostra o mesmo).
        itens = list(produtos[:pagina * POR_PAGINA])

    parametros = [('categoria', s) for s in slugs]
    if busca:
        parametros.append(('busca', busca))
    if so_estoque:
        parametros.append(('estoque', '1'))
    if ordem != ORDEM_PADRAO:
        parametros.append(('ordem', ordem))
    tem_mais = pagina * POR_PAGINA < total
    url_lista = reverse('produtos:lista')
    url_proxima = f"{url_lista}?{urlencode(parametros + [('pagina', pagina + 1)])}" if tem_mais else ''

    # Nome da categoria para a contagem ("15 produtos em Piscina"): com um filtro só, todo resultado é dela.
    categoria_unica = itens[0].categoria.nome if len(slugs) == 1 and itens else ''
    # Título e caminho: uma categoria só e sem busca = o nome dela; com busca = "Resultados para"; senão "Produtos".
    categoria_titulo = ''
    if len(slugs) == 1 and not busca:
        categoria_titulo = Categoria.objects.filter(slug=slugs[0], ativo=True).values_list('nome', flat=True).first() or ''
    titulo_h1 = f'Resultados para “{busca}”' if busca else (categoria_titulo or 'Produtos')
    contexto = {
        'titulo_h1': titulo_h1,
        'titulo_pagina': titulo_h1,
        'categoria_titulo': categoria_titulo,
        'produtos': itens,
        'total': total,
        'busca': busca,
        'so_estoque': so_estoque,
        'ordem': ordem,
        'ordens': ORDENS_ROTULOS,
        'categorias_selecionadas': slugs,
        'tem_filtro': bool(slugs or busca or so_estoque or ordem != ORDEM_PADRAO),
        'tem_mais': tem_mais,
        'url_proxima': url_proxima,
        'url_lista': url_lista,
        'categoria_unica': categoria_unica,
    }
    if mostrar_mais:
        return render(request, 'produtos/partials/cartoes_pagina.html', contexto)
    if pedido_htmx:
        # O htmx troca o <title> da página quando a resposta traz um.
        return render(request, 'produtos/partials/catalogo.html', {**contexto, 'com_titulo': True})
    return render(request, 'produtos/lista.html', contexto)


def sugestoes(request):
    """Sugestões da busca (htmx): até 5 produtos ativos e o link "Ver todos". Menos de 2 caracteres: vazio."""
    texto = (request.GET.get('q') or request.GET.get('busca') or '').strip()[:100]
    if len(texto) < SUGESTOES_MINIMO_CARACTERES:
        return HttpResponse('')
    encontrados = filtrar_por_busca(produtos_da_loja(), texto)
    total = encontrados.count()
    produtos = list(ordenar(encontrados, ORDEM_PADRAO)[:SUGESTOES_MAXIMO]) if total else []
    return render(request, 'produtos/partials/sugestoes.html', {
        'produtos': produtos,
        'total': total,
        'texto': texto,
        'url_todos': f"{reverse('produtos:lista')}?{urlencode({'busca': texto})}",
    })


def detalhe(request, slug):
    produto = get_object_or_404(Produto.objects.select_related('categoria'), slug=slug, ativo=True)
    nome = produto.nome
    if produto.descricao.strip():
        meta_descricao = ' '.join(produto.descricao.split())  # uma linha só, sem quebras
        if len(meta_descricao) > TAMANHO_META_DESCRICAO:
            meta_descricao = meta_descricao[:TAMANHO_META_DESCRICAO - 1].rstrip() + '…'
    else:
        preco = f"{produto.preco:.2f}".replace('.', ',')
        meta_descricao = f"{nome} por R$ {preco} na Aquawoman. Entrega grátis em {settings.LOJA['cidade']}."
    return render(request, 'produtos/detalhe.html', {
        'produto': produto,
        'meta_descricao': meta_descricao,
        'og_imagem': request.build_absolute_uri(produto.foto.url) if produto.foto else '',
        'parecidos': list(produtos_parecidos(produto)),
        'quantidade_maxima': min(produto.estoque, 99),
        'texto_whatsapp': f"Olá! Tenho uma dúvida sobre: {nome}" + (f" (cód. {produto.codigo})" if produto.codigo else ''),
    })
