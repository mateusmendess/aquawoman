"""Link do WhatsApp da loja e a mensagem pronta do pedido. O número vem de settings.LOJA."""
from urllib.parse import quote

from django.conf import settings

from .endereco import fora_da_cidade


def link_whatsapp(texto=''):
    """Endereço wa.me da loja; com `texto`, a conversa já abre com a mensagem escrita."""
    link = f"https://wa.me/{settings.LOJA['whatsapp_numero']}"
    if texto:
        link += f"?text={quote(texto, safe='')}"
    return link


def _reais(valor):
    return f'R$ {valor:.2f}'.replace('.', ',')


def link_do_mapa(pedido):
    """Link do Google Maps para o ponto do pedido; vazio se não houver ponto ou for retirada."""
    if pedido.forma_recebimento == 'retirada' or pedido.latitude is None or pedido.longitude is None:
        return ''
    return f'https://www.google.com/maps?q={pedido.latitude:.6f},{pedido.longitude:.6f}'


def mensagem_whatsapp(pedido):
    """Texto puro que o cliente envia para a loja depois de fazer o pedido."""
    linhas = [f'Olá! Fiz o *pedido nº {pedido.id}* no site.', '']
    for item in pedido.itens.select_related('produto'):
        linhas.append(f'{item.quantidade}× {item.produto.nome} — {_reais(item.subtotal())}')
    linhas += [f'*Total: {_reais(pedido.total)}*', '']

    if pedido.forma_recebimento == 'retirada':
        linhas.append('Recebimento: Retirada na loja')
    else:
        entrega = f'Entrega: {pedido.endereco}'
        if fora_da_cidade(pedido.endereco):
            entrega += f" (fora de {settings.LOJA['cidade']}: combinar a entrega)"
        linhas.append(entrega)
        if link_do_mapa(pedido):
            linhas.append(f'Localização: {link_do_mapa(pedido)}')

    pagamento = f'Pagamento: {pedido.rotulo_pagamento}'
    if pedido.forma_pagamento == 'pix_agora':
        pagamento += ' (vou mandar o comprovante)'
    elif pedido.forma_pagamento == 'dinheiro' and pedido.troco_para is not None:
        pagamento += f' (troco para {_reais(pedido.troco_para)})'
    linhas.append(pagamento)

    if pedido.observacao:
        linhas.append(f'Observação: {pedido.observacao}')
    linhas.append(f'Nome: {pedido.nome}')
    return '\n'.join(linhas)
