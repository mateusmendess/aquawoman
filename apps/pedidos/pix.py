"""Pix "copia e cola" sem intermediário (BR Code estático, padrão EMV do Banco Central).

O código só leva a chave, o nome e a cidade da loja (settings.LOJA['pix']), o valor e o número
do pedido já gravado. Nenhum texto digitado pelo cliente entra aqui.
"""
import re
import unicodedata
from decimal import Decimal

import segno
from django.conf import settings
from django.utils.safestring import mark_safe

TAMANHO_MAXIMO_CHAVE = 77  # limite do Banco Central para a chave dentro do campo 26


def crc16(texto):
    """CRC16-CCITT-FALSE (polinômio 0x1021, início 0xFFFF) em 4 hexadecimais maiúsculos."""
    crc = 0xFFFF
    for byte in texto.encode('utf-8'):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return f'{crc:04X}'


def _campo(numero, valor):
    if not 1 <= len(valor) <= 99:
        raise ValueError(f'Campo {numero} do Pix vazio ou longo demais.')
    return f'{numero}{len(valor):02d}{valor}'


def _limpar(texto, limite):
    """Sem acento, em maiúsculas, só A-Z, 0-9 e espaço, cortado no limite."""
    sem_acento = unicodedata.normalize('NFD', texto)
    sem_acento = ''.join(c for c in sem_acento if not unicodedata.combining(c))
    limpo = re.sub(r'[^A-Z0-9 ]', '', sem_acento.upper())
    return ' '.join(limpo.split())[:limite].strip()


def payload_pix(chave, nome, cidade, valor, identificador):
    """Monta o "Pix copia e cola". ValueError se o valor não for positivo ou faltar algum dado."""
    valor = Decimal(str(valor)).quantize(Decimal('0.01'))
    if valor <= 0:
        raise ValueError('O valor do Pix precisa ser maior que zero.')
    chave = chave.strip()
    if not chave or len(chave) > TAMANHO_MAXIMO_CHAVE:
        raise ValueError('Chave Pix vazia ou longa demais.')
    codigo = ''.join([
        _campo('00', '01'),
        _campo('26', _campo('00', 'br.gov.bcb.pix') + _campo('01', chave)),
        _campo('52', '0000'),
        _campo('53', '986'),
        _campo('54', f'{valor:.2f}'),
        _campo('58', 'BR'),
        _campo('59', _limpar(nome, 25)),
        _campo('60', _limpar(cidade, 15)),
        _campo('62', _campo('05', re.sub(r'[^A-Za-z0-9]', '', identificador)[:25])),
        '6304',  # o CRC é calculado incluindo o próprio ID e tamanho
    ])
    return codigo + crc16(codigo)


def pix_configurado():
    """True se dá para gerar o código: a chave e também nome e cidade, obrigatórios no padrão."""
    pix = settings.LOJA['pix']
    return bool(
        0 < len(pix['chave'].strip()) <= TAMANHO_MAXIMO_CHAVE
        and _limpar(pix['nome'], 25)
        and _limpar(pix['cidade'], 15)
    )


def codigo_do_pedido(pedido):
    """Copia e cola do pedido gravado (valor e número vêm do banco)."""
    pix = settings.LOJA['pix']
    return payload_pix(pix['chave'], pix['nome'], pix['cidade'], pedido.total, f'PEDIDO{pedido.id}')


def qr_svg(codigo):
    """QR Code como <svg> para embutir na página: só desenho, sem texto, style nem arquivo externo."""
    qr = segno.make(codigo, error='m', micro=False)
    return mark_safe(qr.svg_inline(omitsize=True, light='#fff', border=4, svgclass='qr-pix', lineclass=None))
