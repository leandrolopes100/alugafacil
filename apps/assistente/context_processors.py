from django.conf import settings


def assistente(request):
    if not (settings.GEMINI_API_KEY and request.user.is_authenticated):
        return {'assistente_ligado': False}
    return {
        'assistente_ligado': True,
        'alugaia_historico': request.session.get('assistente_historico', []),
    }
