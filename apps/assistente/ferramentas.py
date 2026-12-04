from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.core.permissoes import tem_permissao
from apps.core.templatetags.core_tags import brl

MESES = ['', 'janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho',
         'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']
LIMITE_ITENS = 15


def _data(valor):
    return valor.strftime('%d/%m/%Y') if valor else None


def _periodo(ano, mes):
    hoje = timezone.localdate()
    ano = int(ano or hoje.year)
    mes = int(mes or 0)
    if mes < 0 or mes > 12:
        mes = 0
    rotulo = f'{MESES[mes]} de {ano}' if mes else f'ano de {ano}'
    return ano, mes or None, rotulo


class Ferramentas:
    """Consultas só de leitura que o assistente pode usar, sempre com as permissões de quem pergunta."""

    def __init__(self, usuario):
        self.usuario = usuario
        self.telas = {}

    def lista(self):
        return [
            self.inadimplencia, self.cobrancas_proximos_dias, self.contas_a_pagar,
            self.resultado_financeiro, self.resultado_por_veiculo, self.situacao_frota,
        ]

    def _pode(self, *permissoes):
        return any(tem_permissao(self.usuario, p) for p in permissoes)

    def _sem_permissao(self):
        return {'erro': 'O usuário não tem permissão para ver esta informação.'}

    def _tela(self, rotulo, url):
        self.telas[url] = rotulo

    def inadimplencia(self) -> dict:
        """Clientes com pagamentos em atraso: total vencido (com multa e juros) e a lista dos
        contratos atrasados, do maior atraso para o menor."""
        if not self._pode('financeiro_acessar', 'relatorios_financeiros'):
            return self._sem_permissao()
        from apps.financeiro.models import ContaReceber

        resumo = ContaReceber.resumo_aberto()
        atrasadas = sorted(resumo['em_atraso'], key=lambda c: -c.dias_atraso_efetivo)
        self._tela('Inadimplência', reverse('core:relatorio-inadimplencia'))
        return {
            'total_em_aberto': brl(resumo['total_aberto']),
            'total_vencido': brl(resumo['total_vencido']),
            'total_vencido_com_multa_e_juros': brl(resumo['total_vencido_atualizado']),
            'quantidade_contratos_em_atraso': len(atrasadas),
            'contratos_em_atraso': [
                {
                    'contrato': c.contrato.numero,
                    'cliente': c.cliente.nome_exibicao,
                    'placa': c.contrato.veiculo.placa,
                    'dias_de_atraso': c.dias_atraso_efetivo,
                    'valor_vencido_com_multa_e_juros': brl(c.valor_vencido_atualizado),
                }
                for c in atrasadas[:LIMITE_ITENS]
            ],
            'mostrando': min(len(atrasadas), LIMITE_ITENS),
        }

    def cobrancas_proximos_dias(self, dias: int = 7) -> dict:
        """Parcelas de clientes a receber: as já atrasadas e as que vencem nos próximos `dias` dias
        (padrão 7). Use para 'o que tenho para receber esta semana', 'quem vence amanhã' etc."""
        if not self._pode('financeiro_acessar'):
            return self._sem_permissao()
        from apps.contracts.models import ParcelaContrato

        dias = max(0, min(int(dias or 7), 60))
        hoje = timezone.localdate()
        parcelas = list(
            ParcelaContrato.objects.filter(
                situacao__in=['pendente', 'em_atraso'], data_vencimento__lte=hoje + timedelta(days=dias),
            ).select_related('contrato__cliente', 'contrato__veiculo').order_by('data_vencimento')
        )
        atrasadas = [p for p in parcelas if p.em_atraso]
        a_vencer = [p for p in parcelas if not p.em_atraso]
        self._tela('Agenda de Cobranças', reverse('financeiro:agenda'))

        def item(p):
            return {
                'contrato': p.contrato.numero,
                'cliente': p.contrato.cliente.nome_exibicao,
                'placa': p.contrato.veiculo.placa,
                'parcela': p.rotulo,
                'vencimento': _data(p.data_vencimento),
                'valor': brl(p.valor_corrigido),
                'dias_de_atraso': p.dias_atraso if p.em_atraso else 0,
            }

        return {
            'periodo': f'de hoje ({_data(hoje)}) até {_data(hoje + timedelta(days=dias))}',
            'total_atrasado': brl(sum(p.valor_corrigido for p in atrasadas)),
            'total_a_vencer_no_periodo': brl(sum(p.valor_corrigido for p in a_vencer)),
            'parcelas_atrasadas': [item(p) for p in atrasadas[:LIMITE_ITENS]],
            'parcelas_a_vencer': [item(p) for p in a_vencer[:LIMITE_ITENS]],
            'quantidade_atrasadas': len(atrasadas),
            'quantidade_a_vencer': len(a_vencer),
        }

    def contas_a_pagar(self) -> dict:
        """Contas da locadora a pagar (despesas, parcelas e repasses a investidores): total vencido,
        total do mês, total pendente e as próximas contas."""
        if not self._pode('financeiro_acessar'):
            return self._sem_permissao()
        from apps.financeiro.models import ParcelaDespesa, resumo_contas_a_pagar

        hoje = timezone.localdate()
        resumo = resumo_contas_a_pagar(hoje)
        itens = [
            {'descricao': str(p.despesa.descricao), 'vencimento': p.data_vencimento, 'valor': p.valor,
             'placa': p.despesa.veiculo.placa if p.despesa.veiculo else None}
            for p in ParcelaDespesa.objects.filter(situacao__in=['pendente', 'em_atraso'])
            .select_related('despesa__veiculo')
        ] + [
            {'descricao': d.descricao, 'vencimento': d.data_competencia, 'valor': d.valor,
             'placa': d.veiculo.placa if d.veiculo else None}
            for d in resumo['avulsas']
        ] + [
            {'descricao': f'Repasse a investidor ({r.veiculo_investidor.veiculo.placa})',
             'vencimento': r.data_vencimento, 'valor': r.valor, 'placa': r.veiculo_investidor.veiculo.placa}
            for r in resumo['repasses']
        ]
        itens.sort(key=lambda i: i['vencimento'])
        self._tela('Contas a Pagar', reverse('financeiro:contas-pagar'))
        return {
            'total_vencido': brl(resumo['total_vencido']),
            'total_do_mes': brl(resumo['total_mes']),
            'total_pendente': brl(resumo['total_pendente']),
            'proximas_contas': [
                {**i, 'vencimento': _data(i['vencimento']), 'valor': brl(i['valor']),
                 'vencida': i['vencimento'] < hoje}
                for i in itens[:LIMITE_ITENS]
            ],
            'quantidade_pendente': len(itens),
        }

    def resultado_financeiro(self, ano: int = 0, mes: int = 0) -> dict:
        """Resultado de caixa (o mesmo do DRE): quanto entrou, quanto saiu, o resultado e as despesas
        por categoria. `ano` com 4 dígitos (0 = ano atual); `mes` de 1 a 12 (0 = o ano inteiro)."""
        if not self._pode('relatorios_financeiros'):
            return self._sem_permissao()
        from apps.financeiro.models import DespesaOperacional
        from apps.financeiro.resultado import CATEGORIA_REPASSE, resultado_caixa

        ano, mes, rotulo = _periodo(ano, mes)
        caixa = resultado_caixa(ano, mes)
        nomes = {**dict(DespesaOperacional.CATEGORIA), CATEGORIA_REPASSE: 'Repasse a investidores'}
        self._tela('DRE', f"{reverse('core:relatorio-dre')}?ano={ano}&mes={mes or ''}")
        return {
            'periodo': rotulo,
            'receita_recebida': brl(caixa['receita']),
            'despesa_paga': brl(caixa['despesa']),
            'resultado': brl(caixa['resultado']),
            'despesas_por_categoria': [
                {'categoria': nomes.get(cat, cat), 'total': brl(total)}
                for cat, total in sorted(caixa['despesa_por_categoria'].items(), key=lambda x: -x[1])
            ],
        }

    def resultado_por_veiculo(self, ano: int = 0, mes: int = 0) -> dict:
        """Quanto cada veículo faturou, gastou e o resultado no período, do melhor para o pior.
        `ano` com 4 dígitos (0 = ano atual); `mes` de 1 a 12 (0 = o ano inteiro)."""
        if not self._pode('frota_financeiro', 'relatorios_frota'):
            return self._sem_permissao()
        from apps.financeiro.resultado import resultado_por_veiculo
        from apps.fleet.models import Veiculo

        ano, mes, rotulo = _periodo(ano, mes)
        dados = resultado_por_veiculo(ano, mes)
        veiculos = Veiculo.objects.in_bulk([pk for pk in dados if pk is not None])
        linhas = sorted(
            (
                {'placa': v.placa, 'modelo': f'{v.marca} {v.modelo}', 'receita': d['receita'],
                 'despesa': d['despesa'], 'resultado': d['resultado']}
                for pk, d in dados.items() if (v := veiculos.get(pk))
            ),
            key=lambda x: -x['resultado'],
        )
        sem_veiculo = dados.get(None, {})
        self._tela('Relatório de Frota', f"{reverse('core:relatorio-frota')}?ano={ano}&mes={mes or ''}")
        return {
            'periodo': rotulo,
            'veiculos': [
                {**linha, 'receita': brl(linha['receita']), 'despesa': brl(linha['despesa']),
                 'resultado': brl(linha['resultado'])}
                for linha in linhas
            ],
            'despesas_sem_veiculo': brl(sem_veiculo.get('despesa', 0)),
        }

    def situacao_frota(self) -> dict:
        """Situação atual de cada veículo (disponível, em uso, reservado, em manutenção) e as
        devoluções previstas para os próximos 3 dias."""
        if not self._pode('frota_acessar'):
            return self._sem_permissao()
        from apps.contracts.models import Contrato
        from apps.fleet.models import Veiculo

        hoje = timezone.localdate()
        nomes = dict(Veiculo.SITUACAO)
        veiculos = list(Veiculo.objects.exclude(situacao='inativo').order_by('situacao', 'placa'))
        contagem = {}
        for v in veiculos:
            contagem[nomes[v.situacao]] = contagem.get(nomes[v.situacao], 0) + 1
        devolucoes = (
            Contrato.objects.filter(
                situacao__in=['ativo', 'aguardando_devolucao'],
                data_devolucao_prevista__date__lte=hoje + timedelta(days=3),
            ).select_related('cliente', 'veiculo').order_by('data_devolucao_prevista')
        )
        self._tela('Veículos', reverse('frota:lista'))
        return {
            'quantidade_por_situacao': contagem,
            'veiculos': [
                {'placa': v.placa, 'modelo': f'{v.marca} {v.modelo}', 'situacao': nomes[v.situacao]}
                for v in veiculos
            ],
            'devolucoes_previstas_ate_3_dias': [
                {'contrato': c.numero, 'cliente': c.cliente.nome_exibicao, 'placa': c.veiculo.placa,
                 'devolucao_prevista': timezone.localtime(c.data_devolucao_prevista).strftime('%d/%m/%Y %H:%M'),
                 'atrasada': c.data_devolucao_prevista < timezone.now()}
                for c in devolucoes[:LIMITE_ITENS]
            ],
        }
