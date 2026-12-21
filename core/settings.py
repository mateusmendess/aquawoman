from pathlib import Path
from dotenv import load_dotenv
import os
import cloudinary  # noqa: F401 (mantido: era importado aqui antes)
import dj_database_url
from django.core.exceptions import ImproperlyConfigured

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.getenv('SECRET_KEY')
if not SECRET_KEY or not SECRET_KEY.strip():
    raise ImproperlyConfigured(
        'A variável de ambiente SECRET_KEY não está definida (ou está vazia). '
        'Defina-a no .env (veja o .env.example) ou nas variáveis do servidor.'
    )

DEBUG = os.getenv('DEBUG', 'False') == 'True'

ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', 'localhost').split(',')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    # staticfiles ANTES de cloudinary_storage: o collectstatic do cloudinary_storage
    # nao copia os arquivos estaticos (usamos WhiteNoise para eles).
    'django.contrib.staticfiles',
    'cloudinary_storage',
    'django.contrib.sitemaps',

    # Apps do projeto
    'apps.produtos',
    'apps.pedidos',
    'apps.clientes',
    'apps.dashboard',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'apps.clientes.middleware.ClienteDaSessaoMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.pedidos.context_processors.carrinho_quantidade',
                'apps.produtos.context_processors.loja_e_categorias',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'

DATABASES = {
    'default': dj_database_url.config(
        default=f'sqlite:///{BASE_DIR / "db.sqlite3"}',
        conn_max_age=600,
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Belem'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Produção
if not DEBUG:
    ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', '').split(',')

    # HTTPS: o proxy do Railway sempre manda este cabeçalho (docs.railway.com, "Specs & Limits").
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # HSTS: o navegador só aceita https por este tempo. Começa em 1 dia; subir para 1 ano (31536000) depois de
    # uma semana no ar sem problema (pedido 14). Sem subdomínios nem preload: o domínio é do railway.app.
    SECURE_HSTS_SECONDS = 86400

origins = os.getenv('CSRF_TRUSTED_ORIGINS', '')
CSRF_TRUSTED_ORIGINS = [o for o in origins.split(',') if o]

# URL do site
SITE_URL = os.getenv('SITE_URL', 'http://127.0.0.1:8000')

# Email
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 465
EMAIL_USE_SSL = True
EMAIL_USE_TLS = False
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD')
EMAIL_DESTINATARIO = os.getenv('EMAIL_DESTINATARIO')
DEFAULT_FROM_EMAIL = os.getenv('EMAIL_HOST_USER')
EMAIL_TIMEOUT = 10

# Resend
RESEND_API_KEY = os.getenv('RESEND_API_KEY')

# Cloudinary
CLOUDINARY_STORAGE = {
    'CLOUD_NAME': os.getenv('CLOUDINARY_CLOUD_NAME'),
    'API_KEY': os.getenv('CLOUDINARY_API_KEY'),
    'API_SECRET': os.getenv('CLOUDINARY_API_SECRET'),
}

STORAGES = {
    "default": {
        "BACKEND": "cloudinary_storage.storage.MediaCloudinaryStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# O navegador manda só o domínio (nunca o caminho da página) para outros sites. O padrão do Django, "same-origin",
# não manda nada, e a chave do Google Maps presa ao domínio recusaria o mapa.
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

# Google Maps (pedido R3c). Faltando uma delas, o endereço é digitado sem mapa.
# A do navegador só desenha o mapa e aparece na página; a do servidor nunca sai do Django.
GOOGLE_MAPS_CHAVE_NAVEGADOR = os.getenv('GOOGLE_MAPS_CHAVE_NAVEGADOR', '').strip()
GOOGLE_MAPS_CHAVE_SERVIDOR = os.getenv('GOOGLE_MAPS_CHAVE_SERVIDOR', '').strip()

# Dados da loja num lugar só (pedido R2). Os templates leem por {{ LOJA.x }} (context processor
# apps/produtos/context_processors.py); nenhum telefone nem link de WhatsApp fica escrito à mão.
LOJA = {
    'nome': 'Aquawoman',
    'whatsapp_numero': '5594984000463',
    'telefone_exibicao': '(94) 98400-0463',
    'endereco_retirada': 'Av. dos Ipês, nº 4 — Parauapebas',
    'cidade': 'Parauapebas',
    # True: endereço de outra cidade é recusado. False: é aceito, com o aviso de combinar a entrega.
    'entrega_so_na_cidade': True,
    # Ponto da loja: centro do mapa de endereço, preferência da busca e link "Como chegar".
    'latitude': -6.066532,
    'longitude': -49.866094,
    # "Pix agora" (pedido R3a). Sem as três variáveis a opção não aparece no checkout.
    'pix': {
        'chave': os.getenv('PIX_CHAVE', '').strip(),
        'nome': os.getenv('PIX_NOME_RECEBEDOR', '').strip(),
        'cidade': os.getenv('PIX_CIDADE', '').strip(),
    },
}
