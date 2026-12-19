"""Plugin do pytest (carregado cedo, via addopts): define variaveis de ambiente FALSAS.

Precisa rodar ANTES de o pytest-django ler core.settings, que exige SECRET_KEY.
"""
import os

# Valores FALSOS, so para os testes. Definidos antes de o Django ler as configuracoes
# (load_dotenv nao sobrescreve o que ja esta no ambiente, entao o .env local nao vaza para ca).
os.environ.setdefault("SECRET_KEY", "chave-falsa-so-para-testes")
# Pix vazio: cada teste liga com a fixture pix_ligado (tests/conftest.py).
os.environ["PIX_CHAVE"] = ""
os.environ["PIX_NOME_RECEBEDOR"] = ""
os.environ["PIX_CIDADE"] = ""
os.environ.setdefault("RESEND_API_KEY", "chave-falsa-resend")
os.environ.setdefault("CLOUDINARY_CLOUD_NAME", "nome-falso")
os.environ.setdefault("CLOUDINARY_API_KEY", "chave-falsa-cloudinary")
os.environ.setdefault("CLOUDINARY_API_SECRET", "segredo-falso-cloudinary")
