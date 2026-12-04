from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def get_item(dicionario, chave):
    """Acessa um dicionário pelo key em templates: {{ dict|get_item:key }}"""
    if isinstance(dicionario, dict):
        return dicionario.get(chave, 0)
    return 0


def _milhar(texto):
    return texto.replace(',', 'X').replace('.', ',').replace('X', '.')


@register.filter
def brl(value):
    """Formata valor como moeda brasileira: R$ X.XXX,XX (negativo: − R$ X.XXX,XX)"""
    try:
        v = Decimal(str(value or 0)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return "R$ 0,00"
    texto = f"R$ {_milhar(f'{abs(v):,.2f}')}"
    return f"− {texto}" if v < 0 else texto


@register.filter
def absoluto(value):
    try:
        return abs(Decimal(str(value or 0)))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0')


@register.filter
def km(value):
    """Formata quilometragem: 42.000 km"""
    try:
        v = Decimal(str(value)).quantize(Decimal('1'))
    except (InvalidOperation, TypeError, ValueError):
        return "—"
    return f"{_milhar(f'{v:,.0f}')} km"


def _digitos(value):
    return ''.join(c for c in str(value or '') if c.isdigit())


@register.filter
def documento(value):
    """Formata CPF (000.000.000-00) ou CNPJ (00.000.000/0000-00); outro formato volta como veio."""
    d = _digitos(value)
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return value or ''


@register.filter
def telefone(value):
    """Formata telefone: (00) 00000-0000 ou (00) 0000-0000; outro formato volta como veio."""
    d = _digitos(value)
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return value or ''


@register.simple_tag(takes_context=True)
def url_pagina(context, numero, param='page'):
    """Querystring atual com só o número de página trocado: preserva os filtros."""
    parametros = context['request'].GET.copy()
    parametros[param] = numero
    return f"?{parametros.urlencode()}"


@register.simple_tag
def paginas_visiveis(page_obj):
    """Números de página ao redor da atual, com reticências (None) nos saltos."""
    return [
        None if n == page_obj.paginator.ELLIPSIS else n
        for n in page_obj.paginator.get_elided_page_range(page_obj.number, on_each_side=2, on_ends=1)
    ]
