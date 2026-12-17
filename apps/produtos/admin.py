from django import forms
from django.contrib import admin
from .models import Categoria, Produto

@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ['nome', 'icone', 'ativo']
    prepopulated_fields = {'slug': ('nome',)}
    list_editable = ['ativo']

class ProdutoForm(forms.ModelForm):
    # Estoque que estava no banco quando a página foi aberta.
    estoque_ao_abrir = forms.IntegerField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['estoque_ao_abrir'] = self.instance.estoque

    def clean(self):
        dados = super().clean()
        if self.instance.pk:
            # Trava o produto até o fim da gravação: um pedido não baixa o estoque no meio.
            atual = Produto.objects.select_for_update().get(pk=self.instance.pk).estoque
            if dados.get('estoque_ao_abrir') != atual:
                self.add_error('estoque', (
                    f'O estoque deste produto mudou desde que você abriu a página (agora: {atual}). '
                    'Recarregue e salve de novo.'
                ))
        return dados


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    form = ProdutoForm
    readonly_fields = ['codigo']
    list_display = ['nome', 'codigo', 'categoria', 'preco', 'estoque', 'ativo', 'destaque']
    prepopulated_fields = {'slug': ('nome',)}
    list_editable = ['ativo', 'destaque', 'preco']
    list_filter = ['categoria', 'ativo', 'destaque']
    search_fields = ['nome', 'codigo', 'descricao']