from django.contrib import admin
from .models import Pedido, ItemPedido

class SomenteLeituraMixin:
    # Mudar itens por aqui deixaria o estoque reservado errado.
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

class ItemPedidoInline(SomenteLeituraMixin, admin.TabularInline):
    model = ItemPedido
    extra = 0

@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ['id', 'nome', 'telefone', 'status', 'forma_pagamento', 'total', 'criado_em']
    list_filter = ['status', 'forma_pagamento']
    search_fields = ['nome', 'telefone']
    # O status muda só pelo painel (apps/pedidos/estoque.py: mudar_status).
    readonly_fields = ['status', 'estoque_reservado']
    inlines = [ItemPedidoInline]

@admin.register(ItemPedido)
class ItemPedidoAdmin(SomenteLeituraMixin, admin.ModelAdmin):
    list_display = ['pedido', 'produto', 'quantidade', 'preco_unitario']