"""Telas de conta e de pedidos redesenhadas (pedido R4): Entrar, Criar conta, Minha conta, Editar dados e Meus pedidos."""
import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from django.contrib.auth.hashers import make_password
from django.contrib.messages import get_messages
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.clientes.models import Cliente
from apps.clientes.sessao import MARCA, marca_da_senha
from apps.pedidos.models import ItemPedido, Pedido
from apps.produtos.models import Categoria, Produto

RAIZ = Path(__file__).resolve().parent.parent
SENHA = "Cavalo-Azul-77"
EMAIL = "ana@exemplo.com"
ERRO_LOGIN = "E-mail ou senha incorretos."
BLOQUEADO = "Muitas tentativas. Tente de novo em 15 minutos."

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("estaticos_simples")]


# --- apoio ---------------------------------------------------------------------------------------

@pytest.fixture
def produtos():
    categoria = Categoria.objects.create(nome="Categoria 1", slug="categoria-1")
    return [
        Produto.objects.create(nome=f"Produto {n}", slug=f"produto-{n}", preco=Decimal("10.00"), estoque=50, categoria=categoria)
        for n in range(1, 5)
    ]


@pytest.fixture
def ana():
    return Cliente.objects.create(
        nome="Ana Paula Ribeiro", email=EMAIL, telefone="94900000000", endereco="Rua Exemplo, 1",
        senha_hash=make_password(SENHA),
    )


def _entrar(client, cliente):
    sessao = client.session
    sessao["cliente_id"] = cliente.id
    sessao[MARCA] = marca_da_senha(cliente)
    sessao["cliente_nome"] = cliente.nome.split()[0] if cliente.nome else ""
    sessao.save()


@pytest.fixture
def logada(client, ana):
    _entrar(client, ana)
    return ana


def _pedido(cliente, produtos, status="pendente", itens=1, **extra):
    pedido = Pedido.objects.create(
        nome="Pessoa 1", telefone="00000000000", endereco="Rua Exemplo, 1", total=Decimal("10.00") * itens,
        cliente=cliente, status=status, **extra,
    )
    for n in range(itens):
        ItemPedido.objects.create(pedido=pedido, produto=produtos[n % len(produtos)], quantidade=n + 1, preco_unitario=Decimal("10.00"))
    return pedido


def _cartao(html, pedido):
    """O HTML do cartão do pedido (do <article id="pedido-N"> até o </article>)."""
    achado = re.search(rf'<article id="pedido-{pedido.id}".*?</article>', html, re.DOTALL)
    assert achado, f"cartão do pedido {pedido.id} não está na página"
    return achado.group(0)


def _html(client, caminho="/meus-pedidos/"):
    resposta = client.get(caminho)
    assert resposta.status_code == 200
    return resposta.content.decode()


# --- login: o erro fica dentro do cartão ---------------------------------------------------------

def test_erro_do_login_aparece_dentro_do_cartao_e_nao_em_messages(client, ana):
    resposta = client.post("/login/", {"email": EMAIL, "senha": "errada"})
    html = resposta.content.decode()

    assert re.search(r'<div id="erro-login"[^>]*role="alert"', html)
    assert ERRO_LOGIN in html
    assert "django-message" not in html
    assert list(get_messages(resposta.wsgi_request)) == []
    # O erro vem antes do formulário, dentro do mesmo cartão.
    assert html.index('id="erro-login"') < html.index('name="email"')


def test_login_mesmo_texto_para_email_inexistente_e_senha_errada(client, ana):
    erros = [client.post("/login/", {"email": email, "senha": "errada"}).context["erro"] for email in (EMAIL, "ninguem@exemplo.com")]
    assert erros == [ERRO_LOGIN, ERRO_LOGIN]


def test_login_bloqueado_mostra_a_mensagem_do_07_no_cartao(client, ana):
    for _ in range(5):
        client.post("/login/", {"email": EMAIL, "senha": "errada"})
    resposta = client.post("/login/", {"email": EMAIL, "senha": SENHA})
    html = resposta.content.decode()

    assert resposta.status_code == 200
    assert re.search(r'<div id="erro-login"[^>]*role="alert"[^>]*>.*?' + re.escape(BLOQUEADO), html, re.DOTALL)
    assert "django-message" not in html
    assert not client.session.get("cliente_id")


def test_login_devolve_o_email_digitado_e_nunca_a_senha(client, ana):
    html = client.post("/login/", {"email": EMAIL, "senha": "senha-secreta-123"}).content.decode()

    assert f'value="{EMAIL}"' in html
    assert "senha-secreta-123" not in html


def test_boas_vindas_continua_em_messages(client, ana):
    resposta = client.post("/login/", {"email": EMAIL, "senha": SENHA}, follow=True)
    html = resposta.content.decode()

    assert "Bem-vindo, Ana Paula Ribeiro!" in html
    assert 'class="django-message' in html


def test_login_limpo_nao_tem_aviso_de_erro(client):
    html = client.get("/login/").content.decode()
    assert "erro-login" not in html and 'role="alert"' not in html


# --- olho da senha e regras ao vivo -------------------------------------------------------------

def _olhos(html):
    return re.findall(r'<button type="button" class="olho hidden"[^>]*>', html)


@pytest.mark.parametrize("caminho,campos", [
    ("/login/", ["id_senha"]),
    ("/cadastro/", ["id_senha"]),
    ("/editar-conta/", ["id_senha_atual", "id_senha_nova"]),
])
def test_todo_campo_de_senha_tem_o_botao_do_olho_escondido_sem_js(client, logada, caminho, campos):
    html = _html(client, caminho)
    olhos = _olhos(html)

    assert len(olhos) == len(campos) == len(re.findall(r'type="password"', html))
    for olho, campo in zip(olhos, campos):
        assert 'data-acao="olho-senha"' in olho
        assert f'aria-controls="{campo}"' in olho
        assert 'aria-label="Mostrar senha"' in olho and 'aria-pressed="false"' in olho
    # type="button": clicar no olho nunca envia o formulário.
    assert all(olho.startswith('<button type="button"') for olho in olhos)


@pytest.mark.parametrize("caminho", ["/cadastro/", "/editar-conta/"])
def test_cadastro_e_editar_trazem_as_regras_da_senha(client, logada, caminho):
    html = _html(client, caminho)

    assert "Mínimo de 8 caracteres" in html and "Não é só números" in html
    assert 'data-regras' in html and 'data-acao="regras-senha"' in html
    # Sem JS a lista fica escondida e o texto simples continua à vista.
    assert re.search(r'<ul id="regras-senha" class="regras hidden"', html)
    assert re.search(r'<p id="ajuda-senha"[^>]*>Mínimo de 8 caracteres\.</p>', html)


def test_conta_js_so_carrega_em_login_cadastro_e_editar(client, logada):
    for caminho in ("/login/", "/cadastro/", "/editar-conta/"):
        assert "js/conta.js" in _html(client, caminho)
    for caminho in ("/minha-conta/", "/meus-pedidos/", "/"):
        assert "js/conta.js" not in _html(client, caminho)


def test_cadastro_continua_com_erro_por_campo(client):
    html = client.post("/cadastro/", {"nome": "", "email": "invalido", "telefone": "1", "senha": "123"}).content.decode()

    for campo in ("nome", "email", "telefone", "senha"):
        assert f'<p id="erro-{campo}" class="texto-erro" role="alert">' in html
        assert f'id="id_{campo}"' in html


def test_editar_continua_com_erro_de_senha_atual(client, logada):
    html = client.post("/editar-conta/", {"nome": "Ana Paula Ribeiro", "senha_atual": "errada", "senha_nova": "Girafa-Verde-88"}).content.decode()

    assert '<p id="erro-senha_atual" class="texto-erro" role="alert">Senha atual incorreta.</p>' in html


# --- minha conta ---------------------------------------------------------------------------------

@pytest.mark.parametrize("nome,iniciais", [
    ("Ana Paula Ribeiro", "AR"),
    ("Ana Ribeiro", "AR"),
    ("ana", "A"),
    ("  maria   da silva ", "MS"),
])
def test_iniciais_do_perfil(client, nome, iniciais):
    cliente = Cliente.objects.create(nome=nome, email=EMAIL, senha_hash="hash-ficticio")
    _entrar(client, cliente)

    resposta = client.get("/minha-conta/")
    assert resposta.context["iniciais"] == iniciais
    assert f'<div class="avatar" aria-hidden="true">{iniciais}</div>' in resposta.content.decode()


@pytest.mark.parametrize("status,esperado", [
    ([], "Ver seu histórico"),
    (["pendente"], "1 em andamento"),
    (["pendente", "em_entrega"], "2 em andamento"),
    (["confirmado", "entregue", "cancelado"], "1 em andamento"),
    (["entregue", "cancelado"], "Ver seu histórico"),
])
def test_atalho_meus_pedidos_conta_so_os_em_andamento(client, logada, produtos, status, esperado):
    for situacao in status:
        _pedido(logada, produtos, situacao)
    outra = Cliente.objects.create(nome="Pessoa 2", email="pessoa2@exemplo.com", senha_hash="hash-ficticio")
    _pedido(outra, produtos, "pendente")  # pedido de outra pessoa não conta
    _pedido(None, produtos, "pendente")  # pedido sem dono também não

    assert esperado in _html(client, "/minha-conta/")


def test_minha_conta_mostra_nao_informado_quando_vazio(client):
    cliente = Cliente.objects.create(nome="Ana", email=EMAIL, telefone="", endereco="", senha_hash="hash-ficticio")
    _entrar(client, cliente)
    html = _html(client, "/minha-conta/")

    assert html.count("Não informado") == 2


def test_minha_conta_mostra_os_dados(client, logada):
    html = _html(client, "/minha-conta/")

    assert "Ana Paula Ribeiro" in html and EMAIL in html
    assert "94900000000" in html and "Rua Exemplo, 1" in html
    assert 'href="/editar-conta/"' in html


def test_sair_e_formulario_post_com_csrf(client, logada):
    html = _html(client, "/minha-conta/")
    formularios = re.findall(r'<form method="post" action="/logout/"[^>]*>.*?</form>', html, re.DOTALL)

    assert len(formularios) == 2  # o do menu lateral (computador) e o botão "Sair da conta" (celular)
    assert all('name="csrfmiddlewaretoken"' in f and 'type="submit"' in f for f in formularios)
    assert client.get("/logout/").status_code == 405  # sair continua só por POST


# --- menu lateral --------------------------------------------------------------------------------

@pytest.mark.parametrize("caminho,atual,outro", [
    ("/minha-conta/", "Meus dados", "Meus pedidos"),
    ("/editar-conta/", "Meus dados", "Meus pedidos"),
    ("/meus-pedidos/", "Meus pedidos", "Meus dados"),
])
def test_menu_lateral_marca_o_item_da_pagina(client, logada, caminho, atual, outro):
    html = _html(client, caminho)
    menu = html[html.index('<nav aria-label="Minha conta"'):]
    menu = menu[:menu.index("</nav>")]

    assert "hidden lg:block" in menu  # só no computador
    atuais = re.findall(r'<a [^>]*aria-current="page"[^>]*>(?:<i[^>]*></i>)?([^<]+)</a>', menu)
    assert atuais == [atual]
    assert outro in menu and "Sair" in menu
    assert 'action="/logout/"' in menu and "csrfmiddlewaretoken" in menu


@pytest.mark.parametrize("caminho", ["/login/", "/cadastro/"])
def test_login_e_cadastro_nao_tem_menu_lateral(client, caminho):
    assert 'aria-label="Minha conta"' not in _html(client, caminho)


# --- meus pedidos: grupos, ordem e cartões ------------------------------------------------------

def test_separa_em_andamento_e_anteriores_pelos_5_status(client, logada, produtos):
    pedidos = {s: _pedido(logada, produtos, s) for s in ("pendente", "confirmado", "em_entrega", "entregue", "cancelado")}
    resposta = client.get("/meus-pedidos/")
    html = resposta.content.decode()

    em_andamento = [c["pedido"].status for c in resposta.context["em_andamento"]]
    anteriores = [c["pedido"].status for c in resposta.context["anteriores"]]
    assert sorted(em_andamento) == ["confirmado", "em_entrega", "pendente"]
    assert sorted(anteriores) == ["cancelado", "entregue"]
    # Na página, o título "Em andamento" vem antes dos três e "Anteriores" antes dos dois.
    posicao = {s: html.index(f'id="pedido-{p.id}"') for s, p in pedidos.items()}
    assert html.index("Em andamento") < min(posicao[s] for s in em_andamento)
    assert max(posicao[s] for s in em_andamento) < html.index("Anteriores") < min(posicao[s] for s in anteriores)


def test_cada_grupo_vai_do_mais_novo_para_o_mais_velho(client, logada, produtos):
    velho, meio, novo = (_pedido(logada, produtos, "pendente") for _ in range(3))
    # O mais antigo de todos (menor id) passa a ser o mais novo: a ordem vem da data, não do número.
    Pedido.objects.filter(id=velho.id).update(criado_em=timezone.now() + timedelta(hours=1))
    ent1, ent2 = (_pedido(logada, produtos, "entregue") for _ in range(2))
    Pedido.objects.filter(id=ent1.id).update(criado_em=timezone.now() + timedelta(hours=1))

    resposta = client.get("/meus-pedidos/")
    assert [c["pedido"].id for c in resposta.context["em_andamento"]] == [velho.id, novo.id, meio.id]
    assert [c["pedido"].id for c in resposta.context["anteriores"]] == [ent1.id, ent2.id]


def test_cancelado_fica_em_anteriores_sem_linha_de_progresso(client, logada, produtos):
    cancelado = _pedido(logada, produtos, "cancelado")
    andamento = _pedido(logada, produtos, "confirmado")
    html = _html(client)

    assert "Cancelado" in _cartao(html, cancelado) and "progresso" not in _cartao(html, cancelado)
    assert 'class="progresso"' in _cartao(html, andamento)
    assert "pedido-ativo" in _cartao(html, andamento) and "pedido-ativo" not in _cartao(html, cancelado)


def test_entregue_anterior_e_compacto_com_selo_itens_e_total(client, logada, produtos):
    pedido = _pedido(logada, produtos, "entregue", itens=2)
    cartao = _cartao(_html(client), pedido)

    assert "selo-ok" in cartao and "Entregue" in cartao and "progresso" not in cartao
    assert "1× Produto 1 · 2× Produto 2" in cartao and "R$ 20" in cartao


@pytest.mark.parametrize("itens,resumo", [
    (1, "1× Produto 1"),
    (2, "1× Produto 1 · 2× Produto 2"),
    (3, "1× Produto 1 · 2× Produto 2 · +1 item"),
    (4, "1× Produto 1 · 2× Produto 2 · +2 itens"),
])
def test_itens_resumidos_mostram_ate_dois_e_o_resto_como_mais_n(client, logada, produtos, itens, resumo):
    pedido = _pedido(logada, produtos, "pendente", itens=itens)

    assert resumo in _cartao(_html(client), pedido)


@pytest.mark.parametrize("status,texto,classe", [
    ("pendente", "Aguardando", "selo-pendente"),
    ("confirmado", "Confirmado", "selo-confirmado"),
    ("em_entrega", "Em entrega", "selo-entrega"),
    ("entregue", "Entregue", "selo-ok"),
    ("cancelado", "Cancelado", "selo-cancelado"),
])
def test_selo_de_cada_situacao_na_entrega(client, logada, produtos, status, texto, classe):
    pedido = _pedido(logada, produtos, status)
    cartao = _cartao(_html(client), pedido)

    assert re.search(rf'<span class="selo {classe}"><i class="ti [^"]+" aria-hidden="true"></i>{texto}</span>', cartao)


@pytest.mark.parametrize("status,texto", [("em_entrega", "Pronto para retirar"), ("entregue", "Retirado")])
def test_retirada_troca_o_texto_do_selo(client, logada, produtos, status, texto):
    pedido = _pedido(logada, produtos, status, forma_recebimento="retirada")
    cartao = _cartao(_html(client), pedido)

    assert re.search(rf'<span class="selo [^"]+"><i [^>]*></i>{texto}</span>', cartao)
    assert "Em entrega</span>" not in cartao and "Entregue</span>" not in cartao


def test_pix_agora_aguardando_mostra_ver_codigo_pix(client, logada, produtos):
    aguardando = _pedido(logada, produtos, "pendente", forma_pagamento="pix_agora")
    entregue = _pedido(logada, produtos, "entregue", forma_pagamento="pix_agora")
    dinheiro = _pedido(logada, produtos, "pendente", forma_pagamento="dinheiro")
    html = _html(client)

    assert "Ver código Pix" in _cartao(html, aguardando)
    assert f'href="/confirmacao/{aguardando.id}/"' in _cartao(html, aguardando)
    assert "Ver código Pix" not in _cartao(html, entregue)
    assert "Ver código Pix" not in _cartao(html, dinheiro)


def test_sem_pedidos_mostra_o_cartao_vazio(client, logada):
    resposta = client.get("/meus-pedidos/")
    html = resposta.content.decode()

    assert "Nenhum pedido ainda" in html and "Ver produtos" in html and 'href="/produtos/"' in html
    assert "Em andamento" not in html and "Anteriores" not in html
    assert resposta.context["sem_pedidos"]


def test_so_em_andamento_nao_mostra_o_titulo_anteriores(client, logada, produtos):
    _pedido(logada, produtos, "pendente")
    html = _html(client)

    assert "Em andamento" in html and "Anteriores" not in html and "Nenhum pedido ainda" not in html


def test_nunca_aparecem_pedidos_de_outro_cliente_nem_sem_cliente(client, logada, produtos):
    meu = _pedido(logada, produtos, "entregue")
    outra = Cliente.objects.create(nome="Pessoa 2", email="pessoa2@exemplo.com", senha_hash="hash-ficticio")
    alheios = [_pedido(outra, produtos, s) for s in ("pendente", "entregue")] + [_pedido(None, produtos, s) for s in ("pendente", "cancelado")]
    html = _html(client)

    assert f'id="pedido-{meu.id}"' in html
    assert all(f'id="pedido-{p.id}"' not in html for p in alheios)


# --- paginação dos anteriores --------------------------------------------------------------------

def _doze_anteriores(cliente, produtos):
    pedidos = [_pedido(cliente, produtos, "entregue") for _ in range(12)]
    return list(reversed(pedidos))  # do mais novo para o mais velho


def test_anteriores_vem_10_por_pagina(client, logada, produtos):
    pedidos = _doze_anteriores(logada, produtos)

    pagina1 = client.get("/meus-pedidos/")
    assert [c["pedido"].id for c in pagina1.context["anteriores"]] == [p.id for p in pedidos[:10]]
    html1 = pagina1.content.decode()
    assert 'href="?pagina=2"' in html1 and "Próximos" in html1 and "Página 1 de 2" in html1
    assert "Anteriores</a>" not in html1  # na primeira página não há "voltar"

    pagina2 = client.get("/meus-pedidos/?pagina=2")
    assert [c["pedido"].id for c in pagina2.context["anteriores"]] == [p.id for p in pedidos[10:]]
    html2 = pagina2.content.decode()
    assert 'href="?pagina=1"' in html2 and "Anteriores</a>" in html2 and "Próximos" not in html2


@pytest.mark.parametrize("pagina", ["abc", "0", "-1", "99", "", "1.5", "2" * 40])
def test_pagina_invalida_nao_da_erro_500(client, logada, produtos, pagina):
    _doze_anteriores(logada, produtos)

    resposta = client.get("/meus-pedidos/", {"pagina": pagina})
    assert resposta.status_code == 200
    assert len(resposta.context["anteriores"]) in (2, 10)


def test_ate_10_anteriores_nao_tem_paginacao(client, logada, produtos):
    for _ in range(10):
        _pedido(logada, produtos, "entregue")

    assert "Próximos" not in _html(client) and "Páginas dos pedidos anteriores" not in _html(client)


def test_em_andamento_aparece_em_todas_as_paginas(client, logada, produtos):
    andamento = _pedido(logada, produtos, "pendente")
    _doze_anteriores(logada, produtos)

    assert f'id="pedido-{andamento.id}"' in _html(client, "/meus-pedidos/?pagina=2")


# --- atualização automática só onde precisa -------------------------------------------------------

@pytest.mark.parametrize("status", ["pendente", "confirmado", "em_entrega"])
def test_cartao_em_andamento_se_atualiza_a_cada_15s(client, logada, produtos, status):
    pedido = _pedido(logada, produtos, status)
    cartao = _cartao(_html(client), pedido)

    assert f'hx-get="/status/{pedido.id}/"' in cartao
    assert 'hx-trigger="every 15s"' in cartao and 'hx-swap="outerHTML"' in cartao


@pytest.mark.parametrize("status", ["entregue", "cancelado"])
def test_cartao_entregue_ou_cancelado_nao_tem_nenhum_atributo_hx(client, logada, produtos, status):
    pedido = _pedido(logada, produtos, status)

    assert "hx-" not in _cartao(_html(client), pedido)


def test_status_de_pedido_entregue_devolve_cartao_sem_hx_trigger_e_a_atualizacao_para(client, logada, produtos):
    pedido = _pedido(logada, produtos, "em_entrega")
    antes = client.get(f"/status/{pedido.id}/").content.decode()
    assert 'hx-trigger="every 15s"' in antes and "Em entrega" in antes

    Pedido.objects.filter(id=pedido.id).update(status="entregue")
    depois = client.get(f"/status/{pedido.id}/").content.decode()
    assert "Entregue" in depois and "hx-" not in depois and "progresso" not in depois


def test_status_continua_dando_404_para_pedido_de_outro_cliente(client, logada, produtos):
    outra = Cliente.objects.create(nome="Pessoa 2", email="pessoa2@exemplo.com", senha_hash="hash-ficticio")

    assert client.get(f"/status/{_pedido(outra, produtos).id}/").status_code == 404
    assert client.get(f"/status/{_pedido(None, produtos).id}/").status_code == 404


# --- consultas ao banco --------------------------------------------------------------------------

def _consultas_com(client, cliente, produtos, em_andamento, anteriores):
    Pedido.objects.filter(cliente=cliente).delete()
    for _ in range(em_andamento):
        _pedido(cliente, produtos, "confirmado", itens=2)
    for _ in range(anteriores):
        _pedido(cliente, produtos, "entregue", itens=2)
    with CaptureQueriesContext(connection) as consultas:
        assert client.get("/meus-pedidos/").status_code == 200
    return len(consultas)


def test_numero_de_consultas_nao_cresce_com_a_quantidade_de_pedidos(client, logada, produtos):
    com_3 = _consultas_com(client, logada, produtos, 1, 2)    # 3 pedidos de 2 itens
    com_12 = _consultas_com(client, logada, produtos, 2, 10)  # 12 pedidos de 2 itens
    com_30 = _consultas_com(client, logada, produtos, 5, 25)  # 30 pedidos (anteriores paginados)

    assert com_3 == com_12 == com_30
    # Antes do R4 eram 13 consultas com 3 pedidos e 40 com 12 (uma consulta por pedido e por item).
    assert com_3 < 13


def test_status_nao_faz_consulta_por_item(client, logada, produtos):
    pequeno = _pedido(logada, produtos, "pendente", itens=1)
    grande = _pedido(logada, produtos, "pendente", itens=4)
    client.get(f"/status/{pequeno.id}/")  # esquenta a sessão
    contagens = []
    for pedido in (pequeno, grande):
        with CaptureQueriesContext(connection) as consultas:
            assert client.get(f"/status/{pedido.id}/").status_code == 200
        contagens.append(len(consultas))

    assert contagens[0] == contagens[1]


# --- templates e JS ------------------------------------------------------------------------------

TEMPLATES_REESCRITOS = [
    "clientes/login.html", "clientes/cadastro.html", "clientes/minha_conta.html", "clientes/editar_conta.html",
    "clientes/partials/menu_conta.html", "pedidos/meus_pedidos.html", "pedidos/partials/pedido_card.html",
]


@pytest.mark.parametrize("arquivo", TEMPLATES_REESCRITOS)
def test_templates_reescritos_sem_style_inline_nem_script_nem_evento(arquivo):
    texto = (RAIZ / "templates" / arquivo).read_text(encoding="utf-8")

    assert not re.search(r"\sstyle\s*=", texto)
    assert "<script" not in texto.replace('<script src="{% static', "")
    assert not re.search(r"\son(click|change|input|submit)\s*=", texto)


def test_conta_js_nao_tem_sintaxe_de_template():
    texto = (RAIZ / "static" / "js" / "conta.js").read_text(encoding="utf-8")

    assert "{{" not in texto and "{%" not in texto
