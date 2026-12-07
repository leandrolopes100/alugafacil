import smtplib
import socket
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def url_absoluta(caminho):
    return settings.SITE_URL.rstrip('/') + caminho


def remetente(config):
    nome = (config.nome_remetente_email or '').strip()
    return formataddr((nome, settings.DEFAULT_FROM_EMAIL)) if nome else settings.DEFAULT_FROM_EMAIL


def contexto_email(contexto=None, config=None):
    from apps.financeiro.models import ConfiguracaoLocadora

    config = config or ConfiguracaoLocadora.obter()
    return {'config': config, 'site_url': settings.SITE_URL.rstrip('/'), **(contexto or {})}


def enviar_email(destinatarios, assunto, template, contexto=None, config=None):
    """Envia e-mail em HTML + texto a partir de emails/<template>.html e .txt."""
    contexto = contexto_email(contexto, config)
    config = contexto['config']
    mensagem = EmailMultiAlternatives(
        subject=assunto,
        body=render_to_string(f'emails/{template}.txt', contexto),
        from_email=remetente(config),
        to=list(destinatarios),
        reply_to=[config.email_resposta] if config.email_resposta else None,
    )
    mensagem.attach_alternative(render_to_string(f'emails/{template}.html', contexto), 'text/html')
    mensagem.send(fail_silently=False)


def descrever_erro_envio(erro):
    if isinstance(erro, smtplib.SMTPAuthenticationError):
        return 'O Gmail recusou o login. Confira EMAIL_HOST_USER e a senha de app no .env.'
    if isinstance(erro, smtplib.SMTPRecipientsRefused):
        return 'O destinatário foi recusado pelo servidor de e-mail.'
    if isinstance(erro, (socket.timeout, TimeoutError, ConnectionError, OSError)):
        return 'Não foi possível conectar ao servidor de e-mail. Confira EMAIL_HOST e EMAIL_PORT.'
    return f'Falha no envio: {erro}'
