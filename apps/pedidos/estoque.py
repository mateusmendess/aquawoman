"""Regras de estoque e de status do pedido num lugar só.

O estoque baixa quando o pedido é criado e volta quando ele é cancelado. Toda mudança
de status deve passar por mudar_status. Ordem das travas: primeiro o pedido, depois os
produtos em ordem de id (a mesma ordem para todos evita que dois processos se esperem
para sempre).
"""
from collections import Counter

from django.db import transaction

from apps.produtos.models import Produto

from .models import Pedido


class EstoqueInsuficiente(Exception):
    """Falta estoque para reservar o pedido; `nomes` lista os produtos em falta."""

    def __init__(self, nomes):
        self.nomes = list(nomes)
        super().__init__('Sem estoque suficiente de: ' + ', '.join(self.nomes))


def _travar_pedido(pedido):
    # Relê do banco com trava: o objeto recebido pode estar desatualizado.
    return Pedido.objects.select_for_update().get(pk=pedido.pk)


def _travar_produtos(pedido):
    """Devolve (produtos travados, quantidade total por produto)."""
    quantidades = Counter()
    for produto_id, quantidade in pedido.itens.values_list('produto_id', 'quantidade'):
        quantidades[produto_id] += quantidade
    produtos = list(
        Produto.objects.select_for_update().filter(pk__in=list(quantidades)).order_by('pk')
    )
    return produtos, quantidades


def _marcar_reserva(pedido, reservado):
    Pedido.objects.filter(pk=pedido.pk).update(estoque_reservado=reservado)
    pedido.estoque_reservado = reservado


def reservar(pedido):
    """Baixa o estoque dos itens, tudo ou nada. Se já estiver reservado, não faz nada."""
    with transaction.atomic():
        if _travar_pedido(pedido).estoque_reservado:
            return
        produtos, quantidades = _travar_produtos(pedido)
        faltando = [p.nome for p in produtos if p.estoque < quantidades[p.pk]]
        if faltando:
            raise EstoqueInsuficiente(faltando)
        for produto in produtos:
            produto.estoque -= quantidades[produto.pk]
        Produto.objects.bulk_update(produtos, ['estoque'])
        _marcar_reserva(pedido, True)


def devolver(pedido):
    """Devolve o estoque dos itens, só se estiver reservado (nunca em dobro)."""
    with transaction.atomic():
        if not _travar_pedido(pedido).estoque_reservado:
            return
        produtos, quantidades = _travar_produtos(pedido)
        for produto in produtos:
            produto.estoque += quantidades[produto.pk]
        Produto.objects.bulk_update(produtos, ['estoque'])
        _marcar_reserva(pedido, False)


def mudar_status(pedido, novo_status):
    """Única porta para mudar o status.

    ValueError se o status não existe; EstoqueInsuficiente se reabrir um cancelado
    sem estoque (o status fica como estava).
    """
    if novo_status not in dict(Pedido.STATUS_CHOICES):
        raise ValueError(f'Status inválido: {novo_status!r}')
    with transaction.atomic():
        atual = _travar_pedido(pedido)
        if novo_status == 'cancelado':
            devolver(atual)
        elif atual.status == 'cancelado':
            reservar(atual)
        atual.status = novo_status
        atual.save(update_fields=['status', 'atualizado_em'])
    pedido.status = atual.status
    pedido.estoque_reservado = atual.estoque_reservado
