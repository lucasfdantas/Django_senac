"""Entrada de desenvolvimento para uso com o Python da .venv."""

import os
import secrets

from manage import main


if __name__ == '__main__':
    if os.environ.get('DJANGO_ENV', '').strip().lower() not in ('', 'development'):
        raise SystemExit('Use local.py apenas em um ambiente de desenvolvimento.')
    if os.environ.get('DJANGO_SETTINGS_MODULE', 'sistema.settings') != 'sistema.settings':
        raise SystemExit('Use local.py com a configuração local deste projeto.')
    if not os.environ.get('SECRET_KEY', '').strip():
        os.environ['SECRET_KEY'] = secrets.token_urlsafe(64)
    os.environ['DJANGO_ENV'] = 'development'
    os.environ['DEBUG'] = 'True'
    os.environ['ALLOWED_HOSTS'] = 'localhost,127.0.0.1,[::1]'
    main()
