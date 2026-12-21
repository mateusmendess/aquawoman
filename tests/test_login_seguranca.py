"""Login, senha, sessão, logout e configurações de HTTPS (pedido 07)."""
import os
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.test import Client
from django.utils import timezone

from apps.clientes.models import Cliente

RAIZ = Path(__file__).resolve().parent.parent
SENHA = "Cavalo-Azul-77"
OUTRA_SENHA = "Girafa-Verde-88"
EMAIL = "pessoa1@exemplo.test"
ERRO_LOGIN = "E-mail ou senha incorretos."
BLOQUEADO = "Muitas tentativas. Tente de novo em 15 minutos."

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


# --- apoio -----------------------------------------------------------------------------------

@pytest.fixture
def cliente():
    return Cliente.objects.create(
        nome="Pessoa Um", email=EMAIL, telefone="94900000000", senha_hash=make_password(SENHA)
    )


@pytest.fixture
def staff():
    return get_user_model().objects.create_user("staff-teste", password=SENHA, is_staff=True)


@pytest.fixture
def relogio(monkeypatch):
    """Adianta o relógio do limite de tentativas: relogio(minutes=15)."""
    real = timezone.now
    avanco = [timedelta(0)]
    monkeypatch.setattr("apps.clientes.limite.timezone.now", lambda: real() + avanco[0])

    def avancar(**tempo):
        avanco[0] += timedelta(**tempo)
    return avancar


def _login(client, email=EMAIL, senha=SENHA, **extra):
    return client.post("/login/", {"email": email, "senha": senha}, **extra)


def _errar(client, vezes, email=EMAIL, **extra):
    for _ in range(vezes):
        resposta = _login(client, email, "errada", **extra)
    return resposta


def _logado(client):
    return "cliente_id" in client.session


def _cadastrar(client, **dados):
    return client.post("/cadastro/", {
        "nome": "Pessoa Dois", "email": "novo@exemplo.test", "telefone": "", "senha": SENHA, **dados,
    })


def _admin(client, usuario="staff-teste", senha=SENHA, **extra):
    return client.post("/admin/login/?next=/admin/", {"username": usuario, "password": senha}, **extra)


# --- login -------------------------------------------------------------------------------------

def test_mesma_mensagem_para_email_inexistente_e_senha_errada(client, cliente):
    textos = []
    for email in (EMAIL, "ninguem@exemplo.test"):
        html = _login(client, email, "errada").content.decode()
        assert ERRO_LOGIN in html
        assert f'value="{email}"' in html and "errada" not in html
        textos.append(re.sub(r'name="csrfmiddlewaretoken" value="\w+"|content="\w{64}"', "", html).replace(email, ""))
    assert textos[0] == textos[1]


def test_confere_uma_senha_mesmo_sem_conta(client, cliente, monkeypatch):
    hashes = []

    def espiao(senha, hash_):
        hashes.append(hash_)
        return check_password(senha, hash_)
    monkeypatch.setattr("apps.clientes.views.check_password", espiao)
    _login(client, EMAIL, "errada")
    _login(client, "ninguem@exemplo.test", "errada")
    from apps.clientes.views import HASH_DE_MENTIRA
    assert hashes == [cliente.senha_hash, HASH_DE_MENTIRA]


def test_email_com_maiusculas_e_espacos_entra(client, cliente):
    assert _login(client, "  PESSOA1@Exemplo.test ").status_code == 302
    assert _logado(client)


def test_conta_antiga_com_email_em_maiusculas_entra(client):
    Cliente.objects.create(nome="Pessoa", email="Antiga@Exemplo.test", senha_hash=make_password(SENHA))
    _login(client, "antiga@exemplo.test")
    assert _logado(client)


def test_conta_antiga_com_senha_fraca_ou_sem_nome_entra(client):
    Cliente.objects.create(nome="", email=EMAIL, senha_hash=make_password("1"))
    assert _login(client, senha="1").status_code == 302
    assert _logado(client)


def test_login_vazio_ou_com_caractere_nulo_nao_da_erro_500(client, cliente):
    assert client.post("/login/", {}).status_code == 200
    assert _login(client, "a\x00b@exemplo.test").status_code == 200


# --- limite de tentativas ------------------------------------------------------------------------

def test_quinta_falha_bloqueia_ate_a_senha_certa_e_passa_em_15_minutos(client, cliente, relogio, monkeypatch):
    assert ERRO_LOGIN in _errar(client, 5).content.decode()

    with monkeypatch.context() as m:
        def nao_pode(*args):
            raise AssertionError("bloqueado não pode conferir a senha")
        m.setattr("apps.clientes.views.check_password", nao_pode)
        html = _login(client, EMAIL.upper()).content.decode()
    assert BLOQUEADO in html and ERRO_LOGIN not in html
    relogio(minutes=14)
    assert BLOQUEADO in _login(client).content.decode()
    assert not _logado(client)

    relogio(minutes=1, seconds=1)
    assert _login(client).status_code == 302
    assert _logado(client)


def test_bloqueio_conta_da_quinta_falha_e_nao_da_primeira(client, cliente, relogio):
    for _ in range(5):
        _errar(client, 1)
        relogio(minutes=3)
    relogio(minutes=11)  # 14 minutos depois da última falha, 26 depois da primeira
    assert BLOQUEADO in _login(client).content.decode()


def test_falhas_espalhadas_nao_bloqueiam(client, cliente, relogio):
    for _ in range(6):
        _errar(client, 1)
        relogio(minutes=4)
    assert _login(client).status_code == 302


def test_email_sem_conta_bloqueia_igual(client):
    _errar(client, 5, "ninguem@exemplo.test")
    assert BLOQUEADO in _login(client, "ninguem@exemplo.test").content.decode()


def test_login_certo_zera_as_falhas(client, cliente):
    _errar(client, 4)
    assert _login(client).status_code == 302
    _errar(client, 4)
    assert _login(client).status_code == 302


def test_limite_por_ip(client, cliente):
    for i in range(20):
        _errar(client, 1, f"pessoa{i}@outro.test", headers={"X-Real-IP": "203.0.113.5"})
    assert BLOQUEADO in _login(client, headers={"X-Real-IP": "203.0.113.5"}).content.decode()
    assert _login(client, headers={"X-Real-IP": "203.0.113.6"}).status_code == 302


def test_limite_por_ip_conta_o_bloco_de_ipv6(client, cliente):
    for i in range(20):
        _errar(client, 1, f"pessoa{i}@outro.test", headers={"X-Real-IP": f"2001:db8:1:1::{i + 1:x}"})
    assert BLOQUEADO in _login(client, headers={"X-Real-IP": "2001:db8:1:1:ffff::1"}).content.decode()
    assert _login(client, headers={"X-Real-IP": "2001:db8:1:2::1"}).status_code == 302


@pytest.mark.parametrize("cabecalho", [{}, {"X-Real-IP": "lixo"}], ids=["sem", "invalido"])
def test_sem_ip_confiavel_vale_so_o_limite_por_email(client, cliente, cabecalho):
    for i in range(21):
        _errar(client, 1, f"pessoa{i}@outro.test", headers=cabecalho)
    assert _login(client, headers=cabecalho).status_code == 302


def test_registros_com_mais_de_um_dia_sao_apagados(client, cliente, relogio):
    from apps.clientes.models import TentativaLogin
    _errar(client, 2)
    relogio(hours=23)
    _errar(client, 1)
    assert TentativaLogin.objects.count() == 3
    relogio(hours=2)
    _login(client, "outra@exemplo.test", "errada")
    assert TentativaLogin.objects.count() == 2


# --- next ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("guardado, destino", [
    ("https://site-falso.test/", "/"), ("//site-falso.test/", "/"), ("javascript:alert(1)", "/"),
    ("/meus-pedidos/", "/meus-pedidos/"),
])
def test_next_so_vale_no_proprio_site(client, cliente, guardado, destino):
    sessao = client.session
    sessao["next"] = guardado
    sessao.save()
    assert _login(client)["Location"] == destino
    assert "next" not in client.session


# --- /admin/login/ ----------------------------------------------------------------------------------

def test_admin_cinco_falhas_bloqueiam_ate_a_senha_certa(client, staff, relogio):
    for usuario in ("staff-teste", "STAFF-teste", " staff-teste ", "ｓtaff-teste", "staff-teste"):
        assert _admin(client, usuario, "errada").status_code == 200
    resposta = _admin(client)
    assert resposta.status_code == 200 and BLOQUEADO in resposta.content.decode()
    assert client.get("/admin/").status_code == 302

    relogio(minutes=15, seconds=1)
    assert _admin(client)["Location"] == "/admin/"
    assert client.get("/admin/").status_code == 200


def test_admin_staff_certo_entra_antes_do_limite_e_zera(client, staff):
    for _ in range(2):
        for _ in range(4):
            _admin(client, senha="errada")
        assert _admin(Client())["Location"] == "/admin/"


def test_falhas_da_loja_nao_bloqueiam_o_mesmo_nome_no_admin(client, staff):
    _errar(client, 5, "staff-teste")
    assert _admin(client).status_code == 302


# --- senha --------------------------------------------------------------------------------------------

FRACAS = ["1", "12345678", "senha123", "novo@exemplo"]


@pytest.mark.parametrize("senha", FRACAS)
def test_cadastro_recusa_senha_fraca_e_devolve_os_campos(client, senha):
    resposta = _cadastrar(client, senha=senha, telefone="94900000000")
    html = resposta.content.decode()
    assert resposta.status_code == 200 and not Cliente.objects.exists() and not _logado(client)
    assert re.search(r'<p id="erro-senha" class="texto-erro" role="alert">[^<]*senha', html)
    for valor in ("Pessoa Dois", "novo@exemplo.test", "94900000000"):
        assert f'value="{valor}"' in html
    assert f'value="{senha}"' not in html


def test_cadastro_com_senha_boa(client):
    assert _cadastrar(client).status_code == 302
    assert check_password(SENHA, Cliente.objects.get().senha_hash)


@pytest.mark.parametrize("senha", ["1", "12345678", "senha123", "pessoa1@exemplo"])
def test_troca_de_senha_recusa_senha_fraca(client, cliente, senha):
    _login(client)
    resposta = client.post("/editar-conta/", {"nome": "Pessoa Um", "senha_atual": SENHA, "senha_nova": senha})
    assert re.search(r'<p id="erro-senha_nova" class="texto-erro" role="alert">[^<]*senha', resposta.content.decode())
    cliente.refresh_from_db()
    assert check_password(SENHA, cliente.senha_hash)


# --- sessão -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("entrar", [_login, _cadastrar], ids=["login", "cadastro"])
def test_chave_da_sessao_muda_e_o_carrinho_continua(client, cliente, entrar):
    sessao = client.session
    sessao["carrinho"] = {"1": {"quantidade": 2}}
    sessao.save()
    antiga = sessao.session_key
    assert entrar(client).status_code == 302
    assert _logado(client) and client.session.session_key != antiga
    assert client.session["carrinho"] == {"1": {"quantidade": 2}}
    assert not client.session.exists(antiga)


def test_trocar_a_senha_derruba_as_outras_sessoes(client, cliente):
    outra = Client()
    for c in (client, outra):
        _login(c)
    sessao = outra.session
    sessao["carrinho"] = {"1": {"quantidade": 2}}
    sessao.save()
    chave = client.session.session_key

    resposta = client.post("/editar-conta/", {"nome": "Pessoa Um", "senha_atual": SENHA, "senha_nova": OUTRA_SENHA})
    assert resposta["Location"] == "/minha-conta/"
    assert client.get("/minha-conta/").status_code == 200
    assert client.session.session_key != chave

    assert outra.get("/minha-conta/")["Location"] == "/login/"
    assert not _logado(outra) and outra.session["carrinho"] == {"1": {"quantidade": 2}}
    assert _login(Client(), senha=OUTRA_SENHA).status_code == 302


def test_sessao_sem_a_marca_sai_da_conta(client, cliente):
    sessao = client.session
    sessao.update({"cliente_id": cliente.id, "cliente_nome": "Pessoa"})
    sessao.save()
    assert client.get("/minha-conta/")["Location"] == "/login/"
    assert not _logado(client) and "cliente_nome" not in client.session


def test_conta_apagada_some_do_cabecalho_na_pagina_inicial(client, cliente):
    _login(client)
    assert 'href="/minha-conta/"' in client.get("/produtos/").content.decode()
    cliente.delete()
    html = client.get("/").content.decode()
    assert 'href="/minha-conta/"' not in html and 'href="/login/"' in html


# --- cadastro --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("dados, campo", [
    ({"email": "PESSOA1@Exemplo.test"}, "email"),
    ({"email": " pessoa1@exemplo.test "}, "email"),
    ({"email": "sem-arroba"}, "email"),
    ({"email": ""}, "email"),
    ({"email": "a" * 250 + "@exemplo.test"}, "email"),
    ({"nome": ""}, "nome"),
    ({"nome": "   "}, "nome"),
    ({"nome": "\x00"}, "nome"),
    ({"nome": "a" * 201}, "nome"),
    ({"telefone": "123"}, "telefone"),
    ({"telefone": "(94)    9    0000    -    0000"}, "telefone"),
    ({"senha": ""}, "senha"),
])
def test_cadastro_invalido_mostra_o_erro_no_campo(client, cliente, dados, campo):
    resposta = _cadastrar(client, **dados)
    assert resposta.status_code == 200
    assert f'id="erro-{campo}" class="texto-erro"' in resposta.content.decode()
    assert Cliente.objects.count() == 1 and not _logado(client)


def test_email_repetido_com_maiuscula_ja_gravada(client):
    Cliente.objects.create(nome="Pessoa", email="Novo@Exemplo.test", senha_hash="x")
    assert "Este email já está cadastrado." in _cadastrar(client).content.decode()


def test_cadastro_sem_nenhum_campo_nao_da_erro_500(client):
    assert client.post("/cadastro/", {}).status_code == 200


def test_cadastros_iguais_no_mesmo_instante_nao_dao_erro_500(client, cliente, monkeypatch):
    # A conferência não vê o outro cadastro; quem recusa é o banco (e-mail único).
    monkeypatch.setattr("django.db.models.query.QuerySet.exists", lambda self: False)
    resposta = _cadastrar(client, email=EMAIL)
    assert resposta.status_code == 200 and "Este email já está cadastrado." in resposta.content.decode()


def test_cadastro_grava_limpo(client):
    _cadastrar(client, nome="  Pessoa Dois ", email=" Novo@Exemplo.TEST ", telefone="")
    novo = Cliente.objects.get()
    assert (novo.nome, novo.email, novo.telefone) == ("Pessoa Dois", "novo@exemplo.test", "")


# --- editar conta ------------------------------------------------------------------------------------------

ENDERECO_NOVO = {"rua": "Rua Nova", "numero": "1", "bairro": "Centro", "cidade": "Parauapebas"}

@pytest.mark.parametrize("dados, campo", [
    ({"senha_atual": "errada", "senha_nova": OUTRA_SENHA}, "senha_atual"),
    ({"telefone": "123"}, "telefone"),
    ({"nome": "  "}, "nome"),
])
def test_editar_conta_com_erro_nao_muda_nada(client, cliente, dados, campo):
    _login(client)
    antes = Cliente.objects.values().get()
    sessao_antes = dict(client.session)
    resposta = client.post("/editar-conta/", {"nome": "Outro Nome", **ENDERECO_NOVO, **dados})
    html = resposta.content.decode()
    assert f'id="erro-{campo}" class="texto-erro"' in html and 'value="Rua Nova"' in html
    assert Cliente.objects.values().get() == antes
    assert dict(client.session) == sessao_antes
    assert "</i> Pessoa</a>" in html and "</i> Outro</a>" not in html


def test_editar_conta_salva_e_muda_o_cabecalho(client, cliente):
    _login(client)
    client.post("/editar-conta/", {"nome": "Outro Nome", "telefone": "", **ENDERECO_NOVO})
    cliente.refresh_from_db()
    assert (cliente.nome, cliente.telefone, cliente.endereco) == (
        "Outro Nome", "94900000000", "Rua Nova, 1 — Centro, Parauapebas"
    )
    assert client.session["cliente_nome"] == "Outro" and _logado(client)


# --- logout ---------------------------------------------------------------------------------------------------

def test_logout_so_por_post(client, cliente):
    _login(client)
    assert client.get("/logout/").status_code == 405
    assert _logado(client)
    assert client.post("/logout/")["Location"] == "/"
    assert not _logado(client)


def test_logout_exige_csrf(cliente):
    client = Client(enforce_csrf_checks=True)
    assert client.post("/logout/").status_code == 403


def test_todo_sair_dos_templates_e_formulario_post_com_csrf():
    achados = 0
    for arquivo in [*(RAIZ / "templates").rglob("*.html"), *(RAIZ / "static" / "js").glob("*.js")]:
        texto = arquivo.read_text(encoding="utf-8")
        usos = len(re.findall(r"clientes:logout|/logout/", texto))
        formularios = re.findall(
            r'<form method="post" action="\{% url \'clientes:logout\' %\}"[^>]*>\s*\{% csrf_token %\}', texto
        )
        assert usos == len(formularios), f"{arquivo.name}: o Sair precisa ser um formulário POST com csrf"
        achados += usos
    assert achados >= 1


# --- cache ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rota", ["/minha-conta/", "/editar-conta/", "/meus-pedidos/", "/checkout/"])
@pytest.mark.parametrize("entrou", [True, False], ids=["logado", "anonimo"])
def test_telas_privadas_nao_ficam_em_cache(client, cliente, rota, entrou):
    if entrou:
        _login(client)
    assert "no-store" in client.get(rota)["Cache-Control"]


@pytest.mark.parametrize("rota", ["/login/", "/cadastro/"])
def test_login_e_cadastro_nao_ficam_em_cache(client, rota):
    assert "no-store" in client.get(rota)["Cache-Control"]
    assert "no-store" in client.post(rota, {})["Cache-Control"]


# --- configurações de produção --------------------------------------------------------------------------------------

def _ambiente(debug):
    return {
        **os.environ, "DEBUG": debug, "ALLOWED_HOSTS": "localhost", "DATABASE_URL": "sqlite://:memory:",
        "SECRET_KEY": "chave-falsa-comprida-so-para-o-teste-0123456789-abcdefghij-XYZ",
    }


def _rodar(debug, *argumentos):
    return subprocess.run(
        [sys.executable, *argumentos], cwd=RAIZ, env=_ambiente(debug), capture_output=True, text=True, encoding="utf-8"
    )


NOMES = [
    "SECURE_PROXY_SSL_HEADER", "SECURE_SSL_REDIRECT", "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE",
    "SECURE_HSTS_SECONDS", "SECURE_HSTS_INCLUDE_SUBDOMAINS", "SECURE_HSTS_PRELOAD", "SECURE_REFERRER_POLICY",
]


@pytest.mark.parametrize("debug, esperado", [
    ("False", [("HTTP_X_FORWARDED_PROTO", "https"), True, True, True, 86400, False, False, "strict-origin-when-cross-origin"]),
    ("True", [None, False, False, False, 0, False, False, "strict-origin-when-cross-origin"]),
])
def test_https_ligado_so_em_producao(debug, esperado):
    codigo = f"from django.conf import settings as s; print([getattr(s, n) for n in {NOMES}])"
    processo = _rodar(debug, "-c", f"import os; os.environ['DJANGO_SETTINGS_MODULE'] = 'core.settings'; {codigo}")
    assert processo.stdout.strip() == str(esperado), processo.stderr


def test_check_deploy_sem_os_avisos_de_https_e_cookies():
    processo = _rodar("False", "manage.py", "check", "--deploy")
    saida = processo.stdout + processo.stderr
    assert processo.returncode == 0
    # W005 (subdomínios) e W021 (preload) ficam: o domínio é um subdomínio do railway.app.
    assert set(re.findall(r"security\.(W\d+)", saida)) == {"W005", "W021"}


def test_http_vira_https_e_o_proxy_e_reconhecido(client, settings):
    settings.SECURE_SSL_REDIRECT = True
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    settings.SECURE_HSTS_SECONDS = 86400
    resposta = client.get("/login/")
    assert (resposta.status_code, resposta["Location"]) == (301, "https://testserver/login/")
    resposta = client.get("/login/", headers={"X-Forwarded-Proto": "https"})
    assert resposta.status_code == 200
    assert resposta["Strict-Transport-Security"] == "max-age=86400"
