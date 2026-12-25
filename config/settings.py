"""Configuração do Django. Valores por ambiente vêm de config/ambiente.py."""

from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from config.ambiente import AMBIENTE, PASTA_DADOS, conferir_central, ler, ligado, lista

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = AMBIENTE == "dev" and ligado("FIN_DEPURAR")
SECRET_KEY = ler("FIN_CHAVE_SECRETA")
CHAVE_COMPROVANTES = ler("FIN_CHAVE_COMPROVANTES")
HTTPS = ligado("FIN_HTTPS")
ALLOWED_HOSTS = lista("FIN_ENDERECOS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS] if HTTPS else []

# Caminho quando o sistema divide o domínio com outros sites, como "/financas". Vazio: a raiz.
_caminho = ler("FIN_PREFIXO", "").strip("/")
PREFIXO = f"/{_caminho}" if _caminho else ""
FORCE_SCRIPT_NAME = PREFIXO or None
# Exigido no primeiro cadastro quando o sistema está exposto na internet.
CODIGO_INSTALACAO = ler("FIN_CODIGO_INSTALACAO", "")
if HTTPS and not CODIGO_INSTALACAO:
    raise ImproperlyConfigured("Com FIN_HTTPS=1, defina FIN_CODIGO_INSTALACAO.")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "apps.nucleo",
    "apps.auditoria",
    "apps.contas",
    "apps.categorias",
    "apps.caixa",
    "apps.receitas",
    "apps.cartoes",
    "apps.familia",
    "apps.orcamento",
    "apps.planejamento",
    "apps.alertas",
    "apps.reservas",
    "apps.investimentos",
    "apps.sobras",
    "apps.graficos",
    "apps.relatorios",
    "apps.importacao",
    "apps.recorrencias",
    "apps.despesas",
    "apps.comprovantes",
    "apps.copias",
    "apps.privacidade",
    "apps.assinaturas",
    "apps.central",
]
MIDDLEWARE = [
    "apps.nucleo.middleware.IdentificadorDaRequisicao",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.nucleo.middleware.CabecalhosDeSeguranca",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.nucleo.isolamento.IsolamentoEntreContas",
    # Nega por padrão: toda rota exige login, salvo as marcadas como públicas.
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.assinaturas.middleware.AssinaturaEmDia",
    "apps.central.middleware.PlanoEmDia",
    "apps.caixa.middleware.PrimeiroAcesso",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.nucleo.contexto.ambiente",
            ]
        },
    }
]


def _conexao(usuario: str, senha: str) -> dict:
    return {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": ler("FIN_BANCO_SERVIDOR", "127.0.0.1"),
        "PORT": ler("FIN_BANCO_PORTA"),
        "NAME": ler("FIN_BANCO_NOME"),
        "USER": usuario,
        "PASSWORD": senha,
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {"connect_timeout": 5, "options": "-c lock_timeout=5s"},
    }


DATABASES = {"default": _conexao(ler("FIN_BANCO_USUARIO"), ler("FIN_BANCO_SENHA"))}
if ligado("FIN_DONO"):
    DATABASES["dono"] = _conexao(ler("FIN_DONO_USUARIO"), ler("FIN_DONO_SENHA"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Autenticação e sessão ---
AUTH_USER_MODEL = "contas.Usuario"
LOGIN_URL = "contas:entrar"
LOGIN_REDIRECT_URL = "nucleo:inicio"
PASSWORD_HASHERS = ["apps.contas.senhas.Argon2id"]
_VALIDADOR = "django.contrib.auth.password_validation"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"{_VALIDADOR}.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": f"{_VALIDADOR}.CommonPasswordValidator"},
    {
        "NAME": f"{_VALIDADOR}.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("email", "nome")},
    },
    {"NAME": "apps.contas.senhas.ValidadorTamanhoMaximo"},
]
PASSWORD_RESET_TIMEOUT = 30 * 60
SESSION_ENGINE = "apps.contas.sessoes"
SESSION_COOKIE_AGE = int(timedelta(hours=12).total_seconds())
SESSAO_INATIVIDADE = timedelta(minutes=30)
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
# "__Host-" exige o caminho "/". Em domínio dividido, o cookie só vai para o nosso caminho.
_MARCA = "__Secure-" if PREFIXO else "__Host-"
SESSION_COOKIE_PATH = CSRF_COOKIE_PATH = f"{PREFIXO}/"
# Cookies de localhost valem para todas as portas: o nome separa os ambientes.
SESSION_COOKIE_NAME = f"{_MARCA}sessao" if HTTPS else f"fin_sessao_{AMBIENTE}"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_NAME = f"{_MARCA}csrf" if HTTPS else f"fin_csrf_{AMBIENTE}"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = HTTPS
CSRF_FAILURE_VIEW = "apps.nucleo.views.falha_csrf"
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

# --- E-mail, só para o link de nova senha. Sem servidor, o recurso fica desligado ---
EMAIL_HOST = ler("FIN_EMAIL_SERVIDOR", "")
EMAIL_PORT = int(ler("FIN_EMAIL_PORTA", "") or 465)
EMAIL_HOST_USER = ler("FIN_EMAIL_USUARIO", "")
EMAIL_HOST_PASSWORD = ler("FIN_EMAIL_SENHA", "")
DEFAULT_FROM_EMAIL = ler("FIN_EMAIL_REMETENTE", "")
EMAIL_USE_SSL = EMAIL_PORT == 465
EMAIL_USE_TLS = not EMAIL_USE_SSL
EMAIL_TIMEOUT = 15
EMAIL_LIGADO = bool(EMAIL_HOST and EMAIL_HOST_PASSWORD and DEFAULT_FROM_EMAIL)

# --- Cobrança pelo Mercado Pago. Sem as duas chaves, o recurso não existe e ninguém paga ---
MP_TOKEN = ler("FIN_MP_TOKEN", "")
MP_SEGREDO = ler("FIN_MP_SEGREDO", "")
COBRANCA_LIGADA = bool(MP_TOKEN and MP_SEGREDO)

# --- Painel central: cadastra os clientes e cuida do plano. Sem os dois valores, não existe ---
CENTRAL_URL = ler("FIN_CENTRAL_URL", "").rstrip("/")
CENTRAL_SEGREDO = ler("FIN_CENTRAL_SEGREDO", "")
CENTRAL_LIGADA = conferir_central(CENTRAL_URL, CENTRAL_SEGREDO, cobranca=COBRANCA_LIGADA)

# --- Transporte e cabeçalhos ---
SECURE_SSL_REDIRECT = HTTPS
# Vale para o domínio inteiro: quando ele é dividido, quem decide é o servidor web.
SECURE_HSTS_SECONDS = 31_536_000 if HTTPS and not PREFIXO else 0
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 1_048_576
DATA_UPLOAD_MAX_NUMBER_FIELDS = 200
# Comprovantes ficam só na memória até serem cifrados, sem cópia aberta em disco.
FILE_UPLOAD_HANDLERS = ["django.core.files.uploadhandler.MemoryFileUploadHandler"]
FILE_UPLOAD_MAX_MEMORY_SIZE = 11 * 1024 * 1024

# --- Idioma e arquivos estáticos ---
LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_TZ = True
STATIC_URL = "estatico/"
SEM_COLETA = AMBIENTE in ("dev", "teste")
STATIC_ROOT = None if SEM_COLETA else BASE_DIR / "estaticos_coletados"
WHITENOISE_USE_FINDERS = SEM_COLETA
_ARMAZENAMENTO = (
    "django.contrib.staticfiles.storage.StaticFilesStorage"
    if SEM_COLETA
    else "whitenoise.storage.CompressedManifestStaticFilesStorage"
)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": _ARMAZENAMENTO},
}

# --- Logs: sem corpo de requisição, senha ou valor financeiro ---
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"requisicao": {"()": "apps.nucleo.middleware.FiltroRequisicao"}},
    "formatters": {
        "linha": {"format": "{asctime} {levelname} {name} req={requisicao} {message}", "style": "{"}
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["requisicao"],
            "formatter": "linha",
        },
        "arquivo": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": PASTA_DADOS / "logs" / f"aplicacao-{AMBIENTE}.log",
            "maxBytes": 2_000_000,
            "backupCount": 5,
            "encoding": "utf-8",
            "delay": True,
            "filters": ["requisicao"],
            "formatter": "linha",
        },
    },
    "root": {"handlers": ["console", "arquivo"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": [], "level": "INFO", "propagate": True},
        "django.server": {"handlers": [], "propagate": True},
    },
}
