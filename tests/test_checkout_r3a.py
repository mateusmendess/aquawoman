"""Checkout em etapas, confirmação só do dono, mensagem do WhatsApp, e-mail e saída do Mercado Pago (pedido R3a)."""
import re
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import resend
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import Resolver404, resolve

from apps.clientes.models import Cliente
from apps.pedidos import views
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]

RAIZ = Path(__file__).resolve().parent.parent


# --- apoio -----------------------------------------------------------------------------------

@pytest.fixture
def produto():
    categoria = Categoria.objects.create(nome="Categoria 1", slug="categoria-1")
    return Produto.objects.create(
        nome="Produto 1", slug="produto-1", preco=Decimal("10.00"), estoque=5, categoria=categoria
    )


def _cliente(numero, endereco=""):
    return Cliente.objects.create(
        nome=f"Pessoa {numero}", email=f"pessoa{numero}@exemplo.test", telefone="00000000000",
        endereco=endereco, senha_hash="hash-ficticio",
    )


def _entrar(client, cliente):
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao.save()


@pytest.fixture
def cliente_logado(client):
    cliente = _cliente(1, "Rua Salva, 10 — Centro, Parauapebas")
    _entrar(client, cliente)
    return cliente


@pytest.fixture
def comprar(client, cliente_logado, produto):
    """Põe 2 unidades (R$ 20,00) no carrinho e envia o formulário."""
    def enviar(**extra):
        sessao = client.session
        sessao["carrinho"] = {str(produto.id): {"quantidade": 2}}
        sessao.save()
        dados = {
            "nome": "Pessoa 1", "telefone": "(00) 00000-0000", "recebimento": "entrega",
            "rua": "Rua Nova", "numero": "s/n", "bairro": "Bairro A", "referencia": "", "cidade": "Parauapebas",
            "pagamento": "dinheiro", "troco_para": "", "observacao": "",
        }
        dados.update(extra)
        return client.post("/checkout/", {k: v for k, v in dados.items() if v is not None})
    return enviar


def _pedido(cliente, produto, **extra):
    dados = {
        "nome": "Pessoa 1", "telefone": "00000000000", "endereco": "Rua Nova, 1 — Centro, Parauapebas",
        "total": Decimal("20.00"), "cliente": cliente, **extra,
    }
    pedido = Pedido.objects.create(**dados)
    ItemPedido.objects.create(pedido=pedido, produto=produto, quantidade=2, preco_unitario=Decimal("10.00"))
    return pedido


class _Campos(HTMLParser):
    """Valores que o navegador enviaria: {name: value} dos campos, só o marcado nos rádios e caixas."""

    def __init__(self, html):
        super().__init__()
        self.valores, self._area = {}, None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "textarea":
            self._area = a["name"]
            self.valores[self._area] = ""
        elif tag == "input" and a.get("name") and "disabled" not in a:
            if a.get("type") not in ("radio", "checkbox") or "checked" in a:
                self.valores[a["name"]] = a.get("value", "")

    def handle_data(self, data):
        if self._area:
            self.valores[self._area] += data

    def handle_endtag(self, tag):
        if tag == "textarea":
            self._area = None


def _texto_do_whatsapp(html):
    links = re.findall(r'href="(https://wa\.me/[^"]+)"[^>]*class="btn btn-zap', html)
    assert len(links) == 1
    return parse_qs(urlparse(links[0].replace("&amp;", "&")).query)["text"][0]


# --- formas de pagamento -----------------------------------------------------------------------

@pytest.mark.parametrize("forma", ["pix_agora", "pix", "dinheiro", "cartao"])
def test_cada_forma_grava_o_pedido_e_vai_para_a_confirmacao(comprar, pix_ligado, produto, forma):
    resposta = comprar(pagamento=forma)
    pedido = Pedido.objects.get()
    assert (pedido.forma_pagamento, pedido.status, pedido.total) == (forma, "pendente", Decimal("20.00"))
    assert pedido.estoque_reservado is True
    produto.refresh_from_db()
    assert produto.estoque == 3
    assert resposta["Location"] == f"/confirmacao/{pedido.id}/"


def test_pix_agora_sem_chave_e_recusado_e_nao_aparece(client, comprar):
    resposta = comprar(pagamento="pix_agora")
    assert resposta.status_code == 200
    assert Pedido.objects.count() == 0
    assert list(resposta.context["erros"]) == ["pagamento"]
    html = client.get("/checkout/").content.decode()
    assert 'value="pix_agora"' not in html
    assert all(f'value="{forma}"' in html for forma in ("pix", "dinheiro", "cartao"))


def test_na_retirada_os_rotulos_dizem_na_retirada(client, comprar):
    html = comprar(recebimento="retirada", pagamento="cartao", telefone="1").content.decode()
    assert "Cartão na retirada</span>" in html
    comprar(recebimento="retirada", pagamento="cartao")
    pedido = Pedido.objects.get()
    assert "Cartão na retirada" in client.get(f"/confirmacao/{pedido.id}/").content.decode()
    assert "Cartão na retirada" in client.get("/meus-pedidos/").content.decode()


# --- troco, observação e telefone ----------------------------------------------------------------

@pytest.mark.parametrize("texto, valor", [
    ("200", "200"), ("200,00", "200"), ("200.00", "200"), ("R$ 200", "200"), ("20", "20"), ("1.200,50", "1200.50"),
])
def test_troco_valido(comprar, texto, valor):
    comprar(troco_para=texto)
    assert Pedido.objects.get().troco_para == Decimal(valor)


@pytest.mark.parametrize("texto", ["19,99", "0", "-50", "abc", "20,001", "1e3", "999999999", "٢٠٠"])
def test_troco_invalido_ou_menor_que_o_total_e_recusado(comprar, texto):
    resposta = comprar(troco_para=texto)
    assert list(resposta.context["erros"]) == ["troco_para"]
    assert resposta.context["etapa_inicial"] == 3
    assert Pedido.objects.count() == 0


def test_troco_e_ignorado_fora_do_dinheiro(comprar):
    comprar(pagamento="cartao", troco_para="abc")
    assert Pedido.objects.get().troco_para is None


def test_observacao_ate_300_caracteres(comprar):
    assert list(comprar(observacao="x" * 301).context["erros"]) == ["observacao"]
    assert Pedido.objects.count() == 0
    # Quebra de linha chega como \r\n e conta como um caractere só.
    comprar(observacao="x" * 149 + "\r\n" + "y" * 150)
    assert Pedido.objects.get().observacao == "x" * 149 + "\n" + "y" * 150


@pytest.mark.parametrize("telefone", ["000000000", "00 0000", "99000000000000", "990000000000", "telefone"])
def test_telefone_invalido_e_recusado(comprar, telefone):
    assert list(comprar(telefone=telefone).context["erros"]) == ["telefone"]
    assert Pedido.objects.count() == 0


@pytest.mark.parametrize("telefone", ["0000000000", "(00) 00000-0000", "+55 00 00000-0000"])
def test_telefone_valido_e_gravado_como_digitado(comprar, telefone):
    comprar(telefone=f"  {telefone} ")
    assert Pedido.objects.get().telefone == telefone


# --- endereço ------------------------------------------------------------------------------------

def test_endereco_novo_e_montado_e_salvo_na_conta(comprar, cliente_logado):
    comprar(referencia="perto da praça", salvar_endereco="1")
    esperado = "Rua Nova, s/n — Bairro A, Parauapebas (perto da praça)"
    assert Pedido.objects.get().endereco == esperado
    cliente_logado.refresh_from_db()
    assert cliente_logado.endereco == esperado


def test_sem_a_caixa_marcada_a_conta_nao_muda(comprar, cliente_logado):
    comprar()
    cliente_logado.refresh_from_db()
    assert cliente_logado.endereco == "Rua Salva, 10 — Centro, Parauapebas"


def test_endereco_salvo_e_relido_da_conta_e_ignora_o_texto_do_post(comprar, cliente_logado):
    comprar(usar_endereco_salvo="1", endereco="Rua Falsa", rua="Rua Falsa", cidade="Outra", salvar_endereco="1")
    assert Pedido.objects.get().endereco == "Rua Salva, 10 — Centro, Parauapebas"
    cliente_logado.refresh_from_db()
    assert cliente_logado.endereco == "Rua Salva, 10 — Centro, Parauapebas"


# O pino do mapa (latitude/longitude da conta) pertence ao endereço salvo.
PINO = (Decimal("-6.100000"), Decimal("-49.900000"))
SEM_PINO = (None, None)
SALVO = "Rua Salva, 10 — Centro, Parauapebas"
NOVO = "Rua Nova, s/n — Bairro A, Parauapebas"


@pytest.mark.parametrize("extra, pino_do_pedido, endereco_da_conta, pino_da_conta", [
    ({"usar_endereco_salvo": "1"}, PINO, SALVO, PINO),
    ({}, SEM_PINO, SALVO, PINO),
    ({"salvar_endereco": "1"}, SEM_PINO, NOVO, SEM_PINO),
    ({"recebimento": "retirada", "usar_endereco_salvo": "1", "salvar_endereco": "1"}, SEM_PINO, SALVO, PINO),
], ids=["endereco_salvo", "novo_sem_salvar", "novo_salvo_na_conta", "retirada"])
def test_pino_do_mapa_so_acompanha_o_endereco_salvo(
    comprar, cliente_logado, extra, pino_do_pedido, endereco_da_conta, pino_da_conta
):
    Cliente.objects.filter(pk=cliente_logado.pk).update(latitude=PINO[0], longitude=PINO[1])
    comprar(**extra)
    pedido = Pedido.objects.get()
    assert (pedido.latitude, pedido.longitude) == pino_do_pedido
    cliente_logado.refresh_from_db()
    assert cliente_logado.endereco == endereco_da_conta
    assert (cliente_logado.latitude, cliente_logado.longitude) == pino_da_conta


def test_pedido_que_falha_nao_mexe_no_endereco_nem_no_pino_da_conta(comprar, cliente_logado, monkeypatch):
    Cliente.objects.filter(pk=cliente_logado.pk).update(latitude=PINO[0], longitude=PINO[1])

    def sem_estoque(pedido):
        raise views.EstoqueInsuficiente(["Produto 1"])

    monkeypatch.setattr(views, "reservar", sem_estoque)
    comprar(salvar_endereco="1")
    assert Pedido.objects.count() == 0
    cliente_logado.refresh_from_db()
    assert (cliente_logado.endereco, cliente_logado.latitude, cliente_logado.longitude) == (SALVO, *PINO)


def test_usar_endereco_salvo_sem_ter_um_exige_os_campos(comprar, cliente_logado):
    Cliente.objects.filter(pk=cliente_logado.pk).update(endereco="")
    resposta = comprar(usar_endereco_salvo="1", rua="", numero="", bairro="", cidade="")
    assert list(resposta.context["erros"]) == ["rua", "numero", "bairro", "cidade"]


@pytest.mark.parametrize("campo, limite", [
    ("rua", 120), ("numero", 10), ("bairro", 80), ("referencia", 120), ("cidade", 60),
])
def test_limite_de_cada_campo_do_endereco(comprar, campo, limite):
    assert list(comprar(**{campo: "x" * (limite + 1)}).context["erros"]) == [campo]
    comprar(**{campo: "x" * limite})
    assert Pedido.objects.count() == 1


@pytest.mark.parametrize("cidade, fora", [
    ("Marabá", True), ("Vila (X), Marabá — PA", True), ("PARAUAPEBAS", False), ("  parauápebas ", False),
])
def test_cidade_de_fora_grava_o_pedido_e_marca_o_aviso(client, comprar, cidade, fora):
    com_erro = comprar(cidade=cidade, telefone="1").content.decode()
    escondido = re.search(r'id="aviso-cidade" class="[^"]*hidden', com_erro) is not None
    assert escondido is not fora
    comprar(cidade=cidade, referencia="casa (azul), fundos")
    pedido = Pedido.objects.get()
    html = client.get(f"/confirmacao/{pedido.id}/").content.decode()
    assert ("(fora de Parauapebas: combinar a entrega)" in _texto_do_whatsapp(html)) is fora
    assert ("Entregamos só em Parauapebas" in html) is fora


def test_retirada_ignora_os_campos_de_endereco(client, comprar, cliente_logado):
    comprar(recebimento="retirada", rua="", numero="", bairro="", cidade="Marabá", salvar_endereco="1")
    pedido = Pedido.objects.get()
    assert pedido.endereco == "Retirada na loja"
    cliente_logado.refresh_from_db()
    assert cliente_logado.endereco == "Rua Salva, 10 — Centro, Parauapebas"
    texto = _texto_do_whatsapp(client.get(f"/confirmacao/{pedido.id}/").content.decode())
    assert "Recebimento: Retirada na loja" in texto and "fora de" not in texto


# --- erros, carrinho e etapas ----------------------------------------------------------------------

def test_erro_volta_com_tudo_o_que_foi_digitado(comprar):
    digitado = {
        "nome": "Pessoa Digitada", "telefone": "123", "recebimento": "entrega", "rua": "Rua <b>X</b>",
        "numero": "77", "bairro": "Bairro Z", "referencia": "portão", "cidade": "Marabá",
        "salvar_endereco": "1", "pagamento": "cartao", "troco_para": "50", "observacao": "depois das 14h",
    }
    resposta = comprar(**digitado)
    assert resposta.status_code == 200
    assert Pedido.objects.count() == 0
    html = resposta.content.decode()
    valores = _Campos(html).valores
    assert {campo: valores.get(campo) for campo in digitado} == digitado
    assert "usar_endereco_salvo" not in valores
    assert "<b>X</b>" not in html
    assert 'data-etapa="1"' in html


@pytest.mark.parametrize("extra, etapa", [
    ({"telefone": "1", "observacao": "x" * 301}, 1), ({"pagamento": "x", "observacao": "x" * 301}, 2),
    ({"observacao": "x" * 301}, 3),
])
def test_volta_na_etapa_do_primeiro_erro(comprar, extra, etapa):
    assert comprar(**extra).context["etapa_inicial"] == etapa


def test_caractere_nulo_nao_quebra(comprar):
    assert comprar(nome="Pes\x00soa", rua="Rua\x00", observacao="a\x00b", telefone="00000000000\x00").status_code == 302
    assert Pedido.objects.get().observacao == "ab"


@pytest.mark.parametrize("metodo", ["get", "post"])
def test_carrinho_todo_indisponivel_volta_ao_carrinho(client, comprar, produto, metodo):
    Produto.objects.filter(pk=produto.pk).update(estoque=0)
    if metodo == "post":
        resposta = comprar()
    else:
        sessao = client.session
        sessao["carrinho"] = {str(produto.id): {"quantidade": 2}}
        sessao.save()
        resposta = client.get("/checkout/")
    assert (resposta.status_code, resposta["Location"]) == (302, "/carrinho/")
    assert Pedido.objects.count() == 0


def test_endereco_da_retirada_vem_das_settings(client, comprar, settings):
    settings.LOJA = {**settings.LOJA, "endereco_retirada": "Endereço de Teste, 99"}
    assert "Endereço de Teste, 99" in comprar(telefone="1").content.decode()
    assert "Av. dos Ipês" not in (RAIZ / "templates/pedidos/checkout.html").read_text(encoding="utf-8")


def test_templates_novos_sem_atributo_style_e_js_sem_ponto_style():
    arquivos = [RAIZ / "templates/pedidos/checkout.html", RAIZ / "templates/pedidos/confirmacao.html"]
    arquivos += (RAIZ / "templates/pedidos/partials").glob("checkout_*.html")
    assert len(arquivos) == 5
    for arquivo in arquivos:
        assert "style=" not in arquivo.read_text(encoding="utf-8"), arquivo.name
    for nome in ("checkout.js", "confirmacao.js"):
        assert ".style" not in (RAIZ / "static/js" / nome).read_text(encoding="utf-8"), nome


def test_post_sem_token_csrf_e_recusado(cliente_logado):
    from django.test import Client
    rigoroso = Client(enforce_csrf_checks=True)
    _entrar(rigoroso, cliente_logado)
    assert rigoroso.post("/checkout/", {}).status_code == 403


# --- confirmação -------------------------------------------------------------------------------------

def test_so_o_dono_abre_a_confirmacao(client, cliente_logado, produto):
    pedido = _pedido(cliente_logado, produto)
    assert client.get(f"/confirmacao/{pedido.id}/").status_code == 200

    _entrar(client, _cliente(2))
    assert client.get(f"/confirmacao/{pedido.id}/").status_code == 404
    assert client.get("/confirmacao/999999/").status_code == 404


def test_pedido_sem_cliente_nao_abre_para_ninguem(client, cliente_logado, produto):
    assert client.get(f"/confirmacao/{_pedido(None, produto).id}/").status_code == 404


def test_confirmacao_sem_login_vai_para_o_login_exista_ou_nao(client, produto):
    for numero in (_pedido(_cliente(3), produto).id, 999999):
        resposta = client.get(f"/confirmacao/{numero}/")
        assert (resposta.status_code, resposta["Location"]) == (302, "/login/")


def test_pix_agora_mostra_qr_e_codigo_com_o_valor_do_pedido(client, cliente_logado, produto, pix_ligado):
    pedido = _pedido(cliente_logado, produto, forma_pagamento="pix_agora", nome="Nome Do Cliente")
    html = client.get(f"/confirmacao/{pedido.id}/").content.decode()
    codigo = re.search(r'id="codigo-pix"[^>]*>([^<]+)<', html).group(1)
    assert '<svg viewBox=' in html
    assert "540520.00" in codigo and f"PEDIDO{pedido.id}6304" in codigo
    assert "CLIENTE" not in codigo.upper()
    assert f'/confirmacao/{pedido.id}/' in client.get("/meus-pedidos/").content.decode()


@pytest.mark.parametrize("extra", [
    {"forma_pagamento": "pix"}, {"forma_pagamento": "dinheiro"}, {"forma_pagamento": "cartao"},
    {"forma_pagamento": "pix_online"}, {"forma_pagamento": "pix_agora", "status": "confirmado"},
    {"forma_pagamento": "pix_agora", "status": "cancelado"},
])
def test_sem_codigo_pix_nas_outras_formas_e_depois_de_confirmado(client, cliente_logado, produto, pix_ligado, extra):
    pedido = _pedido(cliente_logado, produto, **extra)
    html = client.get(f"/confirmacao/{pedido.id}/").content.decode()
    assert 'id="codigo-pix"' not in html and "<svg" not in html
    assert "Ver código Pix" not in client.get("/meus-pedidos/").content.decode()


def test_pix_agora_com_a_chave_retirada_depois_nao_quebra(client, cliente_logado, produto):
    pedido = _pedido(cliente_logado, produto, forma_pagamento="pix_agora")
    resposta = client.get(f"/confirmacao/{pedido.id}/")
    assert resposta.status_code == 200
    assert "não está disponível agora" in resposta.content.decode()


# --- mensagem do WhatsApp -------------------------------------------------------------------------------

def test_mensagem_do_whatsapp_completa(client, cliente_logado, produto):
    pedido = _pedido(
        cliente_logado, produto, forma_pagamento="dinheiro", troco_para=Decimal("50"), observacao="Tocar & esperar",
    )
    texto = _texto_do_whatsapp(client.get(f"/confirmacao/{pedido.id}/").content.decode())
    assert texto == (
        f"Olá! Fiz o *pedido nº {pedido.id}* no site.\n\n"
        "2× Produto 1 — R$ 20,00\n"
        "*Total: R$ 20,00*\n\n"
        "Entrega: Rua Nova, 1 — Centro, Parauapebas\n"
        "Pagamento: Dinheiro na entrega (troco para R$ 50,00)\n"
        "Observação: Tocar & esperar\n"
        "Nome: Pessoa 1"
    )


def test_mensagem_do_pix_agora_avisa_do_comprovante(client, cliente_logado, produto, pix_ligado):
    pedido = _pedido(cliente_logado, produto, forma_pagamento="pix_agora")
    texto = _texto_do_whatsapp(client.get(f"/confirmacao/{pedido.id}/").content.decode())
    assert "Pagamento: Pix agora (vou mandar o comprovante)" in texto


# --- situação, painel e e-mail ------------------------------------------------------------------------------

def test_pendente_aparece_como_aguardando(client, cliente_logado, produto):
    _pedido(cliente_logado, produto)
    html = client.get("/meus-pedidos/").content.decode()
    assert "Aguardando confirmação" in html and ">Aguardando</p>" in html
    assert "Pendente" not in html


def test_painel_mostra_troco_observacao_e_rotulo_novo(client, admin_user, cliente_logado, produto):
    _pedido(cliente_logado, produto, forma_pagamento="dinheiro", troco_para=Decimal("50"), observacao="<b>portão</b>")
    client.force_login(admin_user)
    html = client.get("/painel/").content.decode()
    assert html.count("Troco para:</strong> R$ 50,00") == 2  # tabela do computador e cartão do celular
    assert html.count("&lt;b&gt;portão&lt;/b&gt;") == 2
    assert "<b>portão</b>" not in html
    assert html.count("Dinheiro na entrega") == 2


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


def test_email_escapa_o_texto_do_cliente(emails, cliente_logado, produto):
    pedido = _pedido(cliente_logado, produto, nome="<b>Pessoa</b>", telefone="<i>1", endereco="<a href=x>Rua</a>")
    views.enviar_email_pedido(pedido)
    html = emails[0]["html"]
    assert "&lt;b&gt;Pessoa&lt;/b&gt;" in html
    assert "<b>" not in html and "<i>" not in html and "<a href=x>" not in html


@pytest.mark.parametrize("forma", ["pix_agora", "dinheiro"])
def test_email_sai_em_toda_forma_com_troco_e_observacao(
    emails, comprar, pix_ligado, django_capture_on_commit_callbacks, forma
):
    with django_capture_on_commit_callbacks(execute=True):
        comprar(pagamento=forma, troco_para="50", observacao="<script>x</script>")
    assert len(emails) == 1
    html = emails[0]["html"]
    assert ("Troco para:</strong> R$ 50.00" in html) is (forma == "dinheiro")
    assert "&lt;script&gt;" in html and "<script>" not in html


# --- saída do Mercado Pago ------------------------------------------------------------------------------------

@pytest.mark.parametrize("metodo", ["get", "post"])
@pytest.mark.parametrize("rota", ["criar/1/", "sucesso/1/", "falha/1/", "pendente/1/", "webhook/"])
def test_rotas_de_pagamento_dao_404(client, rota, metodo):
    resposta = getattr(client, metodo)(f"/pagamento/{rota}", {}, content_type="application/json")
    assert resposta.status_code == 404
    with pytest.raises(Resolver404):  # a rota não existe (não é só "pedido não encontrado")
        resolve(f"/pagamento/{rota}")


def test_mercado_pago_saiu_do_projeto(settings):
    assert "apps.pagamentos" not in settings.INSTALLED_APPS
    assert not hasattr(settings, "MP_ACCESS_TOKEN") and not hasattr(settings, "MP_PUBLIC_KEY")
    fontes = [*(RAIZ / "apps").rglob("*.py"), *(RAIZ / "core").rglob("*.py"), RAIZ / "requirements.txt"]
    for arquivo in fontes:
        assert "mercadopago" not in arquivo.read_text(encoding="utf-8").lower(), arquivo.name


# --- migração ---------------------------------------------------------------------------------------------------

def test_nao_falta_migracao():
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


@pytest.mark.django_db(transaction=True)
def test_migracao_vai_e_volta_sem_mudar_dados():
    antes, depois = [("pedidos", "0007_pedido_estoque_reservado")], [("pedidos", "0008_checkout_pix")]
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(antes)
        PedidoAntigo = executor.loader.project_state(antes).apps.get_model("pedidos", "Pedido")
        pk = PedidoAntigo.objects.create(nome="Pessoa 1", endereco="Rua", forma_pagamento="pix_online").pk

        executor = MigrationExecutor(connection)
        executor.migrate(depois)
        novo = Pedido.objects.get(pk=pk)
        assert (novo.forma_pagamento, novo.status, novo.troco_para, novo.observacao) == ("pix_online", "pendente", None, "")

        executor = MigrationExecutor(connection)
        executor.migrate(antes)
        assert PedidoAntigo.objects.get(pk=pk).forma_pagamento == "pix_online"
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
