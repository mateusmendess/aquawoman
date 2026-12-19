from django.db import models
from apps.produtos.models import Produto

class Pedido(models.Model):
    STATUS_CHOICES = [
        ('pendente', 'Aguardando confirmação'),
        ('confirmado', 'Confirmado'),
        ('em_entrega', 'Em Entrega'),
        ('entregue', 'Entregue'),
        ('cancelado', 'Cancelado'),
    ]

    RECEBIMENTO_CHOICES = [
        ('entrega', 'Entrega em casa'),
        ('retirada', 'Retirada na loja'),
    ]

    PAGAMENTO_CHOICES = [
        ('pix_agora', 'Pix agora'),
        ('dinheiro', 'Dinheiro na entrega'),
        ('cartao', 'Cartão na entrega'),
        ('pix', 'Pix na entrega'),
        # Só em pedidos antigos (Mercado Pago, retirado no pedido R3a): o checkout nunca aceita.
        ('pix_online', 'Pix online (antigo)'),
        ('cartao_online', 'Cartão online (antigo)'),
    ]

    nome = models.CharField(max_length=200)
    telefone = models.CharField(max_length=20)
    endereco = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pendente')
    # True enquanto as quantidades deste pedido estão fora do estoque (ver estoque.py).
    estoque_reservado = models.BooleanField(default=False)
    forma_recebimento = models.CharField(max_length=20, choices=RECEBIMENTO_CHOICES, default='entrega')
    forma_pagamento = models.CharField(max_length=20, choices=PAGAMENTO_CHOICES, default='dinheiro')
    troco_para = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    observacao = models.TextField(blank=True, default='')
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    cliente = models.ForeignKey(          
        'clientes.Cliente',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pedidos',
    )

    class Meta:
        verbose_name = 'Pedido'
        verbose_name_plural = 'Pedidos'
        ordering = ['-criado_em']

    def __str__(self):
        return f'Pedido #{self.id} — {self.nome}'

    @property
    def rotulo_pagamento(self):
        """Forma de pagamento para mostrar na tela: na retirada, "na entrega" vira "na retirada"."""
        return rotulo_pagamento(self.forma_pagamento, self.forma_recebimento)


def rotulo_pagamento(forma_pagamento, forma_recebimento):
    rotulo = dict(Pedido.PAGAMENTO_CHOICES).get(forma_pagamento, forma_pagamento)
    if forma_recebimento == 'retirada':
        rotulo = rotulo.replace('na entrega', 'na retirada')
    return rotulo


class ItemPedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='itens')
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT)
    quantidade = models.PositiveIntegerField(default=1)
    preco_unitario = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        verbose_name = 'Item do Pedido'
        verbose_name_plural = 'Itens do Pedido'

    def __str__(self):
        return f'{self.quantidade}x {self.produto.nome}'

    def subtotal(self):
        return self.quantidade * self.preco_unitario