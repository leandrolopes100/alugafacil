from celery import shared_task
from django.utils import timezone


@shared_task(name='apps.core.tasks.marcar_parcelas_atrasadas')
def marcar_parcelas_atrasadas():
    """Marca como em_atraso todas as parcelas pendentes vencidas."""
    from apps.contracts.models import ParcelaContrato
    hoje = timezone.localdate()
    return ParcelaContrato.objects.filter(
        situacao='pendente',
        data_vencimento__lt=hoje,
    ).update(situacao='em_atraso')


@shared_task(name='apps.core.tasks.marcar_contas_vencidas')
def marcar_contas_vencidas():
    """Marca como vencido as ContaReceber pendentes com vencimento ultrapassado."""
    from apps.financeiro.models import ContaReceber
    hoje = timezone.localdate()
    ContaReceber.objects.filter(
        situacao__in=['pendente', 'pago_parcial'],
        data_vencimento__lt=hoje,
    ).update(situacao='vencido')


@shared_task(name='apps.core.tasks.sincronizar_despesas_auto')
def sincronizar_despesas_auto():
    """Sincroniza pagamentos automaticos de despesas operacionais."""
    from apps.financeiro.models import DespesaOperacional
    DespesaOperacional.sincronizar_auto_pagamento()


@shared_task(name='apps.core.tasks.marcar_parcelas_despesa_atrasadas')
def marcar_parcelas_despesa_atrasadas():
    """Marca como em_atraso todas as parcelas de despesa pendentes vencidas."""
    from apps.financeiro.models import ParcelaDespesa
    hoje = timezone.localdate()
    ParcelaDespesa.objects.filter(
        situacao='pendente',
        data_vencimento__lt=hoje,
    ).update(situacao='em_atraso')


@shared_task(name='apps.core.tasks.enviar_resumo_diario')
def enviar_resumo_diario():
    from apps.core.resumo_diario import enviar_resumo_diario as enviar
    resultado = enviar()
    return {'destinatarios': len(resultado['destinatarios']), 'assunto': resultado['assunto']}


@shared_task(name='apps.core.tasks.enviar_cobrancas_email')
def enviar_cobrancas_email():
    from apps.financeiro.cobranca_email import enviar_cobrancas_email as enviar
    resultado = enviar()
    return {chave: len(valor) for chave, valor in resultado.items() if isinstance(valor, list)}
