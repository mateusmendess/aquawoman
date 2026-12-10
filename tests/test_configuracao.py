import importlib
import importlib.util
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.urls import clear_url_caches

SETTINGS_PY = Path(__file__).resolve().parent.parent / "core" / "settings.py"


def _importar_settings_novo():
    """Executa core/settings.py do zero, sem mexer no modulo ja carregado."""
    spec = importlib.util.spec_from_file_location("settings_de_teste", SETTINGS_PY)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def sem_dotenv(monkeypatch):
    # Impede o load_dotenv de reler um .env local e "devolver" a variavel que o teste removeu.
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)


def test_settings_carregam_com_secret_key(monkeypatch, sem_dotenv):
    monkeypatch.setenv("SECRET_KEY", "chave-falsa-de-teste")
    assert _importar_settings_novo().SECRET_KEY == "chave-falsa-de-teste"


def test_sem_secret_key_o_app_recusa_subir(monkeypatch, sem_dotenv):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        _importar_settings_novo()


@pytest.mark.parametrize("valor", ["", "   "])
def test_secret_key_vazia_o_app_recusa_subir(monkeypatch, sem_dotenv, valor):
    monkeypatch.setenv("SECRET_KEY", valor)
    with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
        _importar_settings_novo()


def test_check_roda_sem_mp_access_token(settings, monkeypatch):
    settings.MP_ACCESS_TOKEN = None
    # Forca o Django a importar de novo as views de pagamento (onde o SDK era criado).
    for nome in ("apps.pagamentos.views", "apps.pagamentos.urls", "core.urls"):
        monkeypatch.delitem(sys.modules, nome, raising=False)
    clear_url_caches()
    try:
        call_command("check")
    finally:
        clear_url_caches()


def test_collectstatic_roda_em_pasta_vazia(settings, tmp_path):
    # Regressao do PR #2: o collectstatic (com o armazenamento real de producao) nao pode
    # depender de a pasta staticfiles existir no Git.
    destino = tmp_path / "staticfiles"
    settings.STATIC_ROOT = destino
    call_command("collectstatic", "--noinput", verbosity=0)
    assert destino.is_dir()
    assert any(destino.iterdir())
