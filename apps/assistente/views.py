from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.shortcuts import render
from django.utils import timezone
from django.views import View

from .seguranca import motivo_indisponivel
from .servico import perguntar

LIMITE_DIARIO = 60
MENSAGENS_GUARDADAS = 10
TAMANHO_MAXIMO_PERGUNTA = 500


class PerguntarView(LoginRequiredMixin, View):
    template_name = 'assistente/_troca.html'

    def post(self, request):
        pergunta = request.POST.get('pergunta', '').strip()[:TAMANHO_MAXIMO_PERGUNTA]
        if not pergunta:
            return render(request, self.template_name, {'erro': 'Digite uma pergunta.'})

        motivo = motivo_indisponivel()
        if motivo:
            return render(request, self.template_name, {'pergunta': pergunta, 'erro': motivo})

        chave = f'assistente:{request.user.pk}:{timezone.localdate().isoformat()}'
        usadas = cache.get(chave, 0)
        if usadas >= LIMITE_DIARIO:
            return render(request, self.template_name, {
                'pergunta': pergunta,
                'erro': f'Você chegou ao limite de {LIMITE_DIARIO} perguntas por dia. Amanhã libera de novo.',
            })
        cache.set(chave, usadas + 1, 60 * 60 * 24)

        historico = request.session.get('assistente_historico', [])
        resposta = perguntar(request.user, pergunta, historico)
        if not resposta.erro:
            historico = (historico + [
                {'papel': 'usuario', 'texto': pergunta},
                {'papel': 'assistente', 'texto': resposta.texto},
            ])[-MENSAGENS_GUARDADAS:]
            request.session['assistente_historico'] = historico

        return render(request, self.template_name, {
            'pergunta': pergunta,
            'resposta': resposta.texto,
            'telas': resposta.telas.items(),
            'erro': resposta.erro,
        })


class LimparConversaView(LoginRequiredMixin, View):

    def post(self, request):
        request.session.pop('assistente_historico', None)
        return render(request, 'assistente/_vazio.html')
