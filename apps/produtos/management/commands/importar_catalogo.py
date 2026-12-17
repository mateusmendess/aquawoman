from django.core.management.base import BaseCommand, CommandError

from apps.produtos.catalogo import ErroCatalogo, carregar_catalogo, ler_catalogo
from apps.produtos.models import Categoria, Produto


class Command(BaseCommand):
    help = 'Carrega o catálogo de um CSV. Sem --aplicar, só simula e não grava nada.'

    def add_arguments(self, parser):
        parser.add_argument('caminho', help='arquivo CSV do catálogo')
        parser.add_argument('--aplicar', action='store_true', help='grava de verdade')

    def handle(self, *args, **opcoes):
        aplicar = opcoes['aplicar']
        try:
            resumo = carregar_catalogo(Categoria, Produto, ler_catalogo(opcoes['caminho']), aplicar)
        except (ErroCatalogo, OSError, UnicodeDecodeError) as erro:
            raise CommandError(f'Nada foi gravado. {erro}') from erro

        self.stdout.write('CARGA APLICADA' if aplicar else 'SIMULAÇÃO (nada foi gravado)')
        for chave, quantidade in resumo.items():
            self.stdout.write(f'- {chave.replace("_", " ")}: {quantidade}')
        if not aplicar:
            self.stdout.write('Para gravar, rode de novo com --aplicar.')
