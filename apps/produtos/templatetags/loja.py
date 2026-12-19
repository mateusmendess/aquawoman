"""Link do WhatsApp da loja (pedido R2). O número vem de settings.LOJA: nenhum template escreve o telefone."""
from django import template

from apps.pedidos import whatsapp

register = template.Library()


@register.simple_tag
def link_whatsapp(texto=''):
    """Endereço wa.me da loja; com `texto`, a conversa já abre com a mensagem escrita."""
    return whatsapp.link_whatsapp(texto)
