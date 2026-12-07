import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.contracts.models import ParcelaContrato
from apps.core.emails import descrever_erro_envio, enviar_email, url_absoluta
from apps.core.utils import numero_whatsapp

from .models import ConfiguracaoLocadora, NotificacaoCobranca

logger = logging.getLogger(__name__)

ASSUNTO_DA_ETAPA = {
    'd_menos_1': 'Lembrete: pagamento vence amanhã',
    'd0': 'Seu pagamento vence hoje',
    'd_mais_1': 'Pagamento em atraso',
    'd_mais_3': 'Pagamento em atraso há 3 dias',
    'd_mais_7': 'Pagamento em atraso há 7 dias',
}


def parcelas_em_aberto():
    return list(
        ParcelaContrato.objects.filter(situacao__in=['pendente', 'em_atraso'])
        .exclude(contrato__situacao='cancelado')
        .select_related('contrato__cliente', 'contrato__veiculo')
        .order_by('data_vencimento')
    )


def enviar_cobrancas_email(hoje=None, simular=False):
    """Envia por e-mail a etapa do dia da régua de cada parcela em aberto.

    Retorna um resumo com as listas enviados, previstos (simulação), sem_email e falhas.
    """
    hoje = hoje or timezone.localdate()
    config = ConfiguracaoLocadora.obter()
    resultado = {'ativa': config.cobranca_email_ativa, 'enviados': [], 'previstos': [], 'sem_email': [], 'falhas': []}
    if not config.cobranca_email_ativa and not simular:
        return resultado

    whatsapp_locadora = numero_whatsapp(config.whatsapp_locadora)
    for parcela, etapa, enviada_hoje in NotificacaoCobranca.a_contatar('email', parcelas_em_aberto(), hoje):
        if enviada_hoje:
            continue
        destino = (parcela.contrato.cliente.email or '').strip()
        if not destino:
            resultado['sem_email'].append((parcela, etapa))
            continue
        if simular:
            resultado['previstos'].append((parcela, etapa, destino))
            continue

        contexto = {
            'parcela': parcela,
            'abertura': NotificacaoCobranca.abertura(parcela, etapa),
            'link': url_absoluta(parcela.caminho_cobranca),
            'pix': parcela.pix_copia_e_cola(config),
            'whatsapp_locadora': whatsapp_locadora,
        }
        assunto = f'{ASSUNTO_DA_ETAPA[etapa]} - veículo {parcela.contrato.veiculo.placa}'
        try:
            with transaction.atomic():
                NotificacaoCobranca.objects.create(
                    parcela=parcela, canal='email', etapa=etapa,
                    destino=destino, valor=parcela.valor_corrigido,
                )
                enviar_email([destino], assunto, 'cobranca', contexto, config=config)
        except IntegrityError:
            continue
        except Exception as erro:
            logger.warning('Cobrança por e-mail falhou (parcela %s): %s', parcela.pk, erro)
            resultado['falhas'].append((parcela, etapa, descrever_erro_envio(erro)))
            continue
        resultado['enviados'].append((parcela, etapa, destino))
    return resultado
