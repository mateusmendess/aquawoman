import importlib
import importlib.util
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command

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


def test_pix_vem_das_variaveis_de_ambiente(monkeypatch, sem_dotenv):
    monkeypatch.setenv("PIX_CHAVE", " chave-falsa ")
    monkeypatch.setenv("PIX_NOME_RECEBEDOR", "Loja de Teste")
    monkeypatch.delenv("PIX_CIDADE", raising=False)
    assert _importar_settings_novo().LOJA["pix"] == {"chave": "chave-falsa", "nome": "Loja de Teste", "cidade": ""}


def test_collectstatic_roda_em_pasta_vazia(settings, tmp_path):
    # Regressao do PR #2: o collectstatic (com o armazenamento real de producao) nao pode
    # depender de a pasta staticfiles existir no Git.
    destino = tmp_path / "staticfiles"
    settings.STATIC_ROOT = destino
    call_command("collectstatic", "--noinput", verbosity=0)
    assert destino.is_dir()
    # O manifesto dá os nomes com hash; vem só do STORAGES (o STATICFILES_STORAGE antigo saiu no pedido 07).
    assert (destino / "staticfiles.json").is_file()
