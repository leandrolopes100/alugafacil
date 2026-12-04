import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

NEGRITO = re.compile(r'\*\*(.+?)\*\*')
ITEM_DE_LISTA = re.compile(r'^\s*(?:[-*•]|\d+[.)])\s+(.*)$')


def _inline(linha):
    return NEGRITO.sub(r'<strong>\1</strong>', escape(linha))


@register.filter
def texto_assistente(texto):
    """Mostra a resposta do assistente: escapa todo HTML e aceita só negrito, listas e parágrafos."""
    blocos, itens, paragrafo = [], [], []

    def fechar_paragrafo():
        if paragrafo:
            blocos.append(f'<p>{"<br>".join(paragrafo)}</p>')
            paragrafo.clear()

    def fechar_lista():
        if itens:
            blocos.append('<ul>' + ''.join(f'<li>{i}</li>' for i in itens) + '</ul>')
            itens.clear()

    for linha in (texto or '').splitlines():
        item = ITEM_DE_LISTA.match(linha)
        if item:
            fechar_paragrafo()
            itens.append(_inline(item.group(1)))
        elif linha.strip():
            fechar_lista()
            paragrafo.append(_inline(linha.strip().lstrip('#').strip()))
        else:
            fechar_paragrafo()
            fechar_lista()
    fechar_paragrafo()
    fechar_lista()
    return mark_safe(''.join(blocos))
