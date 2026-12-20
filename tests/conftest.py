import pytest


@pytest.fixture(autouse=True)
def _hash_rapido_nos_testes(settings):
    # MD5 e inseguro, mas muito mais rapido: so vale dentro dos testes.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def _sem_redirecionar_para_https(settings):
    # O cliente de teste fala http, e no CI (DEBUG=False) tudo viraria redirecionamento para https.
    # O redirecionamento tem teste próprio em test_login_seguranca.py.
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def pix_ligado(settings):
    # Chave, nome e cidade FALSOS, só para os testes.
    settings.LOJA = {
        **settings.LOJA,
        "pix": {"chave": "chave-falsa-de-teste", "nome": "Loja de Teste", "cidade": "Cidade Teste"},
    }


@pytest.fixture
def estaticos_simples(settings):
    # Em producao os estaticos usam manifesto (precisa de collectstatic antes).
    # Nos testes de tela usamos o armazenamento simples para o {% static %} nao exigir o manifesto.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
