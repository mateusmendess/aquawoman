"""Conversa com o Google Maps (pedido R3c): sugestões, detalhes do lugar e "que endereço é este ponto".

Uma função por chamada; os testes trocam `urllib.request.urlopen` por respostas falsas. A chave usada aqui é a do
SERVIDOR (settings.GOOGLE_MAPS_CHAVE_SERVIDOR): nunca vai para o HTML, o JavaScript, o log ou uma mensagem de erro.
Nada do que o Google responde é guardado em cache nem reaproveitado entre clientes.
"""
import json
import math
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

ESPERA = 5  # segundos
RAIO_DA_PREFERENCIA = 20000.0  # metros em volta da loja: as sugestões de perto aparecem primeiro
MAXIMO_DE_SUGESTOES = 5
LIMITES_DO_TEXTO = {'rua': 120, 'bairro': 80, 'cidade': 60}  # os mesmos dos campos do checkout
# O Google usa estes textos no lugar do nome quando a rua não tem nome no mapa.
RUA_SEM_NOME = {'unnamed road', 'rua sem nome', 'estrada sem nome', 'via sem nome'}


class ErroGoogle(Exception):
    """Falha na chamada. Leva só o tipo do erro e o código HTTP: nada do que foi buscado, nem a chave."""

    def __init__(self, tipo, http=None):
        super().__init__(tipo)
        self.tipo = tipo
        self.http = http


def _chamar(url, cabecalhos=None, corpo=None):
    if not settings.GOOGLE_MAPS_CHAVE_SERVIDOR:
        raise ErroGoogle('SemChave')
    dados = json.dumps(corpo).encode() if corpo is not None else None
    pedido = urllib.request.Request(url, data=dados, headers=cabecalhos or {})
    # "from None": o erro original pode trazer a URL, com a chave e as coordenadas dentro.
    try:
        with urllib.request.urlopen(pedido, timeout=ESPERA) as resposta:
            conteudo = json.loads(resposta.read())
    except urllib.error.HTTPError as erro:
        raise ErroGoogle('HTTPError', erro.code) from None
    except Exception as erro:  # rede, tempo esgotado ou resposta estranha
        raise ErroGoogle(type(erro).__name__) from None
    if not isinstance(conteudo, dict):
        raise ErroGoogle('RespostaInvalida')
    return conteudo


def _chamar_places(caminho, campos, corpo=None):
    # FieldMask: o Google cobra pelos campos pedidos, então pedimos só os que usamos.
    return _chamar(f'https://places.googleapis.com/v1/{caminho}', {
        'Content-Type': 'application/json',
        'X-Goog-Api-Key': settings.GOOGLE_MAPS_CHAVE_SERVIDOR,
        'X-Goog-FieldMask': campos,
    }, corpo)


def _ler(funcao, conteudo):
    """Lê a resposta do Google; formato inesperado vira ErroGoogle em vez de erro 500."""
    try:
        return funcao(conteudo)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        raise ErroGoogle('RespostaInvalida') from None


def _endereco(resultados, tipos, nome):
    """{rua, bairro, cidade} a partir de listas de componentes; cada campo vem do primeiro resultado que o tiver."""
    def achar(*procurados):
        for componentes in resultados:
            for procurado in procurados:
                for componente in componentes:
                    texto = ' '.join(str(componente.get(nome) or '').split())
                    if procurado in componente.get(tipos, []) and texto:
                        return texto
        return ''

    rua = achar('route')
    achado = {
        'rua': '' if rua.lower() in RUA_SEM_NOME else rua,
        'bairro': achar('sublocality_level_1', 'sublocality', 'neighborhood'),
        # No Brasil o município é o administrative_area_level_2; "locality" às vezes é só um distrito.
        'cidade': achar('administrative_area_level_2', 'locality'),
    }
    return {campo: texto[:LIMITES_DO_TEXTO[campo]] for campo, texto in achado.items()}


def sugestoes(texto, sessao):
    """Places API (New), Autocomplete. `sessao` é o token que junta a busca e o detalhe numa cobrança só."""
    conteudo = _chamar_places(
        'places:autocomplete',
        'suggestions.placePrediction.placeId,suggestions.placePrediction.structuredFormat',
        {
            'input': texto,
            'sessionToken': sessao,
            'languageCode': 'pt-BR',
            'includedRegionCodes': ['br'],
            'locationBias': {'circle': {
                'center': {'latitude': settings.LOJA['latitude'], 'longitude': settings.LOJA['longitude']},
                'radius': RAIO_DA_PREFERENCIA,
            }},
        },
    )

    def ler(conteudo):
        lista = []
        for sugestao in conteudo.get('suggestions', []):
            lugar = sugestao.get('placePrediction')
            if lugar:
                formato = lugar['structuredFormat']
                lista.append({
                    'id': str(lugar['placeId']),
                    'principal': str(formato['mainText']['text']),
                    'secundario': str(formato.get('secondaryText', {}).get('text', '')),
                })
        return lista[:MAXIMO_DE_SUGESTOES]
    return _ler(ler, conteudo)


def lugar(id_do_lugar, sessao):
    """Place Details (New), só `location` e `addressComponents` (cobrança "Essentials")."""
    parametros = urllib.parse.urlencode({'sessionToken': sessao, 'languageCode': 'pt-BR'})
    conteudo = _chamar_places(
        f"places/{urllib.parse.quote(id_do_lugar, safe='')}?{parametros}", 'location,addressComponents'
    )

    def ler(conteudo):
        lat, lng = float(conteudo['location']['latitude']), float(conteudo['location']['longitude'])
        if not (math.isfinite(lat) and math.isfinite(lng)):
            raise ValueError
        return {'lat': lat, 'lng': lng, **_endereco([conteudo.get('addressComponents', [])], 'types', 'longText')}
    return _ler(ler, conteudo)


def endereco_do_ponto(latitude, longitude):
    """Geocoding API (reverse): ponto -> {rua, bairro, cidade}; campos vazios se o Google não souber."""
    parametros = {
        'latlng': f'{latitude},{longitude}', 'language': 'pt-BR', 'key': settings.GOOGLE_MAPS_CHAVE_SERVIDOR,
    }
    # Primeiro só ruas; se não houver nenhuma ali, qualquer resultado (serve para saber o bairro e a cidade).
    for extra in ({'result_type': 'street_address|route'}, {}):
        url = 'https://maps.googleapis.com/maps/api/geocode/json?' + urllib.parse.urlencode({**parametros, **extra})
        conteudo = _chamar(url)
        situacao = conteudo.get('status')
        if situacao == 'OK':
            return _ler(
                lambda c: _endereco([r['address_components'] for r in c['results']], 'types', 'long_name'), conteudo
            )
        if situacao != 'ZERO_RESULTS':  # chave recusada, cota estourada...: esta API responde 200 com o erro dentro
            raise ErroGoogle('StatusDoGoogle', 200)
    return {'rua': '', 'bairro': '', 'cidade': ''}
