"""Link do WhatsApp da loja (pedido R2). O número vem de settings.LOJA: nenhum template escreve o telefone."""
from urllib.parse import quote

from django import template
from django.conf import settings

register = template.Library()


@register.simple_tag
def link_whatsapp(texto=''):
    """Endereço wa.me da loja; com `texto`, a conversa já abre com a mensagem escrita."""
    link = f"https://wa.me/{settings.LOJA['whatsapp_numero']}"
    if texto:
        link += f"?text={quote(texto, safe='')}"
    return link
