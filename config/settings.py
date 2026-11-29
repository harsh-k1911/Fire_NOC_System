"""
Django settings for FireNOC-Management-System (config project).

Common project foundation configured for team collaboration:
- Applicant Module
- Fire Officer / Inspection Module
- Admin + Database + NOC Module
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from .env
load_dotenv(BASE_DIR / '.env')

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv(
    'SECRET_KEY',
    'django-insecure-firenoc-management-system-dev-secret-key-2026'
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv('DEBUG', 'True') == 'True'

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv('ALLOWED_HOSTS', '127.0.0.1,localhost').split(',')
    if host.strip()
]

# Ensure development / test hosts are permitted in DEBUG mode
if DEBUG:
    for dev_host in ['localhost', '127.0.0.1', 'testserver', '[::1]']:
        if dev_host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(dev_host)

# Where this site is reachable from, as an absolute address.
#
# Needed because the QR code printed on a Fire NOC certificate has to carry a
# full URL: the certificate is read off paper, by someone who was never on
# this site, long after the request that generated it has ended. Deployment
# information rather than something the code can work out, hence a setting.
SITE_BASE_URL = os.getenv('SITE_BASE_URL', 'http://localhost:8000')


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Custom team apps
    'applicants',
    'officers',
    'adminpanel',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.media',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database Configuration
# PostgreSQL is the database for this project. Connection details are read from
# the environment (.env) so that credentials never enter version control and the
# same code runs unchanged on every developer machine.
#
# A developer who has not installed PostgreSQL locally can fall back to SQLite by
# setting DB_ENGINE=django.db.backends.sqlite3 in their own .env file. No source
# change is required to switch engines.
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DB_ENGINE = os.getenv('DB_ENGINE', 'django.db.backends.postgresql')

if DB_ENGINE == 'django.db.backends.sqlite3':
    # Local development fallback: a single file, no server required
    DATABASES = {
        'default': {
            'ENGINE': DB_ENGINE,
            'NAME': BASE_DIR / os.getenv('DB_NAME', 'db.sqlite3'),
        }
    }
else:
    # Project default: PostgreSQL
    DATABASES = {
        'default': {
            'ENGINE': DB_ENGINE,
            'NAME': os.getenv('DB_NAME', 'firenoc_db'),
            'USER': os.getenv('DB_USER', 'postgres'),
            'PASSWORD': os.getenv('DB_PASSWORD', 'postgres'),
            'HOST': os.getenv('DB_HOST', 'localhost'),
            'PORT': os.getenv('DB_PORT', '5432'),
            # Reuse connections instead of reconnecting on every request
            'CONN_MAX_AGE': int(os.getenv('DB_CONN_MAX_AGE', '60')),
        }
    }


# ---------------------------------------------------------------------------
# Security headers and cookie policy
# ---------------------------------------------------------------------------
# Most of these match Django's own defaults. They are written out anyway: a
# default is something nobody decided, and a reviewer cannot tell the
# difference between a setting that was considered and one that was never
# read. Stating them makes the policy reviewable in one place.

# Refuse to guess a response's content type from its bytes. Without it a
# browser may decide an uploaded file is HTML and run it.
SECURE_CONTENT_TYPE_NOSNIFF = True

# This application is never meant to appear inside a frame, so clickjacking
# has no legitimate case to accommodate.
X_FRAME_OPTIONS = 'DENY'

# Send the full referrer within our own site and nothing to other origins, so
# a certificate verification URL — which contains its verification code — is
# not handed to whatever site a user clicks through to next.
SECURE_REFERRER_POLICY = 'same-origin'

# JavaScript has no reason to read either cookie: forms carry the CSRF token
# through {% csrf_token %}, not through script.
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

# Cookies are not sent on cross-site requests, which blunts CSRF before the
# token check is even reached.
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'

# HTTPS-only settings are opt-in through the environment rather than tied to
# DEBUG. Tying them to DEBUG would switch them on during the test run, where
# every request is plain HTTP, and redirect the entire suite to https://.
if os.getenv('SECURE_SSL', 'False') == 'True':
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True


# ---------------------------------------------------------------------------
# SQL query logging (development only, opt-in)
# ---------------------------------------------------------------------------
# Prints every SQL statement Django runs, with its timing, to the console.
# Useful for seeing what an endpoint actually asks the database — whether a
# list view runs two queries or one per row, and what the LIMIT/OFFSET of a
# paginated request works out to.
#
# Off by default because it is noisy and slows things down. Django only
# records queries when DEBUG is on, so this does nothing in production even
# if the variable is set.
if os.getenv('SQL_LOGGING', 'False') == 'True':
    LOGGING = {
        'version': 1,
        'disable_existing_loggers': False,
        'formatters': {
            'sql': {'format': '[sql %(duration).3fs] %(sql)s'},
        },
        'handlers': {
            'sql_console': {
                'class': 'logging.StreamHandler',
                'formatter': 'sql',
            },
        },
        'loggers': {
            'django.db.backends': {
                'handlers': ['sql_console'],
                'level': 'DEBUG',
                'propagate': False,
            },
        },
    }


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'


# Media files (User uploaded documents, NOC certificates, inspection photos)
# https://docs.djangoproject.com/en/6.1/topics/files/

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'


# Default primary key field type
# https://docs.djangoproject.com/en/6.1/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# Message framework tags for Bootstrap alerts
from django.contrib.messages import constants as messages_constants

MESSAGE_TAGS = {
    messages_constants.DEBUG: 'secondary',
    messages_constants.INFO: 'info',
    messages_constants.SUCCESS: 'success',
    messages_constants.WARNING: 'warning',
    messages_constants.ERROR: 'danger',
}


# Authentication URLs
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'applicants:dashboard'
LOGOUT_REDIRECT_URL = 'login'
