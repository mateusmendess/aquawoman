"""Carga do catálogo da loja a partir de um CSV.

Usado pela migração 0003 (carga automática no deploy) e pelo comando importar_catalogo.
As funções recebem as classes de modelo porque a migração trabalha com os modelos históricos.
"""
import csv
import re
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

COLUNAS = ['codigo', 'nome', 'categoria', 'preco', 'estoque', 'ativo']

# Nome da categoria -> aparece no site? A migração 0003 depende desta lista.
CATEGORIAS = {
    'Aromatizantes e Odorizadores': True,
    'Descartáveis': True,
    'Doces e Variedades': False,
    'Lavanderia e Sabões': True,
    'Limpeza Geral': True,
    'Luvas, Toucas e Proteção': True,
    'Panos, Esponjas e Fibras': True,
    'Papéis e Dispensers': True,
    'Piscina e Tratamento de Água': True,
    'Sacos de Lixo e Lixeiras': True,
    'Utensílios, Rodos e Mops': True,
    'Álcool, Sabonetes e Higiene': True,
}

TAMANHO_SLUG = 50  # limite do SlugField; o PostgreSQL recusa texto maior


class ErroCatalogo(ValueError):
    """Arquivo de catálogo inválido: nada foi gravado."""


def ler_catalogo(caminho):
    """Lê o CSV e devolve as linhas como dicionários de texto (a validação é na carga)."""
    with open(caminho, encoding='utf-8-sig', newline='') as arquivo:
        leitor = csv.DictReader(arquivo)
        if leitor.fieldnames != COLUNAS:
            raise ErroCatalogo(f'O cabeçalho precisa ser exatamente: {",".join(COLUNAS)}')
        return list(leitor)


def slug_do_produto(nome, codigo):
    # Só a parte do nome é encurtada: o código no fim garante que o slug não se repete.
    sufixo = f'-{codigo}'
    return slugify(nome)[:TAMANHO_SLUG - len(sufixo)].rstrip('-') + sufixo


def _numero(texto, formato):
    return re.fullmatch(formato, texto or '', re.ASCII) is not None


def _validar(linhas):
    if not linhas:
        raise ErroCatalogo('O arquivo não tem nenhum produto.')
    validas = []
    codigos = set()
    for numero, linha in enumerate(linhas, start=2):  # a linha 1 do arquivo é o cabeçalho
        def erro(mensagem):
            return ErroCatalogo(f'Linha {numero}: {mensagem}')

        if set(linha) != set(COLUNAS):
            raise erro('quantidade de colunas errada')
        nome = (linha['nome'] or '').strip()
        # Até 9 dígitos: cabe no inteiro do PostgreSQL.
        if not _numero(linha['codigo'], r'\d{1,9}') or int(linha['codigo']) == 0:
            raise erro('código precisa ser um inteiro positivo')
        codigo = int(linha['codigo'])
        if codigo in codigos:
            raise erro(f'código {codigo} repetido')
        if not nome or len(nome) > 200:
            raise erro('nome vazio ou com mais de 200 caracteres')
        if linha['categoria'] not in CATEGORIAS:
            raise erro('categoria fora da lista')
        if not _numero(linha['preco'], r'\d{1,8}\.\d{2}') or Decimal(linha['preco']) <= 0:
            raise erro('preço precisa ser maior que zero, com 2 casas (ex.: 12.50)')
        if not _numero(linha['estoque'], r'\d{1,9}'):
            raise erro('estoque precisa ser um inteiro, zero ou mais')
        if linha['ativo'] not in ('0', '1'):
            raise erro('ativo precisa ser 0 ou 1')
        codigos.add(codigo)
        validas.append({
            'codigo': codigo,
            'nome': nome,
            'categoria': linha['categoria'],
            'preco': Decimal(linha['preco']),
            'estoque': int(linha['estoque']),
            'ativo': linha['ativo'] == '1',
        })
    return validas


def _carregar_categorias(Categoria):
    """Garante as 12 categorias e devolve {nome: categoria} e quantas já existiam."""
    slugs = {slugify(nome): nome for nome in CATEGORIAS}
    existentes = set(Categoria.objects.filter(slug__in=slugs).values_list('slug', flat=True))
    Categoria.objects.bulk_create(
        Categoria(nome=nome, slug=slug) for slug, nome in slugs.items() if slug not in existentes
    )
    ativas = [slug for slug, nome in slugs.items() if CATEGORIAS[nome]]
    Categoria.objects.filter(slug__in=slugs).update(ativo=False)
    Categoria.objects.filter(slug__in=ativas).update(ativo=True)
    categorias = {slugs[c.slug]: c for c in Categoria.objects.filter(slug__in=slugs)}
    return categorias, len(existentes)


def carregar_catalogo(Categoria, Produto, linhas, aplicar):
    """Cria/atualiza os produtos do arquivo (por código) e desativa os antigos, sem apagar.

    Com aplicar=False faz o mesmo caminho e desfaz tudo no fim (simulação).
    """
    linhas = _validar(linhas)
    with transaction.atomic():
        categorias, reaproveitadas = _carregar_categorias(Categoria)

        # Uma consulta só para achar o que já existe, em vez de um update_or_create por linha.
        existentes = {
            p.codigo: p for p in Produto.objects.filter(codigo__in=[linha['codigo'] for linha in linhas])
        }
        criar, atualizar = [], []
        for linha in linhas:
            produto = existentes.get(linha['codigo'])
            if produto:
                atualizar.append(produto)
            else:
                produto = Produto(codigo=linha['codigo'])
                criar.append(produto)
            produto.nome = linha['nome']
            produto.slug = slug_do_produto(linha['nome'], linha['codigo'])
            produto.categoria = categorias[linha['categoria']]
            produto.preco = linha['preco']
            produto.estoque = linha['estoque']
            produto.ativo = linha['ativo']
            produto.atualizado_em = timezone.now()  # o bulk_update não preenche sozinho
        Produto.objects.bulk_create(criar)
        Produto.objects.bulk_update(
            atualizar, ['nome', 'slug', 'categoria', 'preco', 'estoque', 'ativo', 'atualizado_em']
        )

        resumo = {
            'categorias_criadas': len(CATEGORIAS) - reaproveitadas,
            'categorias_reaproveitadas': reaproveitadas,
            'categorias_desativadas': Categoria.objects.filter(ativo=True).exclude(
                pk__in=[c.pk for c in categorias.values()]
            ).update(ativo=False),
            'produtos_criados': len(criar),
            'produtos_atualizados': len(atualizar),
            'produtos_desativados': Produto.objects.filter(
                codigo__isnull=True, ativo=True
            ).update(ativo=False),
        }
        if not aplicar:
            transaction.set_rollback(True)
    return resumo


def desfazer_catalogo(Categoria, Produto, codigos):
    """Volta ao catálogo antigo: desativa os produtos e categorias da carga e reativa os antigos."""
    slugs = [slugify(nome) for nome in CATEGORIAS]
    with transaction.atomic():
        Produto.objects.filter(codigo__in=codigos).update(ativo=False)
        Produto.objects.filter(codigo__isnull=True).update(ativo=True)
        Categoria.objects.filter(slug__in=slugs).update(ativo=False)
        Categoria.objects.exclude(slug__in=slugs).update(ativo=True)
        # Categoria antiga que a carga reaproveitou (mesmo slug) também volta, com seus produtos.
        com_antigos = Produto.objects.filter(codigo__isnull=True).values('categoria')
        Categoria.objects.filter(pk__in=com_antigos).update(ativo=True)
