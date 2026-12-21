from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

# A mesma regra de telefone do checkout, para as duas telas nunca discordarem.
from apps.pedidos.models import Pedido
from apps.pedidos.views import (
    LIMITES_ENDERECO, STATUS_EM_ANDAMENTO, _telefone_valido, contexto_endereco, ler_endereco_novo,
)

from .limite import MENSAGEM_BLOQUEADO, apagar_velhas, bloqueado, limpar_falhas, registrar_falha
from .models import Cliente, TentativaLogin
from .sessao import entrar_na_conta, login_cliente_required, primeiro_nome

ERRO_LOGIN = 'E-mail ou senha incorretos.'
ERRO_EMAIL_REPETIDO = 'Este email já está cadastrado.'
# Conferido quando o e-mail não existe, para a resposta demorar o mesmo que com a senha errada.
HASH_DE_MENTIRA = make_password('senha-de-mentira')


def _texto(post, campo):
    # O PostgreSQL recusa o caractere nulo (daria erro 500).
    return post.get(campo, '').replace('\x00', '').strip()


def _validar_dados(nome, telefone):
    erros = {}
    max_nome = Cliente._meta.get_field('nome').max_length
    max_telefone = Cliente._meta.get_field('telefone').max_length
    if not nome:
        erros['nome'] = 'Informe seu nome.'
    elif len(nome) > max_nome:
        erros['nome'] = f'O nome pode ter no máximo {max_nome} caracteres.'
    if telefone and (not _telefone_valido(telefone) or len(telefone) > max_telefone):
        erros['telefone'] = 'Confira o telefone: use o DDD e o número, como (94) 9 0000-0000.'
    return erros


def _erro_da_senha(senha, nome, email):
    """Mensagem de erro da senha nova, ou '' se ela serve."""
    # Usuário que nunca é salvo: só leva o nome e o e-mail para a regra "senha parecida com os seus dados".
    pessoa = get_user_model()(first_name=nome, email=email)
    try:
        validate_password(senha, pessoa)
    except ValidationError as erro:
        return ' '.join(erro.messages)
    return ''


@never_cache
def cadastro(request):
    if request.method != 'POST':
        return render(request, 'clientes/cadastro.html')

    valores = {
        'nome': _texto(request.POST, 'nome'),
        'email': _texto(request.POST, 'email').lower(),
        'telefone': _texto(request.POST, 'telefone'),
    }
    senha = request.POST.get('senha', '')

    erros = _validar_dados(valores['nome'], valores['telefone'])
    try:
        Cliente._meta.get_field('email').clean(valores['email'], None)
    except ValidationError:
        erros['email'] = 'Informe um e-mail válido.'
    else:
        if Cliente.objects.filter(email__iexact=valores['email']).exists():
            erros['email'] = ERRO_EMAIL_REPETIDO
    erro_senha = _erro_da_senha(senha, valores['nome'], valores['email'])
    if erro_senha:
        erros['senha'] = erro_senha

    if not erros:
        try:
            with transaction.atomic():
                cliente = Cliente.objects.create(**valores, senha_hash=make_password(senha))
        except IntegrityError:  # dois cadastros iguais no mesmo instante
            erros['email'] = ERRO_EMAIL_REPETIDO
    if erros:
        return render(request, 'clientes/cadastro.html', {'valores': valores, 'erros': erros})

    entrar_na_conta(request, cliente)
    messages.success(request, f'Bem-vindo, {cliente.nome}!')
    return redirect('/')


@never_cache
def login_view(request):
    if request.method != 'POST':
        return render(request, 'clientes/login.html')

    email = _texto(request.POST, 'email').lower()
    apagar_velhas()
    if bloqueado(request, email, TentativaLogin.LOJA):
        return render(request, 'clientes/login.html', {'email': email, 'erro': MENSAGEM_BLOQUEADO})

    cliente = Cliente.objects.filter(email__iexact=email).first()
    senha_certa = check_password(request.POST.get('senha', ''), cliente.senha_hash if cliente else HASH_DE_MENTIRA)
    if cliente is None or not senha_certa:
        registrar_falha(request, email, TentativaLogin.LOJA)
        return render(request, 'clientes/login.html', {'email': email, 'erro': ERRO_LOGIN})

    limpar_falhas(email, TentativaLogin.LOJA)
    entrar_na_conta(request, cliente)
    messages.success(request, f'Bem-vindo, {cliente.nome}!')
    destino = request.session.pop('next', '/')
    if not url_has_allowed_host_and_scheme(destino, {request.get_host()}, require_https=request.is_secure()):
        destino = '/'
    return redirect(destino)


def _iniciais(nome):
    """Primeira letra do primeiro nome e da última palavra ("Ana Paula Ribeiro" = "AR"); nome de uma palavra, só uma letra."""
    palavras = nome.split()
    if not palavras:
        return ''
    return (palavras[0][0] + (palavras[-1][0] if len(palavras) > 1 else '')).upper()


@login_cliente_required
def minha_conta(request):
    cliente = request.cliente
    em_andamento = Pedido.objects.filter(cliente=cliente, status__in=STATUS_EM_ANDAMENTO).count()
    return render(request, 'clientes/minha_conta.html', {
        'cliente': cliente,
        'iniciais': _iniciais(cliente.nome),
        'pedidos_em_andamento': em_andamento,
    })


@require_POST
def logout_view(request):
    request.session.flush()
    messages.success(request, 'Você saiu da conta.')
    return redirect('/')


def _render_editar(request, cliente, valores, erros=None, endereco=None, escolha=None):
    """`endereco`: campos do componente como foram digitados; `escolha`: o que ele mostra (salvo, novo ou removido)."""
    erros = erros or {}
    em_branco = {campo: '' for campo in (*LIMITES_ENDERECO, 'latitude', 'longitude')}
    endereco = endereco or {**em_branco, 'cidade': settings.LOJA['cidade']}
    return render(request, 'clientes/editar_conta.html', {
        'cliente': cliente, 'valores': valores, 'erros': erros,
        'endereco_componente': contexto_endereco(cliente, endereco, erros),
        'escolha_endereco': escolha or ('salvo' if cliente.endereco.strip() else ''),
    })


@login_cliente_required
def editar_conta(request):
    cliente: Cliente = request.cliente
    if request.method != 'POST':
        return _render_editar(request, cliente, cliente)

    valores = {campo: _texto(request.POST, campo) for campo in ('nome', 'telefone')}
    senha_nova = request.POST.get('senha_nova', '')

    erros = _validar_dados(valores['nome'], valores['telefone'])
    if senha_nova:
        if not check_password(request.POST.get('senha_atual', ''), cliente.senha_hash):
            erros['senha_atual'] = 'Senha atual incorreta.'
        else:
            erro_senha = _erro_da_senha(senha_nova, valores['nome'], cliente.email)
            if erro_senha:
                erros['senha_nova'] = erro_senha

    # Endereço: remover, trocar (algum campo preenchido) ou, sem nada disso, deixar como está.
    escolha, digitado, novo = None, None, {}
    if 'remover_endereco' in request.POST:
        escolha, novo = 'removido', {'endereco': '', 'latitude': None, 'longitude': None}
    elif any(_texto(request.POST, campo) for campo in ('rua', 'numero', 'bairro')):
        escolha = 'novo'
        digitado, novo, erros_do_endereco = ler_endereco_novo(request.POST)
        erros.update(erros_do_endereco)
    if erros:
        return _render_editar(request, cliente, valores, erros, digitado, escolha)

    cliente.nome = valores['nome']
    cliente.telefone = valores['telefone'] or cliente.telefone  # vazio mantém o que já estava
    campos = ['nome', 'telefone', *novo]
    for campo, valor in novo.items():  # o texto e o ponto mudam sempre juntos
        setattr(cliente, campo, valor)
    if senha_nova:
        cliente.senha_hash = make_password(senha_nova)
        campos.append('senha_hash')
    cliente.save(update_fields=campos)

    # A sessão só muda depois de salvar. Senha nova: as outras sessões caem, esta continua com a marca nova.
    if senha_nova:
        entrar_na_conta(request, cliente)
    else:
        request.session['cliente_nome'] = primeiro_nome(cliente)
    messages.success(request, 'Dados atualizados com sucesso!')
    return redirect('clientes:minha_conta')
