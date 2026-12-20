"""Carrinho novo, mapa de entrega, /geocodificar/ endurecida e Leaflet hospedado (pedido R3b)."""
import base64
import hashlib
import io
import json
import re
import urllib.error
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import resend
from django.urls import Resolver404, resolve

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.pedidos import views
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]

RAIZ = Path(__file__).resolve().parent.parent
SALVO = "Rua Salva, 10 — Centro, Parauapebas"
NOVO = "Rua Nova, 5 — Centro, Parauapebas"
ERRO_PONTO = "O ponto marcado no mapa não é válido. Marque de novo ou remova o ponto."
PONTO_DA_CONTA = (Decimal("-6.100000"), Decimal("-49.900000"))
PONTO_ENVIADO = {"latitude": "-6.070000", "longitude": "-49.870000"}


# --- apoio -----------------------------------------------------------------------------------

@pytest.fixture
def categoria():
    return Categoria.objects.create(nome="Categoria 1", slug="categoria-1")


def _produto(categoria, numero=1, estoque=10, preco="10.00"):
    return Produto.objects.create(
        nome=f"Produto {numero}", slug=f"produto-{numero}", preco=Decimal(preco), estoque=estoque, categoria=categoria
    )


@pytest.fixture
def produto(categoria):
    return _produto(categoria)


@pytest.fixture
def cliente(client):
    cliente = Cliente.objects.create(
        nome="Pessoa 1", email="pessoa1@exemplo.test", telefone="00000000000", senha_hash="hash-ficticio",
        endereco=SALVO, latitude=PONTO_DA_CONTA[0], longitude=PONTO_DA_CONTA[1],
    )
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao.save()
    return cliente


def _carrinho(client, **quantidades_por_produto):
    sessao = client.session
    sessao["carrinho"] = {pk.lstrip("p"): {"quantidade": qtd} for pk, qtd in quantidades_por_produto.items()}
    sessao.save()


@pytest.fixture
def comprar(client, cliente, produto):
    def enviar(**extra):
        _carrinho(client, **{f"p{produto.id}": 2})
        dados = {
            "nome": "Pessoa 1", "telefone": "00000000000", "recebimento": "entrega", "rua": "Rua Nova",
            "numero": "5", "bairro": "Centro", "cidade": "Parauapebas", "pagamento": "dinheiro", **extra,
        }
        return client.post("/checkout/", dados)
    return enviar


# --- carrinho ----------------------------------------------------------------------------------

def test_carrinho_mostra_itens_totais_e_soma_de_quantidades(client, categoria):
    um, dois = _produto(categoria, 1, preco="10.00"), _produto(categoria, 2, preco="2.50")
    _carrinho(client, **{f"p{um.id}": 2, f"p{dois.id}": 3})
    html = client.get("/carrinho/").content.decode()
    assert "Seu carrinho" in html
    assert "Produto 1" in html and "R$ 10,00 cada" in html and "R$ 2,50 cada" in html
    assert "Produtos (5 itens)" in html
    assert "Entrega em Parauapebas" in html and "R$ 27,50" in html
    assert 'class="barra-carrinho"' in html and "Continuar comprando" in html


def test_um_item_so_no_singular(client, produto):
    _carrinho(client, **{f"p{produto.id}": 1})
    assert "Produtos (1 item)" in client.get("/carrinho/").content.decode()


@pytest.mark.parametrize("estoque, aviso", [
    (1, "última unidade"), (2, "últimas 2 unidades"), (5, "últimas 5 unidades"), (6, None),
])
def test_ultimas_unidades_so_ate_cinco(client, categoria, estoque, aviso):
    produto = _produto(categoria, estoque=estoque)
    _carrinho(client, **{f"p{produto.id}": 1})
    html = client.get("/carrinho/").content.decode()
    if aviso:
        assert aviso in html
    else:
        assert "últimas" not in html and "última unidade" not in html


@pytest.mark.parametrize("quantidade, desabilitado", [(2, False), (3, True)])
def test_mais_fica_desabilitado_no_estoque_maximo(client, categoria, quantidade, desabilitado):
    produto = _produto(categoria, estoque=3)
    _carrinho(client, **{f"p{produto.id}": quantidade})
    html = client.get("/carrinho/").content.decode()
    mais = re.search(rf'<button type="button" id="mais-{produto.id}".*?>\+</button>', html, re.S).group(0)
    assert ("disabled" in mais) is desabilitado
    assert ("quantidade máxima em estoque" in mais) is desabilitado


def test_carrinho_vazio(client):
    html = client.get("/carrinho/").content.decode()
    assert "Seu carrinho está vazio." in html and "Ver produtos" in html and "ti-shopping-cart-off" in html
    assert "barra-carrinho" not in html and "Finalizar pedido" not in html


def test_aviso_de_ajuste_aparece_no_topo_e_nao_como_mensagem_flutuante(client, categoria):
    produto = _produto(categoria, estoque=2)
    _carrinho(client, **{f"p{produto.id}": 5})
    html = client.get("/carrinho/").content.decode()
    assert "Quantidade de Produto 1 ajustada ao estoque." in html
    assert html.index("alerta-aviso") < html.index("<ul")
    assert "django-message" not in html


def test_checkout_que_ajustou_o_carrinho_mostra_o_aviso_no_topo_do_carrinho(client, comprar, produto):
    Produto.objects.filter(pk=produto.pk).update(estoque=1)
    resposta = comprar()
    assert resposta["Location"] == "/carrinho/"
    carrinho = client.get("/carrinho/")
    assert carrinho.context["avisos_carrinho"] == ["Quantidade de Produto 1 ajustada ao estoque."]
    assert client.get("/carrinho/").context["avisos_carrinho"] == []  # só uma vez


@pytest.mark.parametrize("rota, dados", [("atualizar", {"quantidade": 3}), ("remover", {})])
def test_rotas_htmx_devolvem_o_pedaco_com_total_barra_e_contador(client, categoria, rota, dados):
    um, dois = _produto(categoria, 1), _produto(categoria, 2, preco="4.00")
    _carrinho(client, **{f"p{um.id}": 1, f"p{dois.id}": 2})
    resposta = client.post(f"/carrinho/{rota}/{um.id}/", dados)
    html = resposta.content.decode()
    total, contador = ("R$ 38,00", "5") if rota == "atualizar" else ("R$ 8,00", "2")
    assert "<html" not in html
    assert total in html and 'class="barra-carrinho"' in html and f"Produtos ({contador} itens)" in html
    assert json.loads(resposta["HX-Trigger"]) == {"atualizarContador": contador}


def test_templates_do_carrinho_sem_atributo_style():
    for nome in ("carrinho.html", "partials/itens_carrinho.html"):
        assert "style=" not in (RAIZ / "templates/pedidos" / nome).read_text(encoding="utf-8"), nome


# --- Leaflet hospedado -------------------------------------------------------------------------

HASHES = {
    "leaflet.js": "cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH",
    "leaflet.css": "sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H",
}
VENDOR = RAIZ / "static/vendor/leaflet"


@pytest.mark.parametrize("arquivo", HASHES)
def test_leaflet_hospedado_e_identico_ao_1_9_4(arquivo):
    resumo = base64.b64encode(hashlib.sha384((VENDOR / arquivo).read_bytes()).digest()).decode()
    assert resumo == HASHES[arquivo]


def test_leaflet_hospedado_completo_com_licenca_e_protegido_do_git():
    for nome in ("LICENSE", "leaflet.js.map", "images/layers.png", "images/layers-2x.png", "images/marker-icon.png"):
        assert (VENDOR / nome).is_file(), nome
    assert "BSD 2-Clause" in (VENDOR / "LICENSE").read_text(encoding="utf-8")
    assert "static/vendor/** -text" in (RAIZ / ".gitattributes").read_text(encoding="utf-8")


def test_nenhum_template_usa_o_leaflet_de_fora():
    for arquivo in (RAIZ / "templates").rglob("*.html"):
        assert "unpkg.com/leaflet" not in arquivo.read_text(encoding="utf-8"), arquivo.name
    assert "leaflet" not in (RAIZ / "templates/base.html").read_text(encoding="utf-8").lower()


def _confere_leaflet(html, script_da_pagina):
    assert "/static/vendor/leaflet/leaflet.css" in html
    assert html.index("/static/vendor/leaflet/leaflet.js") < html.index(f"/static/js/{script_da_pagina}")


def test_leaflet_so_no_checkout_e_no_painel_na_ordem_certa(client, comprar, produto, admin_user):
    _carrinho(client, **{f"p{produto.id}": 1})
    _confere_leaflet(client.get("/checkout/").content.decode(), "checkout.js")
    for caminho in ("/", "/produtos/", "/carrinho/", "/meus-pedidos/"):
        assert "leaflet" not in client.get(caminho).content.decode(), caminho
    client.force_login(admin_user)
    _confere_leaflet(client.get("/painel/").content.decode(), "painel.js")


def test_painel_continua_com_o_botao_e_o_modal_do_mapa(client, cliente, produto, admin_user):
    Pedido.objects.create(
        nome="Pessoa 1", endereco=NOVO, total=Decimal("1.00"), latitude=PONTO_DA_CONTA[0],
        longitude=PONTO_DA_CONTA[1], cliente=cliente,
    )
    client.force_login(admin_user)
    html = client.get("/painel/").content.decode()
    assert 'data-acao="abrir-mapa"' in html and 'id="mapa-painel"' in html


# --- coordenadas da loja ------------------------------------------------------------------------

def test_coordenadas_da_loja_nas_settings_e_no_como_chegar(client, comprar, settings):
    assert (settings.LOJA["latitude"], settings.LOJA["longitude"]) == (-6.066532, -49.866094)
    settings.LOJA = {**settings.LOJA, "latitude": -1.5, "longitude": -40.25}
    html = comprar(telefone="1").content.decode()
    assert 'href="https://www.google.com/maps/dir//-1.5,-40.25"' in html
    assert 'data-loja-lat="-1.5" data-loja-lng="-40.25"' in html  # ponto, não vírgula


def test_nenhuma_coordenada_da_loja_escrita_a_mao():
    fontes = [*(RAIZ / "apps").rglob("*.py"), *(RAIZ / "templates").rglob("*.html"), *(RAIZ / "static/js").glob("*.js")]
    fontes += [p for p in (RAIZ / "core").rglob("*.py") if p.name != "settings.py"]
    # painel.js ainda tem as suas constantes: o pedido R5 refaz o painel.
    fontes = [p for p in fontes if p.name != "painel.js"]
    for arquivo in fontes:
        texto = arquivo.read_text(encoding="utf-8")
        assert "6.066532" not in texto and "49.866094" not in texto, arquivo.name


# --- checkout: o ponto do mapa ------------------------------------------------------------------

def _campo_escondido(html, nome):
    return re.search(rf'name="{nome}" id="campo-{nome}" value="([^"]*)"', html).group(1)


def test_endereco_salvo_nasce_com_o_ponto_da_conta_e_trocar_sem_js_nao(client, cliente, produto):
    _carrinho(client, **{f"p{produto.id}": 1})
    html = client.get("/checkout/").content.decode()
    assert (_campo_escondido(html, "latitude"), _campo_escondido(html, "longitude")) == ("-6.100000", "-49.900000")
    assert 'data-ponto-salvo-lat="-6.100000"' in html
    html = client.get("/checkout/?trocar=1").content.decode()
    assert (_campo_escondido(html, "latitude"), _campo_escondido(html, "longitude")) == ("", "")


@pytest.mark.parametrize("campos", [
    {"endereco": ""}, {"latitude": None, "longitude": None}, {"longitude": None},
    {"latitude": Decimal("50.000000")},
], ids=["sem_endereco", "sem_ponto", "ponto_pela_metade", "ponto_fora_da_caixa"])
def test_sem_ponto_valido_na_conta_os_campos_nascem_vazios(client, cliente, produto, campos):
    Cliente.objects.filter(pk=cliente.pk).update(**campos)
    _carrinho(client, **{f"p{produto.id}": 1})
    html = client.get("/checkout/").content.decode()
    assert (_campo_escondido(html, "latitude"), _campo_escondido(html, "longitude")) == ("", "")


@pytest.mark.parametrize("latitude, longitude, gravado", [
    ("-6.07", "-49.87", ("-6.070000", "-49.870000")),
    ("-6.0700004", "-49.87000049999", ("-6.070000", "-49.870000")),
    (" 6 ", "-28", ("6.000000", "-28.000000")),
    ("-34", "-74", ("-34.000000", "-74.000000")),
])
def test_ponto_valido_e_gravado_com_seis_casas(comprar, latitude, longitude, gravado):
    comprar(latitude=latitude, longitude=longitude)
    pedido = Pedido.objects.get()
    assert (pedido.latitude, pedido.longitude) == tuple(Decimal(v) for v in gravado)


@pytest.mark.parametrize("extra", [{}, {"latitude": "", "longitude": ""}, {"latitude": " ", "longitude": ""}])
def test_sem_ponto_o_pedido_grava_sem(comprar, extra):
    comprar(**extra)
    pedido = Pedido.objects.get()
    assert (pedido.latitude, pedido.longitude) == (None, None)


@pytest.mark.parametrize("latitude, longitude", [
    ("abc", "-49.87"), ("-6.07", "abc"), ("-6,07", "-49,87"), ("nan", "nan"), ("inf", "-49.87"),
    ("-6e0", "-49.87"), ("٦", "-49.87"), ("-34.000001", "-49.87"), ("6.000001", "-49.87"),
    ("-6.07", "-74.000001"), ("-6.07", "-27.999999"), ("-6.07", ""), ("", "-49.87"), ("-49.87", "-6.07"),
])
def test_ponto_invalido_volta_na_etapa_1_com_tudo_preenchido(client, comprar, latitude, longitude):
    resposta = comprar(latitude=latitude, longitude=longitude, observacao="depois das 14h")
    assert resposta.status_code == 200
    assert Pedido.objects.count() == 0
    assert resposta.context["erros"] == {"ponto": ERRO_PONTO}
    assert resposta.context["etapa_inicial"] == 1
    html = resposta.content.decode()
    assert ERRO_PONTO in html and 'href="#campo-ponto"' in html and 'id="campo-ponto"' in html
    assert (_campo_escondido(html, "latitude"), _campo_escondido(html, "longitude")) == (latitude, longitude)
    assert 'value="Rua Nova"' in html and "depois das 14h" in html
    assert client.session["carrinho"]


def test_retirada_ignora_o_ponto_mesmo_invalido(comprar, cliente):
    comprar(recebimento="retirada", latitude="abc", longitude="0", salvar_endereco="1")
    pedido = Pedido.objects.get()
    assert (pedido.latitude, pedido.longitude) == (None, None)
    cliente.refresh_from_db()
    assert (cliente.endereco, cliente.latitude, cliente.longitude) == (SALVO, *PONTO_DA_CONTA)


ENVIADO = (Decimal("-6.070000"), Decimal("-49.870000"))


@pytest.mark.parametrize("extra, do_pedido, endereco, da_conta", [
    ({"salvar_endereco": "1", **PONTO_ENVIADO}, ENVIADO, NOVO, ENVIADO),
    ({"salvar_endereco": "1"}, (None, None), NOVO, (None, None)),
    (PONTO_ENVIADO, ENVIADO, SALVO, PONTO_DA_CONTA),
    ({"usar_endereco_salvo": "1", "salvar_endereco": "1", **PONTO_ENVIADO}, ENVIADO, SALVO, PONTO_DA_CONTA),
], ids=["novo_salvando", "novo_salvando_sem_ponto", "novo_sem_salvar", "endereco_salvo"])
def test_o_que_vai_para_o_pedido_e_para_a_conta(comprar, cliente, extra, do_pedido, endereco, da_conta):
    comprar(**extra)
    pedido = Pedido.objects.get()
    assert (pedido.latitude, pedido.longitude) == do_pedido
    cliente.refresh_from_db()
    assert (cliente.endereco, cliente.latitude, cliente.longitude) == (endereco, *da_conta)


def test_pedido_que_falha_no_estoque_nao_mexe_na_conta(comprar, cliente, monkeypatch):
    def sem_estoque(pedido):
        raise views.EstoqueInsuficiente(["Produto 1"])

    monkeypatch.setattr(views, "reservar", sem_estoque)
    comprar(salvar_endereco="1", **PONTO_ENVIADO)
    assert Pedido.objects.count() == 0
    cliente.refresh_from_db()
    assert (cliente.endereco, cliente.latitude, cliente.longitude) == (SALVO, *PONTO_DA_CONTA)


def test_o_ponto_nao_muda_preco_nem_total(comprar):
    comprar(latitude="-30", longitude="-51")
    assert Pedido.objects.get().total == Decimal("20.00")


# --- WhatsApp e e-mail -----------------------------------------------------------------------------

def _texto_do_whatsapp(html):
    link = re.search(r'href="(https://wa\.me/[^"]+)"[^>]*class="btn btn-zap', html).group(1)
    return parse_qs(urlparse(link.replace("&amp;", "&")).query)["text"][0]


def _pedido(cliente, produto, **extra):
    dados = {"nome": "Pessoa 1", "endereco": NOVO, "total": Decimal("10.00"), "cliente": cliente, **extra}
    pedido = Pedido.objects.create(**dados)
    ItemPedido.objects.create(pedido=pedido, produto=produto, quantidade=1, preco_unitario=Decimal("10.00"))
    return pedido


@pytest.fixture
def emails(monkeypatch):
    enviados = []

    class ThreadNaHora:
        def __init__(self, target):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(views.threading, "Thread", ThreadNaHora)
    monkeypatch.setattr(resend.Emails, "send", lambda dados: enviados.append(dados))
    return enviados


def test_whatsapp_e_email_levam_o_link_do_mapa(client, comprar, emails, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        comprar(latitude="-6.07", longitude="-49.87")
    pedido = Pedido.objects.get()
    texto = _texto_do_whatsapp(client.get(f"/confirmacao/{pedido.id}/").content.decode())
    linhas = texto.split("\n")
    link = "https://www.google.com/maps?q=-6.070000,-49.870000"
    posicao = linhas.index(f"Entrega: {NOVO}")
    assert linhas[posicao + 1] == f"Localização: {link}"
    assert parse_qs(urlparse(link).query)["q"] == ["-6.070000,-49.870000"]
    assert f'<a href="{link}">' in emails[0]["html"]


@pytest.mark.parametrize("extra", [
    {}, {"latitude": PONTO_DA_CONTA[0]},
    {"forma_recebimento": "retirada", "latitude": PONTO_DA_CONTA[0], "longitude": PONTO_DA_CONTA[1]},
], ids=["sem_ponto", "pela_metade", "retirada_antiga"])
def test_sem_ponto_nada_muda_na_mensagem_nem_no_email(client, cliente, produto, emails, extra):
    pedido = _pedido(cliente, produto, **extra)
    texto = _texto_do_whatsapp(client.get(f"/confirmacao/{pedido.id}/").content.decode())
    assert "Localização" not in texto and "maps" not in texto
    views.enviar_email_pedido(pedido)
    assert "Localização" not in emails[0]["html"] and "maps" not in emails[0]["html"]


# --- /geocodificar/ ----------------------------------------------------------------------------------

@pytest.fixture
def servico(monkeypatch):
    """Dublê do Nominatim: os testes nunca chamam a internet."""
    class Dubble:
        resposta = b'[{"lat": "-6.07", "lon": "-49.87", "display_name": "Texto do servico"}]'
        erro = None

        def __init__(self):
            self.chamadas = []

        def __call__(self, pedido, timeout=None):
            self.chamadas.append((pedido, timeout))
            if self.erro:
                raise self.erro
            return io.BytesIO(self.resposta)

    dubble = Dubble()
    monkeypatch.setattr(views.urllib.request, "urlopen", dubble)
    return dubble


def _buscar(client, q="Rua Exemplo, 1, Centro, Parauapebas"):
    return client.get("/geocodificar/", {"q": q})


def test_geocodificar_sem_login_401_sem_chamar_o_servico(client, servico):
    resposta = _buscar(client)
    assert resposta.status_code == 401 and resposta.json()["erro"]
    assert servico.chamadas == []


@pytest.mark.parametrize("q, status", [("ab", 400), ("  a  ", 400), ("x" * 201, 400), ("abc", 200), ("x" * 200, 200)])
def test_geocodificar_tamanho_da_busca(client, cliente, servico, q, status):
    assert _buscar(client, q).status_code == status
    assert len(servico.chamadas) == (status == 200)


def test_geocodificar_devolve_so_lat_e_lng_e_chama_o_servico_do_jeito_certo(client, cliente, servico):
    resposta = _buscar(client, "Rua A & B, 1")
    assert resposta.json() == {"lat": -6.07, "lng": -49.87}
    pedido, timeout = servico.chamadas[0]
    url = urlparse(pedido.full_url)
    assert (url.scheme, url.netloc, url.path) == ("https", "nominatim.openstreetmap.org", "/search")
    assert parse_qs(url.query) == {"format": ["json"], "q": ["Rua A & B, 1"], "limit": ["1"], "countrycodes": ["br"]}
    assert timeout == 5
    assert pedido.get_header("User-agent") == "Aquawoman/1.0"


def test_geocodificar_sem_resultado_devolve_lista_vazia(client, cliente, servico):
    servico.resposta = b"[]"
    resposta = _buscar(client)
    assert (resposta.status_code, resposta.json()) == (200, [])


@pytest.mark.parametrize("erro, corpo", [
    (urllib.error.URLError("segredo interno"), None), (TimeoutError("segredo interno"), None),
    (urllib.error.HTTPError("u", 500, "segredo interno", {}, None), None), (RuntimeError("segredo interno"), None),
    (None, b"<html>segredo interno</html>"), (None, b'{"error": "segredo interno"}'),
    (None, b'[{"lat": "nan", "lon": "1"}]'), (None, b'[{"nada": "segredo interno"}]'),
])
def test_geocodificar_falha_do_servico_vira_502_sem_vazar(client, cliente, servico, caplog, erro, corpo):
    servico.erro = erro
    if corpo:
        servico.resposta = corpo
    resposta = _buscar(client, "Rua Muito Particular, 77")
    assert resposta.status_code == 502
    assert resposta.json() == {"erro": "O serviço de mapas não respondeu."}
    assert "segredo" not in caplog.text and "Particular" not in caplog.text


def test_geocodificar_limite_de_10_por_minuto_por_sessao(client, cliente, servico, monkeypatch):
    agora = [1000.0]
    monkeypatch.setattr(views.time, "time", lambda: agora[0])
    assert [_buscar(client).status_code for _ in range(10)] == [200] * 10
    resposta = _buscar(client)
    assert resposta.status_code == 429 and resposta.json()["erro"]
    assert len(servico.chamadas) == 10
    agora[0] += 59
    assert _buscar(client).status_code == 429
    agora[0] += 2
    assert _buscar(client).status_code == 200


def test_geocodificar_so_get(client, cliente, servico):
    assert client.post("/geocodificar/", {"q": "Rua Exemplo"}).status_code == 405
    assert servico.chamadas == []


# --- /salvar-localizacao/ saiu ------------------------------------------------------------------------

@pytest.mark.parametrize("metodo", ["get", "post"])
def test_salvar_localizacao_nao_existe_mais(client, cliente, metodo):
    resposta = getattr(client, metodo)("/salvar-localizacao/", {}, content_type="application/json")
    assert resposta.status_code == 404
    with pytest.raises(Resolver404):
        resolve("/salvar-localizacao/")


def test_nenhuma_referencia_a_salvar_localizacao_no_codigo():
    fontes = [*(RAIZ / "apps").rglob("*.py"), *(RAIZ / "templates").rglob("*.html"), *(RAIZ / "static/js").glob("*.js")]
    for arquivo in fontes:
        texto = arquivo.read_text(encoding="utf-8")
        assert "salvar_localizacao" not in texto and "salvar-localizacao" not in texto, arquivo.name
