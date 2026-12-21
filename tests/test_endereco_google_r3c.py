"""Endereço com o Google Maps: rotas, modo sem mapa, cidade, complemento e Editar dados (pedido R3c).

Nenhum teste acessa a internet: a fixture `google` troca o `urlopen` do módulo por respostas falsas.
Chaves, ids e endereços daqui são inventados.
"""
import io
import json
import re
import urllib.error
import uuid
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.pedidos import google_maps, views
from apps.pedidos.endereco import fora_da_cidade, linhas_do_endereco, montar_endereco
from apps.pedidos.models import Pedido
from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]

RAIZ = Path(__file__).resolve().parent.parent
CHAVE_NAVEGADOR = "chave-falsa-do-navegador-123"
CHAVE_SERVIDOR = "chave-falsa-do-servidor-456"
SESSAO = str(uuid.UUID(int=7, version=4))
SALVO = "Rua Salva, 10 — Centro, Parauapebas"
PONTO = (Decimal("-6.100000"), Decimal("-49.900000"))
SEM_MAPA = {"erro": "A busca e o mapa estão indisponíveis agora.", "sem_mapa": True}


# --- apoio -----------------------------------------------------------------------------------

def _componentes(rua="Rua das Flores", bairro="Centro", cidade="Parauapebas", nome="long_name", **extra):
    partes = [("route", rua), ("sublocality_level_1", bairro), ("administrative_area_level_2", cidade)]
    return [{nome: texto, "types": [tipo, "political"], **extra} for tipo, texto in partes if texto]


def _geocoding(*args, **kwargs):
    return {"status": "OK", "results": [{"address_components": _componentes(*args, **kwargs), "place_id": "segredo"}]}


SUGESTOES = {"suggestions": [
    {"placePrediction": {
        "placeId": f"lugar-{n}", "place": "segredo", "text": {"text": "segredo"},
        "structuredFormat": {"mainText": {"text": f"Rua das Flores, {n}"}, "secondaryText": {"text": "Centro"}},
    }} for n in range(1, 8)
]}
LUGAR = {
    "location": {"latitude": -6.07, "longitude": -49.87}, "id": "segredo",
    "addressComponents": _componentes(nome="longText", shortText="segredo"),
}


@pytest.fixture
def google_ligado(settings):
    settings.GOOGLE_MAPS_CHAVE_NAVEGADOR = CHAVE_NAVEGADOR
    settings.GOOGLE_MAPS_CHAVE_SERVIDOR = CHAVE_SERVIDOR


@pytest.fixture
def google(monkeypatch, google_ligado):
    """Dublê do Google: responde pela URL, guarda as chamadas e pode falhar."""
    class Duble:
        erro = None
        ponto = [_geocoding()]

        def __init__(self):
            self.chamadas = []

        def __call__(self, pedido, timeout=None):
            self.chamadas.append((pedido, timeout))
            if self.erro is not None:
                if isinstance(self.erro, Exception):
                    raise self.erro
                return io.BytesIO(self.erro)
            url = pedido.full_url
            if ":autocomplete" in url:
                corpo = SUGESTOES
            elif "/v1/places/" in url:
                corpo = LUGAR
            else:
                corpo = self.ponto[min(len(self.chamadas), len(self.ponto)) - 1]
            return io.BytesIO(json.dumps(corpo).encode())

    duble = Duble()
    monkeypatch.setattr(google_maps.urllib.request, "urlopen", duble)
    return duble


def _entrar(client, cliente):
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao.save()


def _cliente(numero, **extra):
    dados = {"endereco": SALVO, "latitude": PONTO[0], "longitude": PONTO[1], **extra}
    return Cliente.objects.create(
        nome=f"Pessoa {numero}", email=f"pessoa{numero}@exemplo.test", telefone="00000000000",
        senha_hash="hash-ficticio", **dados,
    )


@pytest.fixture
def cliente(client):
    cliente = _cliente(1)
    _entrar(client, cliente)
    return cliente


@pytest.fixture
def no_carrinho(client):
    def encher():
        categoria, _ = Categoria.objects.get_or_create(nome="Categoria 1", slug="categoria-1")
        produto, _ = Produto.objects.get_or_create(
            slug="produto-1", defaults={"nome": "Produto 1", "preco": Decimal("10"), "estoque": 9, "categoria": categoria}
        )
        sessao = client.session
        sessao["carrinho"] = {str(produto.id): {"quantidade": 1}}
        sessao.save()
    return encher


@pytest.fixture
def comprar(client, cliente, no_carrinho):
    def enviar(**extra):
        no_carrinho()
        return client.post("/checkout/", {
            "nome": "Pessoa 1", "telefone": "00000000000", "recebimento": "entrega", "rua": "Rua das Flores",
            "numero": "120", "bairro": "Centro", "cidade": "Parauapebas", "pagamento": "dinheiro", **extra,
        })
    return enviar


ROTAS = {
    "/endereco/sugestoes/": ({"q": "Rua das Flores", "sessao": SESSAO}, 60),
    "/endereco/lugar/": ({"id": "lugar-1", "sessao": SESSAO}, 20),
    "/endereco/ponto/": ({"lat": "-6.07", "lng": "-49.87"}, 40),
}
cada_rota = pytest.mark.parametrize("rota", ROTAS)


# --- as três rotas: quem entra, limite, parâmetros e falhas ----------------------------------------

@cada_rota
def test_sem_login_401_em_json_sem_chamar_o_google(client, google, rota):
    resposta = client.get(rota, ROTAS[rota][0])
    assert resposta.status_code == 401 and resposta.json()["erro"]
    assert google.chamadas == []


@cada_rota
def test_so_get_e_sem_cache(client, cliente, google, rota):
    assert client.post(rota, ROTAS[rota][0]).status_code == 405
    assert google.chamadas == []
    assert "no-store" in client.get(rota, ROTAS[rota][0])["Cache-Control"]


@cada_rota
def test_limite_por_sessao_em_10_minutos(client, cliente, google, monkeypatch, rota):
    dados, limite = ROTAS[rota]
    agora = [1000.0]
    monkeypatch.setattr(views.time, "time", lambda: agora[0])
    assert {client.get(rota, dados).status_code for _ in range(limite)} == {200}
    resposta = client.get(rota, dados)
    assert resposta.status_code == 429 and resposta.json()["erro"]
    assert len(google.chamadas) == limite
    # O limite é de cada rota: estourar uma não trava as outras.
    outra = next(r for r in ROTAS if r != rota)
    assert client.get(outra, ROTAS[outra][0]).status_code == 200
    agora[0] += 599
    assert client.get(rota, dados).status_code == 429
    agora[0] += 2
    assert client.get(rota, dados).status_code == 200


@pytest.mark.parametrize("rota, dados", [
    ("/endereco/sugestoes/", {"q": "ab", "sessao": SESSAO}),
    ("/endereco/sugestoes/", {"q": "  a \x00 ", "sessao": SESSAO}),
    ("/endereco/sugestoes/", {"q": "x" * 201, "sessao": SESSAO}),
    ("/endereco/sugestoes/", {"q": "Rua das Flores"}),
    ("/endereco/sugestoes/", {"q": "Rua das Flores", "sessao": "nao-e-uuid"}),
    ("/endereco/lugar/", {"id": "", "sessao": SESSAO}),
    ("/endereco/lugar/", {"id": "lugar/../../outro?x=1", "sessao": SESSAO}),
    ("/endereco/lugar/", {"id": "x" * 301, "sessao": SESSAO}),
    ("/endereco/lugar/", {"id": "lugar-1"}),
    ("/endereco/ponto/", {}),
    ("/endereco/ponto/", {"lat": "nan", "lng": "nan"}),
    ("/endereco/ponto/", {"lat": "-6.07", "lng": "inf"}),
    ("/endereco/ponto/", {"lat": "-35", "lng": "-49.87"}),
    ("/endereco/ponto/", {"lat": "-6.07", "lng": "-27"}),
    ("/endereco/ponto/", {"lat": "-6.07&x=1", "lng": "-49.87"}),
])
def test_parametro_invalido_400_sem_chamar_o_google(client, cliente, google, rota, dados):
    resposta = client.get(rota, dados)
    assert resposta.status_code == 400 and resposta.json()["erro"]
    assert google.chamadas == []


@cada_rota
def test_sem_chave_503_com_sem_mapa(client, cliente, google, settings, rota):
    settings.GOOGLE_MAPS_CHAVE_SERVIDOR = ""
    resposta = client.get(rota, ROTAS[rota][0])
    assert (resposta.status_code, resposta.json()) == (503, SEM_MAPA)
    assert google.chamadas == []


SEGREDO = f"segredo {CHAVE_SERVIDOR} Particular"


@cada_rota
@pytest.mark.parametrize("erro, no_log", [
    (urllib.error.URLError(SEGREDO), "URLError"), (TimeoutError(SEGREDO), "TimeoutError"),
    (urllib.error.HTTPError(f"https://x/?key={CHAVE_SERVIDOR}", 429, SEGREDO, {}, None), "HTTP 429"),
    (RuntimeError(SEGREDO), "RuntimeError"), (b"<html>segredo</html>", "JSONDecodeError"),
    (b'["segredo"]', "RespostaInvalida"),
], ids=["rede", "tempo", "cota", "outro", "nao_json", "json_estranho"])
def test_falha_do_google_vira_503_e_o_log_nao_conta_nada(client, cliente, google, caplog, rota, erro, no_log):
    google.erro = erro
    dados = {
        "/endereco/sugestoes/": {"q": "Rua Muito Particular, 77", "sessao": SESSAO},
        "/endereco/lugar/": {"id": "lugar-Particular", "sessao": SESSAO},
        "/endereco/ponto/": {"lat": "-6.071234", "lng": "-49.875678"},
    }[rota]
    resposta = client.get(rota, dados)
    assert (resposta.status_code, resposta.json()) == (503, SEM_MAPA)
    assert no_log in caplog.text
    registros = caplog.text + "".join(str(r.exc_info) + str(r.args) for r in caplog.records)
    for proibido in ("segredo", "Particular", "071234", "875678", CHAVE_SERVIDOR, SESSAO):
        assert proibido not in registros, proibido


@pytest.mark.parametrize("corpo", [
    {"status": "REQUEST_DENIED", "error_message": SEGREDO, "results": []}, {"status": "OVER_QUERY_LIMIT"}, {},
    {"status": "OK", "results": [{"nada": 1}]},
], ids=["negado", "cota", "vazio", "formato"])
def test_geocoding_com_erro_dentro_do_200_tambem_e_falha(client, cliente, google, caplog, corpo):
    google.ponto = [corpo]
    assert client.get("/endereco/ponto/", ROTAS["/endereco/ponto/"][0]).status_code == 503
    assert len(google.chamadas) == 1 and "segredo" not in caplog.text


# --- o que é pedido ao Google e o que volta -----------------------------------------------------------

def test_sugestoes_pede_do_jeito_certo_e_devolve_so_os_campos_combinados(client, cliente, google, settings):
    lista = client.get("/endereco/sugestoes/", ROTAS["/endereco/sugestoes/"][0]).json()
    assert len(lista) == 5
    assert lista[0] == {"id": "lugar-1", "principal": "Rua das Flores, 1", "secundario": "Centro"}
    pedido, espera = google.chamadas[0]
    corpo = json.loads(pedido.data)
    assert pedido.full_url == "https://places.googleapis.com/v1/places:autocomplete" and espera == 5
    assert (corpo["input"], corpo["sessionToken"], corpo["includedRegionCodes"]) == ("Rua das Flores", SESSAO, ["br"])
    circulo = corpo["locationBias"]["circle"]
    assert circulo["center"] == {"latitude": settings.LOJA["latitude"], "longitude": settings.LOJA["longitude"]}
    assert circulo["radius"] == 20000
    assert pedido.get_header("X-goog-api-key") == CHAVE_SERVIDOR


def test_sugestoes_sem_resultado_e_lista_vazia(client, cliente, google):
    google.erro = b"{}"
    assert client.get("/endereco/sugestoes/", ROTAS["/endereco/sugestoes/"][0]).json() == []


def test_lugar_pede_so_dois_campos_na_mesma_sessao(client, cliente, google):
    resposta = client.get("/endereco/lugar/", ROTAS["/endereco/lugar/"][0]).json()
    assert resposta == {"lat": -6.07, "lng": -49.87, "rua": "Rua das Flores", "bairro": "Centro", "cidade": "Parauapebas"}
    pedido, _ = google.chamadas[0]
    url = urlparse(pedido.full_url)
    assert (url.netloc, url.path) == ("places.googleapis.com", "/v1/places/lugar-1")
    assert parse_qs(url.query)["sessionToken"] == [SESSAO]
    assert pedido.get_header("X-goog-fieldmask") == "location,addressComponents"  # é o que mantém o preço "Essentials"


def test_ponto_pede_a_rua_e_devolve_so_os_campos_combinados(client, cliente, google):
    resposta = client.get("/endereco/ponto/", ROTAS["/endereco/ponto/"][0]).json()
    assert resposta == {"rua": "Rua das Flores", "bairro": "Centro", "cidade": "Parauapebas", "fora_da_area": False}
    consulta = parse_qs(urlparse(google.chamadas[0][0].full_url).query)
    assert consulta["result_type"] == ["street_address|route"] and consulta["language"] == ["pt-BR"]
    assert consulta["latlng"] == ["-6.070000,-49.870000"]


def test_ponto_sem_rua_tenta_de_novo_sem_o_tipo_e_depois_devolve_vazio(client, cliente, google):
    vazio = {"status": "ZERO_RESULTS", "results": []}
    google.ponto = [vazio, _geocoding(rua="")]
    dados = ROTAS["/endereco/ponto/"][0]
    assert client.get("/endereco/ponto/", dados).json()["bairro"] == "Centro"
    assert "result_type" not in google.chamadas[1][0].full_url
    google.chamadas.clear()
    google.ponto = [vazio]
    assert client.get("/endereco/ponto/", dados).json() == {
        "rua": "", "bairro": "", "cidade": "", "fora_da_area": False,
    }


def test_rua_sem_nome_do_google_vira_vazio(client, cliente, google):
    google.ponto = [_geocoding(rua="Unnamed Road")]
    assert client.get("/endereco/ponto/", ROTAS["/endereco/ponto/"][0]).json()["rua"] == ""


@pytest.mark.parametrize("cidade, so_na_cidade, fora", [
    ("Outra Cidade", True, True), ("Outra Cidade", False, False), ("PARAUÁPEBAS", True, False), ("", True, False),
])
def test_fora_da_area_compara_a_cidade_e_respeita_o_interruptor(
    client, cliente, google, settings, cidade, so_na_cidade, fora
):
    settings.LOJA = {**settings.LOJA, "entrega_so_na_cidade": so_na_cidade}
    google.ponto = [_geocoding(cidade=cidade)]
    assert client.get("/endereco/ponto/", ROTAS["/endereco/ponto/"][0]).json()["fora_da_area"] is fora


# --- chaves e Referer ------------------------------------------------------------------------------------

@pytest.mark.parametrize("tela", ["/checkout/", "/checkout/?trocar=1", "/editar-conta/"])
def test_so_a_chave_do_navegador_vai_para_a_tela_e_num_atributo_data(client, cliente, google_ligado, no_carrinho, tela):
    no_carrinho()
    html = client.get(tela).content.decode()
    assert CHAVE_SERVIDOR not in html
    assert html.count(CHAVE_NAVEGADOR) == 1 and f'data-chave="{CHAVE_NAVEGADOR}"' in html


@pytest.mark.parametrize("falta", ["GOOGLE_MAPS_CHAVE_NAVEGADOR", "GOOGLE_MAPS_CHAVE_SERVIDOR"])
def test_faltando_uma_das_chaves_a_tela_nasce_sem_mapa(client, cliente, google_ligado, settings, falta):
    setattr(settings, falta, "")
    html = client.get("/editar-conta/").content.decode()
    assert 'data-chave=""' in html and "chave-falsa" not in html


@cada_rota
def test_a_chave_do_servidor_nunca_aparece_na_resposta(client, cliente, google, rota):
    for erro in (None, RuntimeError(SEGREDO)):
        google.erro = erro
        assert CHAVE_SERVIDOR not in client.get(rota, ROTAS[rota][0]).content.decode()


def test_referer_manda_so_o_dominio_para_fora(client):
    assert client.get("/")["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_nominatim_e_geocodificar_sairam(client, cliente):
    assert client.get("/geocodificar/", {"q": "Rua das Flores"}).status_code == 404
    fontes = [*(RAIZ / "apps").rglob("*.py"), *(RAIZ / "templates").rglob("*.html"), *(RAIZ / "static/js").glob("*.js")]
    for arquivo in fontes:
        texto = arquivo.read_text(encoding="utf-8").lower()
        assert "nominatim" not in texto and "geocodificar" not in texto, arquivo.name


# --- texto do endereço -------------------------------------------------------------------------------------

@pytest.mark.parametrize("numero, complemento, referencia, esperado", [
    ("120", "", "", "Rua das Flores, 120 — Centro, Parauapebas"),
    ("120", "Apto 3", "", "Rua das Flores, 120, Apto 3 — Centro, Parauapebas"),
    ("s/n", "Bloco B, apto 3 — fundos", "perto da praça", "Rua das Flores, s/n, Bloco B apto 3 fundos — Centro, Parauapebas (perto da praça)"),
])
def test_montar_com_e_sem_complemento(numero, complemento, referencia, esperado):
    texto = montar_endereco("Rua das Flores", numero, "Centro", "Parauapebas", referencia, complemento)
    assert texto == esperado
    assert not fora_da_cidade(texto)


@pytest.mark.parametrize("cidade, fora", [("Parauapebas", False), ("Outra Cidade", True)])
@pytest.mark.parametrize("comeco", ["Rua A, 1", "Rua A, quadra 5, 1", "Rua A, 1, Apto 3"], ids=["antigo", "virgula", "novo"])
@pytest.mark.parametrize("fim", ["", " (casa (azul), fundos)"])
def test_a_cidade_e_lida_do_formato_antigo_e_do_novo(comeco, fim, cidade, fora):
    assert fora_da_cidade(f"{comeco} — Centro, {cidade}{fim}") is fora


def test_linhas_do_endereco():
    assert linhas_do_endereco("Rua A, 1, Apto 3 — Centro, Parauapebas (portão azul)") == {
        "principal": "Rua A, 1, Apto 3", "local": "Centro · Parauapebas", "referencia": "portão azul",
    }
    assert linhas_do_endereco("texto livre antigo") == {"principal": "texto livre antigo", "local": "", "referencia": ""}


# --- checkout ------------------------------------------------------------------------------------------------

def test_pedido_com_ponto_e_complemento(comprar, cliente):
    comprar(complemento="Apto 3", salvar_endereco="1", latitude="-6.07", longitude="-49.87")
    pedido = Pedido.objects.get()
    esperado = ("Rua das Flores, 120, Apto 3 — Centro, Parauapebas", Decimal("-6.070000"), Decimal("-49.870000"))
    assert (pedido.endereco, pedido.latitude, pedido.longitude) == esperado
    cliente.refresh_from_db()
    assert (cliente.endereco, cliente.latitude, cliente.longitude) == esperado


def test_modo_sem_mapa_o_pedido_e_aceito_so_com_o_texto(comprar):
    assert comprar(numero="s/n", latitude="", longitude="").status_code == 302
    pedido = Pedido.objects.get()
    assert (pedido.endereco, pedido.latitude, pedido.longitude) == ("Rua das Flores, s/n — Centro, Parauapebas", None, None)


def test_endereco_novo_de_outra_cidade_e_recusado(comprar):
    resposta = comprar(cidade="Outra Cidade", latitude="-6.07", longitude="-49.87")
    assert resposta.context["erros"] == {"cidade": "Ainda não entregamos neste local. Entregamos só em Parauapebas."}
    assert Pedido.objects.count() == 0


def test_endereco_salvo_de_outra_cidade_e_recusado(comprar, cliente):
    Cliente.objects.filter(pk=cliente.pk).update(endereco="Rua A, 1 — Centro, Outra Cidade")
    resposta = comprar(usar_endereco_salvo="1")
    assert list(resposta.context["erros"]) == ["endereco"] and Pedido.objects.count() == 0
    assert 'href="#campo-endereco"' in resposta.content.decode()
    comprar(usar_endereco_salvo="1", recebimento="retirada")
    assert Pedido.objects.get().endereco == "Retirada na loja"


@pytest.mark.parametrize("extra", [{"cidade": "Outra Cidade"}, {"usar_endereco_salvo": "1"}], ids=["novo", "salvo"])
def test_com_o_interruptor_desligado_a_outra_cidade_e_aceita(comprar, cliente, settings, extra):
    settings.LOJA = {**settings.LOJA, "entrega_so_na_cidade": False}
    Cliente.objects.filter(pk=cliente.pk).update(endereco="Rua A, 1 — Centro, Outra Cidade")
    comprar(**extra)
    assert "Outra Cidade" in Pedido.objects.get().endereco


@pytest.mark.parametrize("ligado", [True, False])
def test_a_cidade_so_fica_travada_com_o_interruptor_ligado(client, cliente, settings, ligado):
    settings.LOJA = {**settings.LOJA, "entrega_so_na_cidade": ligado}
    html = client.get("/editar-conta/").content.decode()
    campo = re.search(r'<input[^>]*id="campo-cidade"[^>]*>', html).group(0)
    assert ("readonly" in campo) is ligado and 'value="Parauapebas"' in campo


# --- Editar dados ----------------------------------------------------------------------------------------------

def _editar(client, **extra):
    return client.post("/editar-conta/", {"nome": "Pessoa 1", "telefone": "00000000000", "cidade": "Parauapebas", **extra})


def _da_conta(cliente):
    cliente.refresh_from_db()
    return cliente.endereco, cliente.latitude, cliente.longitude


def test_remover_apaga_o_texto_e_o_ponto(client, cliente):
    assert _editar(client, remover_endereco="1").status_code == 302
    assert _da_conta(cliente) == ("", None, None)


NOVO = {"rua": "Rua das Flores", "numero": "120", "bairro": "Centro"}


@pytest.mark.parametrize("ponto, gravado", [
    ({"latitude": "-6.07", "longitude": "-49.87"}, (Decimal("-6.070000"), Decimal("-49.870000"))),
    ({}, (None, None)),
], ids=["com_ponto", "sem_mapa_apaga_o_antigo"])
def test_alterar_troca_o_texto_e_o_ponto_juntos(client, cliente, ponto, gravado):
    _editar(client, **NOVO, complemento="Apto 3", **ponto)
    assert _da_conta(cliente) == ("Rua das Flores, 120, Apto 3 — Centro, Parauapebas", *gravado)


def test_sem_mexer_no_endereco_ele_continua(client, cliente):
    _editar(client, nome="Outro Nome", latitude="-1", longitude="-40")
    assert _da_conta(cliente) == (SALVO, *PONTO)
    assert cliente.nome == "Outro Nome"


@pytest.mark.parametrize("extra, campo", [
    ({"numero": ""}, "numero"), ({"cidade": "Outra Cidade"}, "cidade"), ({"latitude": "abc"}, "ponto"),
    ({"complemento": "x" * 61}, "complemento"),
])
def test_endereco_com_erro_nao_grava_nada_e_volta_preenchido(client, cliente, extra, campo):
    resposta = _editar(client, **{"nome": "Outro Nome", **NOVO, **extra})
    assert list(resposta.context["erros"]) == [campo]
    html = resposta.content.decode()
    assert 'value="Rua das Flores"' in html and 'data-escolha="novo"' in html
    assert _da_conta(cliente) == (SALVO, *PONTO) and cliente.nome == "Pessoa 1"


def test_ninguem_ve_nem_muda_o_endereco_de_outro_cliente(client, cliente, no_carrinho):
    outro = _cliente(2, endereco="Rua Secreta, 9 — Centro, Parauapebas", latitude=Decimal("-6.222222"))
    no_carrinho()
    for tela in ("/checkout/", "/editar-conta/"):
        html = client.get(tela).content.decode()
        assert "Rua Salva, 10" in html and "Secreta" not in html and "6.222222" not in html, tela
    _editar(client, remover_endereco="1", cliente_id=outro.id, id=outro.id)
    assert _da_conta(outro)[0] == "Rua Secreta, 9 — Centro, Parauapebas"


def test_editar_dados_so_com_login(client):
    assert client.get("/editar-conta/")["Location"] == "/login/"


# --- o componente ------------------------------------------------------------------------------------------------

def test_componente_acessivel_e_sem_style(client, cliente):
    fonte = (RAIZ / "templates/partials/endereco.html").read_text(encoding="utf-8")
    assert "style=" not in fonte
    html = client.get("/editar-conta/").content.decode()
    campo = re.search(r'<input[^>]*id="end-busca"[^>]*>', html).group(0)
    for atributo in ('role="combobox"', 'aria-expanded="false"', 'aria-controls="end-lista"'):
        assert atributo in campo
    assert 'id="end-lista" role="listbox"' in html and 'aria-live="polite"' in html
    assert re.search(r'<svg class="end-pino"[^>]*aria-hidden="true"', html)
    assert 'alt="Google Maps"' in html  # atribuição das sugestões


def test_js_do_mapa_so_carrega_o_mapa_e_nao_escreve_html():
    js = (RAIZ / "static/js/endereco.js").read_text(encoding="utf-8")
    assert "loading: 'async'" in js and "importLibrary('maps')" in js
    for proibido in ("importLibrary('places')", "importLibrary('marker')", "mapId", "innerHTML", ".style", "CHAVE_SERVIDOR"):
        assert proibido not in js, proibido


def test_nenhuma_chave_do_google_no_repositorio():
    pastas = ("apps", "core", "templates", "static/js", "tests")
    fontes = [p for pasta in pastas for p in (RAIZ / pasta).rglob("*") if p.suffix in (".py", ".html", ".js")]
    for arquivo in [*fontes, RAIZ / ".env.example"]:
        assert not re.search(r"AIza[0-9A-Za-z_-]{20}", arquivo.read_text(encoding="utf-8")), arquivo.name
