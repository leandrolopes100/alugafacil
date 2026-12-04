from pathlib import Path

from django.conf import settings
from django.db import connection


def banco_e_demo(nome_banco=None):
    """Só o SQLite de demonstração (db_demo*.sqlite3) conta como banco demo."""
    if nome_banco is None:
        if connection.vendor != 'sqlite':
            return False
        nome_banco = settings.DATABASES['default']['NAME']
    return Path(str(nome_banco)).name.startswith('db_demo')


def motivo_indisponivel():
    """None quando o assistente pode responder; senão, o motivo para mostrar ao usuário."""
    if not settings.GEMINI_API_KEY:
        return 'AlugaIA desligado: a chave do Gemini não está configurada.'
    if settings.ASSISTENTE_SOMENTE_DEMO and not banco_e_demo():
        return 'AlugaIA em teste: só responde usando o banco de demonstração.'
    return None
