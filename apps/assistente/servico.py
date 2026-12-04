import logging
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone

from .ferramentas import MESES, Ferramentas

logger = logging.getLogger(__name__)

MODELO_PADRAO = 'gemini-3.5-flash'
MAXIMO_CHAMADAS_POR_PERGUNTA = 6

INSTRUCOES = """Você é o AlugaIA, o assistente do sistema Aluga Fácil, de uma locadora de veículos. Responde ao gestor em português do Brasil.

Regras:
- Responda só com base no que as ferramentas devolverem. Nunca invente números, nomes, placas ou datas.
- Se nenhuma ferramenta cobre a pergunta, diga que ainda não consegue responder isso e cite o que sabe responder: inadimplência, cobranças dos próximos dias, contas a pagar, resultado financeiro do mês ou do ano, resultado por veículo e situação da frota.
- Se uma ferramenta devolver "erro" de permissão, diga que o usuário não tem acesso a essa informação.
- Seja direto: comece pela resposta, depois os detalhes. Use listas curtas e valores em reais como vieram das ferramentas.
- Não escreva links nem endereços de páginas; o sistema mostra os atalhos sozinho.
- Você só consulta. Não consegue registrar, alterar nem excluir nada; se pedirem, explique isso."""


@dataclass
class Resposta:
    texto: str = ''
    telas: dict = field(default_factory=dict)
    erro: str = ''


def _instrucoes_do_dia():
    hoje = timezone.localdate()
    return f'{INSTRUCOES}\n\nHoje é {hoje.strftime("%d/%m/%Y")} ({MESES[hoje.month]} de {hoje.year}).'


def _historico(mensagens):
    from google.genai import types
    return [
        types.Content(role='user' if m['papel'] == 'usuario' else 'model', parts=[types.Part(text=m['texto'])])
        for m in mensagens
    ]


def perguntar(usuario, pergunta, historico=()):
    from google import genai
    from google.genai import errors, types

    ferramentas = Ferramentas(usuario)
    cliente = genai.Client(api_key=settings.GEMINI_API_KEY)
    conversa = cliente.chats.create(
        model=settings.ASSISTENTE_MODELO or MODELO_PADRAO,
        history=_historico(historico),
        config=types.GenerateContentConfig(
            system_instruction=_instrucoes_do_dia(),
            tools=ferramentas.lista(),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                maximum_remote_calls=MAXIMO_CHAMADAS_POR_PERGUNTA,
            ),
        ),
    )
    try:
        resultado = conversa.send_message(pergunta)
    except errors.APIError as erro:
        logger.warning('Assistente: erro %s do Gemini: %s', erro.code, erro.message)
        if erro.code == 429:
            return Resposta(erro='O limite gratuito do Gemini foi atingido. Tente de novo mais tarde.')
        if erro.code in (500, 502, 503, 504):
            return Resposta(erro='O Gemini está sobrecarregado agora. Tente de novo em alguns instantes.')
        return Resposta(erro='Não consegui falar com o Gemini. Tente de novo.')
    except Exception:
        logger.exception('Assistente: falha inesperada ao consultar o Gemini')
        return Resposta(erro='Não consegui falar com o Gemini. Tente de novo.')

    texto = (resultado.text or '').strip()
    if not texto:
        return Resposta(erro='O assistente não conseguiu montar uma resposta. Tente perguntar de outro jeito.')
    return Resposta(texto=texto, telas=ferramentas.telas)
