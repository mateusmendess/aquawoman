from pathlib import Path

from django.db import migrations

from apps.produtos.catalogo import carregar_catalogo, desfazer_catalogo, ler_catalogo

# Retrato fixo: nunca editar este CSV. Carga futura = arquivo e migração novos.
ARQUIVO = Path(__file__).resolve().parent.parent / 'dados' / 'catalogo_2026_12.csv'


def carregar(apps, schema_editor):
    carregar_catalogo(
        apps.get_model('produtos', 'Categoria'),
        apps.get_model('produtos', 'Produto'),
        ler_catalogo(ARQUIVO),
        aplicar=True,
    )


def desfazer(apps, schema_editor):
    desfazer_catalogo(
        apps.get_model('produtos', 'Categoria'),
        apps.get_model('produtos', 'Produto'),
        [int(linha['codigo']) for linha in ler_catalogo(ARQUIVO)],
    )


class Migration(migrations.Migration):

    dependencies = [
        ('produtos', '0002_produto_codigo'),
    ]

    operations = [
        migrations.RunPython(carregar, desfazer),
    ]
