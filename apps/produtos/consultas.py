"""Consultas do catálogo usadas pela lista, pelas sugestões da busca e pela home (pedido R2)."""
from django.db.models import Case, IntegerField, Q, Value, When

from .models import Produto

ORDENS = {
    'nome': ('nome', 'id'),
    'menor-preco': ('preco', 'nome', 'id'),
    'maior-preco': ('-preco', 'nome', 'id'),
    'destaques': ('-destaque', 'nome', 'id'),
}
ORDEM_PADRAO = 'nome'

# Um número de código com mais dígitos que isto nunca existe (e estouraria o inteiro do banco).
MAX_DIGITOS_CODIGO = 9


def produtos_da_loja():
    """Produtos que o cliente pode ver: ativos e em categoria ativa (com a categoria já carregada)."""
    return Produto.objects.filter(ativo=True, categoria__ativo=True).select_related('categoria')


def filtrar_por_busca(consulta, texto):
    """Todas as palavras do texto têm que aparecer no nome (sem diferenciar maiúscula).
    Se o texto for só número, procura também o código exato. Sem texto, não filtra."""
    texto = (texto or '').strip()
    palavras = texto.split()
    if not palavras:
        return consulta
    condicao = Q()
    for palavra in palavras:
        condicao &= Q(nome__icontains=palavra)
    if texto.isascii() and texto.isdigit() and len(texto) <= MAX_DIGITOS_CODIGO:
        condicao |= Q(codigo=int(texto))
    return consulta.filter(condicao)


def ordenar(consulta, ordem):
    return consulta.order_by(*ORDENS.get(ordem, ORDENS[ORDEM_PADRAO]))


def produtos_parecidos(produto, limite=4):
    """Da mesma categoria, sem o próprio: em estoque primeiro, depois destaque e nome."""
    return (
        produtos_da_loja()
        .filter(categoria=produto.categoria)
        .exclude(pk=produto.pk)
        .annotate(sem_estoque=Case(When(estoque__gt=0, then=Value(0)), default=Value(1), output_field=IntegerField()))
        .order_by('sem_estoque', '-destaque', 'nome', 'id')[:limite]
    )


def destaques_da_home(quantidade=4):
    """Primeiro os marcados como destaque e em estoque; se faltar, completa com produtos em
    estoque (com foto primeiro, depois por nome)."""
    em_estoque = produtos_da_loja().filter(estoque__gt=0)
    escolhidos = list(em_estoque.filter(destaque=True).order_by('nome', 'id')[:quantidade])
    faltam = quantidade - len(escolhidos)
    if faltam > 0:
        sem_foto = Case(
            When(Q(foto__isnull=True) | Q(foto=''), then=Value(1)), default=Value(0), output_field=IntegerField()
        )
        escolhidos += list(
            em_estoque.exclude(pk__in=[p.pk for p in escolhidos])
            .annotate(sem_foto=sem_foto)
            .order_by('sem_foto', 'nome', 'id')[:faltam]
        )
    return escolhidos
