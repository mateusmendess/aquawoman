"""Endereço de entrega digitado em campos separados e gravado num texto só.

Formato: "Rua, Número, Complemento — Bairro, Cidade (Referência)"; complemento e referência são opcionais.
Os sinais que separam as partes são tirados do que o cliente digita, para a cidade poder ser lida de volta
(o pedido não tem coluna de cidade).
"""
import re
import unicodedata

from django.conf import settings

# Serve para os endereços gravados antes do R3c (sem complemento) e para os novos.
_FORMATO = re.compile(
    r'^(?P<principal>[^—]+, [^,—]+(?:, [^,—]+)?) — (?P<bairro>[^,()—]+), (?P<cidade>[^,()—]+)'
    r'(?: \((?P<referencia>.*)\))?$'
)


def _sem(sinais, texto):
    return ' '.join(re.sub(f'[{sinais}]', ' ', texto).split())


def montar_endereco(rua, numero, bairro, cidade, referencia='', complemento=''):
    principal = f"{_sem('—', rua)}, {_sem(',—', numero)}"
    complemento = _sem(',—', complemento)
    if complemento:
        principal += f', {complemento}'
    endereco = f"{principal} — {_sem(',()—', bairro)}, {_sem(',()—', cidade)}"
    return f'{endereco} ({referencia})' if referencia else endereco


def linhas_do_endereco(endereco):
    """O endereço em até 3 linhas para o cartão. Texto livre (contas antigas) vai inteiro na primeira."""
    achado = _FORMATO.match(endereco)
    if not achado:
        return {'principal': endereco, 'local': '', 'referencia': ''}
    return {
        'principal': achado['principal'],
        'local': f"{achado['bairro']} · {achado['cidade']}",
        'referencia': achado['referencia'] or '',
    }


def _normalizar(texto):
    sem_acento = ''.join(c for c in unicodedata.normalize('NFD', texto) if not unicodedata.combining(c))
    return ' '.join(sem_acento.lower().split())


def outra_cidade(cidade):
    """True se a cidade não é a da loja (sem diferenciar acento nem maiúscula)."""
    return _normalizar(cidade) != _normalizar(settings.LOJA['cidade'])


def fora_da_cidade(endereco):
    """True se o endereço está no formato acima e a cidade não é a da loja.

    Endereço antigo, em texto livre, não diz a cidade: nesse caso não há aviso."""
    achado = _FORMATO.match(endereco)
    return bool(achado) and outra_cidade(achado['cidade'])
