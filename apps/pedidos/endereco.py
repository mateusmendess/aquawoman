"""Endereço de entrega digitado em campos separados e gravado num texto só.

Formato: "Rua, Número — Bairro, Cidade (Referência)". Os sinais que separam as partes são tirados
do que o cliente digita, para a cidade poder ser lida de volta (o pedido não tem coluna de cidade).
"""
import re
import unicodedata

from django.conf import settings

_FORMATO = re.compile(r'^[^—]+, [^,—]+ — [^,()—]+, (?P<cidade>[^,()—]+)(?: \(.*\))?$')


def _sem(sinais, texto):
    return ' '.join(re.sub(f'[{sinais}]', ' ', texto).split())


def montar_endereco(rua, numero, bairro, cidade, referencia=''):
    rua = _sem('—', rua)
    numero = _sem(',—', numero)
    endereco = f"{rua}, {numero} — {_sem(',()—', bairro)}, {_sem(',()—', cidade)}"
    return f'{endereco} ({referencia})' if referencia else endereco


def _normalizar(texto):
    sem_acento = ''.join(c for c in unicodedata.normalize('NFD', texto) if not unicodedata.combining(c))
    return ' '.join(sem_acento.lower().split())


def fora_da_cidade(endereco):
    """True se o endereço está no formato acima e a cidade não é a da loja.

    Endereço antigo, em texto livre, não diz a cidade: nesse caso não há aviso."""
    achado = _FORMATO.match(endereco)
    return bool(achado) and _normalizar(achado['cidade']) != _normalizar(settings.LOJA['cidade'])
