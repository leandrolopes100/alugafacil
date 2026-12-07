from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.contracts.models import Contrato, PagamentoContrato
from apps.core.emails import enviar_email
from apps.customers.models import CNHCliente
from apps.financeiro.cobranca_email import parcelas_em_aberto
from apps.financeiro.models import (ConfiguracaoLocadora, MultaTransito, NotificacaoCobranca,
                                    resumo_contas_a_pagar)
from apps.fleet.models import DocumentoVeiculo
from apps.manutencao.models import AlertaManutencao

DIAS_ALERTA_CNH = 30
SITUACOES_EM_ANDAMENTO = ['ativo', 'aguardando_devolucao']


def montar_resumo(hoje=None, config=None):
    hoje = hoje or timezone.localdate()
    ontem = hoje - timedelta(days=1)
    config = config or ConfiguracaoLocadora.obter()

    em_andamento = list(
        Contrato.objects.filter(situacao__in=SITUACOES_EM_ANDAMENTO).select_related('cliente', 'veiculo')
    )
    devolucoes_hoje = [
        c for c in em_andamento
        if c.situacao == 'ativo' and timezone.localdate(c.data_devolucao_prevista) == hoje
    ]
    devolucoes_atrasadas = [c for c in em_andamento if c.em_atraso and c not in devolucoes_hoje]

    parcelas = parcelas_em_aberto()
    vencem_hoje = [p for p in parcelas if p.data_vencimento == hoje]
    em_atraso = [p for p in parcelas if p.em_atraso]

    recebido_ontem = PagamentoContrato.objects.receita().filter(
        data_pagamento__date=ontem
    ).aggregate(s=Sum('valor'))['s'] or Decimal('0.00')

    sem_email = []
    if config.cobranca_email_ativa:
        vistos = set()
        for parcela, _etapa, _enviada in NotificacaoCobranca.a_contatar('email', parcelas, hoje):
            cliente = parcela.contrato.cliente
            if not (cliente.email or '').strip() and cliente.pk not in vistos:
                vistos.add(cliente.pk)
                sem_email.append(cliente)

    documentos = sorted(
        (
            d for d in DocumentoVeiculo.objects.select_related('veiculo')
            .filter(data_validade__isnull=False).exclude(veiculo__situacao='inativo')
            if d.vencido or d.proximo_vencimento
        ),
        key=lambda d: d.data_validade,
    )

    cnhs = list(
        CNHCliente.objects.filter(
            principal=True,
            validade__lte=hoje + timedelta(days=DIAS_ALERTA_CNH),
            cliente__contratos__situacao__in=SITUACOES_EM_ANDAMENTO,
        ).select_related('cliente').distinct().order_by('validade')
    )

    manutencoes = [
        a for a in AlertaManutencao.objects.filter(ativo=True).select_related('veiculo') if a.vencido
    ]

    resumo = {
        'hoje': hoje,
        'ontem': ontem,
        'devolucoes_hoje': devolucoes_hoje,
        'devolucoes_atrasadas': devolucoes_atrasadas,
        'vencem_hoje': vencem_hoje,
        'total_vencem_hoje': sum((p.valor_corrigido for p in vencem_hoje), Decimal('0.00')),
        'em_atraso': em_atraso,
        'total_em_atraso': sum((p.valor_corrigido for p in em_atraso), Decimal('0.00')),
        'recebido_ontem': recebido_ontem,
        'cobrancas_email_ontem': NotificacaoCobranca.objects.filter(
            canal='email', enviado_em__date=ontem
        ).count(),
        'cobranca_email_ativa': config.cobranca_email_ativa,
        'sem_email': sem_email,
        'documentos': documentos,
        'cnhs': cnhs,
        'manutencoes': manutencoes,
        'multas_pendentes': MultaTransito.objects.filter(situacao='pendente_identificacao').count(),
        'despesas_vencidas': resumo_contas_a_pagar(hoje)['total_vencido'],
    }
    resumo['tem_pendencias'] = any((
        devolucoes_hoje, devolucoes_atrasadas, vencem_hoje, em_atraso, sem_email,
        documentos, cnhs, manutencoes, resumo['multas_pendentes'], resumo['despesas_vencidas'],
    ))
    return resumo


def assunto_do_resumo(resumo):
    from apps.core.templatetags.core_tags import brl
    partes = [f'Resumo do dia {resumo["hoje"]:%d/%m}']
    if resumo['devolucoes_hoje']:
        n = len(resumo['devolucoes_hoje'])
        partes.append(f'{n} devolução' if n == 1 else f'{n} devoluções')
    if resumo['em_atraso']:
        partes.append(f'{brl(resumo["total_em_atraso"])} em atraso')
    alertas = len(resumo['documentos']) + len(resumo['cnhs'])
    if alertas:
        partes.append(f'{alertas} documento a renovar' if alertas == 1 else f'{alertas} documentos a renovar')
    return ' - '.join(partes)


def enviar_resumo_diario(hoje=None, simular=False):
    config = ConfiguracaoLocadora.obter()
    destinatarios = config.lista_emails_resumo
    resumo = montar_resumo(hoje, config)
    assunto = assunto_do_resumo(resumo)
    if destinatarios and not simular:
        enviar_email(destinatarios, assunto, 'resumo_diario', resumo, config=config)
    return {'destinatarios': destinatarios, 'assunto': assunto, 'resumo': resumo}
