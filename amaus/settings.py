"""
Configuración de Django para el proyecto Amaus Turnos.

Los secretos y parámetros de cada entorno se leen desde variables de entorno (archivo .env,
excluido de Git). Ver .env.example.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(nombre, defecto=False):
    return os.environ.get(nombre, str(defecto)).strip().lower() in ('1', 'true', 'si', 'sí', 'yes')


# OWASP A02: la SECRET_KEY nunca se escribe en el código (se acepta también el nombre antiguo SECRETKEY)
SECRET_KEY = os.environ.get('SECRET_KEY') or os.environ.get('SECRETKEY')
DEBUG = env_bool('DEBUG', False)
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = 'solo-desarrollo-cambiar-en-env'
    else:
        raise RuntimeError('Falta SECRET_KEY en las variables de entorno (.env).')

ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get('CSRF_TRUSTED_ORIGINS', 'http://localhost:8001').split(',') if o.strip()]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',
    'rest_framework',
    'turno',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'turno.middleware.ForzarCambioDeClave',
]

ROOT_URLCONF = 'amaus.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'turno.contexto.interfaz_usuario',
            ],
        },
    },
]

WSGI_APPLICATION = 'amaus.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('DB_NAME', 'amaus_db'),
        'USER': os.environ.get('DB_USER', 'postgres'),
        'PASSWORD': os.environ.get('POSTGRES_PASSWORD'),
        'HOST': os.environ.get('DB_HOST', 'db'),  # nombre del servicio en docker-compose.yml
        'PORT': os.environ.get('DB_PORT', '5432'),
        'CONN_MAX_AGE': 60,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# RNF-01: hash de contraseñas con Argon2id (argon2-cffi)
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.Argon2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
]

# RF-01: la sesión expira tras 30 minutos de INACTIVIDAD (se renueva con cada solicitud)
SESSION_COOKIE_AGE = 1800
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False  # el JavaScript de la grilla lee el token CSRF

# Invitaciones por correo: el enlace para definir la contraseña vence a las 72 horas y sirve una sola vez
PASSWORD_RESET_TIMEOUT = 72 * 3600  # enlaces de invitación
RECUPERACION_MINUTOS = 30  # enlaces de «¿Olvidaste tu contraseña?»
# Verificación en dos pasos obligatoria para Administrador y Supervisor (OWASP ASVS V2, NIST SP 800-63B)
DOBLE_FACTOR_OBLIGATORIO = env_bool('DOBLE_FACTOR_OBLIGATORIO', True)
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', True)
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'Amaus Turnos <no-responder@amausturnos.cl>')
# Dirección con que los colaboradores abren la plataforma (p. ej. http://192.168.1.10:8000 o https://turnos.empresa.cl).
# Los enlaces de los correos y de WhatsApp se arman con ella aunque quien los envíe haya entrado por localhost.
URL_PUBLICA = os.environ.get('URL_PUBLICA', '').strip().rstrip('/')

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'inicio'
LOGOUT_REDIRECT_URL = 'login'

# OWASP A01: la API exige sesión iniciada; cada vista agrega su permiso por rol
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
}

# RNF-02: endurecimiento para producción (HTTPS detrás de Nginx); se activa con DEBUG=False
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'

LANGUAGE_CODE = 'es-cl'
TIME_ZONE = 'America/Santiago'  # las fechas se guardan en UTC (USE_TZ) y se muestran en hora de Chile
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
