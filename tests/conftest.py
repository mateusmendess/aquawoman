import pytest


@pytest.fixture(autouse=True)
def _hash_rapido_nos_testes(settings):
    # MD5 e inseguro, mas muito mais rapido: so vale dentro dos testes.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def estaticos_simples(settings):
    # Em producao os estaticos usam manifesto (precisa de collectstatic antes).
    # Nos testes de tela usamos o armazenamento simples para o {% static %} nao exigir o manifesto.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
