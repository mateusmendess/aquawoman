"""Limite de tentativas de login, da loja e do /admin/ (pedido 07). Guardado no banco: sobrevive a deploy."""
import ipaddress
import unicodedata
from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.utils import timezone

from .models import TentativaLogin

JANELA = timedelta(minutes=15)
FALHAS_POR_EMAIL = 5
FALHAS_POR_IP = 20
GUARDAR_POR = timedelta(days=1)
MENSAGEM_BLOQUEADO = 'Muitas tentativas. Tente de novo em 15 minutos.'


def _chave(texto):
    """Uma chave só para as variações do mesmo login (maiúsculas, espaços, letras "parecidas" do Unicode)."""
    texto = unicodedata.normalize('NFKC', texto.replace('\x00', '')).upper().lower().strip()
    return texto[:TentativaLogin._meta.get_field('email').max_length]


def ip_do_visitante(request):
    """IP real, do cabeçalho X-Real-IP, que o proxy do Railway sempre sobrescreve (o visitante não o forja).

    Sem cabeçalho válido devolve None (só vale o limite por e-mail). Não usamos o REMOTE_ADDR: atrás do proxy
    ele é igual para todo mundo, e o limite trancaria a loja inteira.
    """
    try:
        ip = ipaddress.ip_address(request.headers.get('X-Real-IP', '').strip())
    except ValueError:
        return None
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        # Uma casa recebe um bloco /64 inteiro de IPv6: conta o bloco, não cada endereço.
        return str(ipaddress.ip_network((int(ip), 64), strict=False).network_address)
    return str(ip)


def _estourou(tentativas, maximo, agora):
    """As últimas `maximo` falhas couberam em 15 minutos, e a última delas foi há menos de 15 minutos?"""
    datas = list(tentativas.order_by('-quando').values_list('quando', flat=True)[:maximo])
    return len(datas) == maximo and agora - datas[0] < JANELA and datas[0] - datas[-1] < JANELA


def bloqueado(request, login, origem):
    agora = timezone.now()
    if _estourou(TentativaLogin.objects.filter(origem=origem, email=_chave(login)), FALHAS_POR_EMAIL, agora):
        return True
    ip = ip_do_visitante(request)
    return ip is not None and _estourou(TentativaLogin.objects.filter(ip=ip), FALHAS_POR_IP, agora)


def registrar_falha(request, login, origem):
    TentativaLogin.objects.create(
        email=_chave(login), ip=ip_do_visitante(request), origem=origem, quando=timezone.now()
    )


def limpar_falhas(login, origem):
    TentativaLogin.objects.filter(origem=origem, email=_chave(login)).delete()


def apagar_velhas():
    TentativaLogin.objects.filter(quando__lt=timezone.now() - GUARDAR_POR).delete()


def limitar_login_admin(view):
    """Põe o mesmo limite em volta da tela de login do admin do Django, sem mudar a tela."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method != 'POST':
            return view(request, *args, **kwargs)

        apagar_velhas()
        usuario = request.POST.get('username', '')
        if bloqueado(request, usuario, TentativaLogin.ADMIN):
            messages.error(request, MENSAGEM_BLOQUEADO)
            request.method = 'GET'  # só mostra o formulário: a senha nem é conferida
            return view(request, *args, **kwargs)

        resposta = view(request, *args, **kwargs)
        if resposta.status_code == 302:  # entrou
            limpar_falhas(usuario, TentativaLogin.ADMIN)
        elif usuario.strip() and request.POST.get('password'):
            registrar_falha(request, usuario, TentativaLogin.ADMIN)
        return resposta
    return wrapper
