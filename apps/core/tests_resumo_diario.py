from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.contracts.models import Contrato, PagamentoContrato, ParcelaContrato
from apps.customers.models import Cliente, CNHCliente
from apps.financeiro.models import ConfiguracaoLocadora, MultaTransito, NotificacaoCobranca
from apps.fleet.models import CategoriaVeiculo, DocumentoVeiculo, GrupoVeiculo, Veiculo
from apps.manutencao.models import AlertaManutencao

from .resumo_diario import enviar_resumo_diario, montar_resumo


class ResumoDiarioTests(TestCase):

    def setUp(self):
        self.hoje = timezone.localdate()
        categoria = CategoriaVeiculo.objects.create(nome='Economico')
        self.grupo = GrupoVeiculo.objects.create(nome='Grupo A', categoria=categoria, diaria=Decimal('100.00'))
        self.veiculo = self.criar_veiculo('ABC1D23')
        self.cliente = Cliente.objects.create(nome='Carlos Souza', email='carlos@gmail.com')
        self.config = ConfiguracaoLocadora.obter()
        self.config.emails_resumo_diario = 'dono@gmail.com\nsocio@gmail.com'
        self.config.save()

    def criar_veiculo(self, placa, **kwargs):
        return Veiculo.objects.create(
            placa=placa, marca='Fiat', modelo='Argo', ano_fabricacao=2023, ano_modelo=2024,
            cor='Branco', grupo=self.grupo, **kwargs,
        )

    def criar_contrato(self, devolucao, situacao='ativo', **kwargs):
        dados = dict(
            cliente=self.cliente, veiculo=self.veiculo, diaria=Decimal('100.00'),
            data_devolucao_prevista=devolucao, situacao=situacao,
        )
        dados.update(kwargs)
        return Contrato.objects.create(**dados)

    def criar_parcela(self, contrato, dias_desde_vencimento, numero=2, **kwargs):
        return ParcelaContrato.objects.create(
            contrato=contrato, numero=numero, valor=Decimal('700.00'),
            data_vencimento=self.hoje - timedelta(days=dias_desde_vencimento), **kwargs,
        )

    def hoje_as(self, hora):
        return timezone.make_aware(timezone.datetime.combine(self.hoje, timezone.datetime.min.time()).replace(hour=hora))

    def test_devolucoes_de_hoje_e_atrasadas(self):
        hoje = self.criar_contrato(self.hoje_as(23))
        atrasado = self.criar_contrato(
            timezone.now() - timedelta(days=2), veiculo=self.criar_veiculo('XYZ9A87')
        )
        self.criar_contrato(timezone.now() + timedelta(days=5), veiculo=self.criar_veiculo('QWE1R23'))
        resumo = montar_resumo(self.hoje)
        self.assertEqual(resumo['devolucoes_hoje'], [hoje])
        self.assertEqual(resumo['devolucoes_atrasadas'], [atrasado])

    def test_parcelas_vencendo_hoje_e_em_atraso_com_totais(self):
        contrato = self.criar_contrato(timezone.now() + timedelta(days=30))
        self.criar_parcela(contrato, 0, numero=2)
        self.criar_parcela(contrato, 5, numero=3)
        self.criar_parcela(contrato, 6, numero=4, situacao='pago')
        resumo = montar_resumo(self.hoje)
        self.assertEqual(len(resumo['vencem_hoje']), 1)
        self.assertEqual(resumo['total_vencem_hoje'], Decimal('700.00'))
        self.assertEqual(len(resumo['em_atraso']), 1)
        self.assertGreaterEqual(resumo['total_em_atraso'], Decimal('700.00'))

    def test_recebido_ontem_ignora_caucao_e_outros_dias(self):
        contrato = self.criar_contrato(timezone.now() + timedelta(days=30))
        ontem = timezone.now() - timedelta(days=1)
        PagamentoContrato.objects.create(contrato=contrato, forma_pagamento='pix', tipo='locacao',
                                         valor=Decimal('300.00'), data_pagamento=ontem)
        PagamentoContrato.objects.create(contrato=contrato, forma_pagamento='pix', tipo='caucao',
                                         valor=Decimal('1000.00'), data_pagamento=ontem)
        PagamentoContrato.objects.create(contrato=contrato, forma_pagamento='pix', tipo='locacao',
                                         valor=Decimal('50.00'))
        self.assertEqual(montar_resumo(self.hoje)['recebido_ontem'], Decimal('300.00'))

    def test_documentos_respeitam_dias_de_alerta_e_ignoram_veiculo_inativo(self):
        vence = DocumentoVeiculo.objects.create(veiculo=self.veiculo, tipo='seguro',
                                                data_validade=self.hoje + timedelta(days=10), dias_alerta=30)
        vencido = DocumentoVeiculo.objects.create(veiculo=self.veiculo, tipo='crlv',
                                                  data_validade=self.hoje - timedelta(days=3))
        DocumentoVeiculo.objects.create(veiculo=self.veiculo, tipo='extintor',
                                        data_validade=self.hoje + timedelta(days=40), dias_alerta=30)
        inativo = self.criar_veiculo('INA0A00', situacao='inativo')
        DocumentoVeiculo.objects.create(veiculo=inativo, tipo='crlv', data_validade=self.hoje - timedelta(days=1))
        self.assertEqual(montar_resumo(self.hoje)['documentos'], [vencido, vence])

    def test_cnh_so_de_motorista_com_contrato_em_andamento(self):
        self.criar_contrato(timezone.now() + timedelta(days=30))
        cnh = CNHCliente.objects.create(cliente=self.cliente, numero='12345678900', estado_emissor='SP',
                                        categoria='B', validade=self.hoje + timedelta(days=20))
        sem_contrato = Cliente.objects.create(nome='Ana Lima')
        CNHCliente.objects.create(cliente=sem_contrato, numero='98765432100', estado_emissor='SP',
                                  categoria='B', validade=self.hoje - timedelta(days=1))
        self.assertEqual(montar_resumo(self.hoje)['cnhs'], [cnh])

    def test_manutencao_vencida_e_multas_pendentes(self):
        alerta = AlertaManutencao.objects.create(veiculo=self.veiculo, descricao='Troca de óleo',
                                                 tipo_alerta='data', data_proximo_servico=self.hoje)
        resumo = montar_resumo(self.hoje)
        self.assertEqual(resumo['manutencoes'], [alerta])
        self.assertEqual(resumo['multas_pendentes'], MultaTransito.objects.filter(
            situacao='pendente_identificacao').count())

    def test_sem_email_so_aparece_com_cobranca_ligada(self):
        self.cliente.email = ''
        self.cliente.save()
        self.criar_parcela(self.criar_contrato(timezone.now() + timedelta(days=30)), 1)
        self.assertEqual(montar_resumo(self.hoje)['sem_email'], [])
        self.config.cobranca_email_ativa = True
        self.config.save()
        self.assertEqual(montar_resumo(self.hoje)['sem_email'], [self.cliente])

    def test_cobrancas_por_email_de_ontem(self):
        parcela = self.criar_parcela(self.criar_contrato(timezone.now() + timedelta(days=30)), 1)
        NotificacaoCobranca.objects.create(parcela=parcela, canal='email', etapa='d0', valor=parcela.valor,
                                           enviado_em=timezone.now() - timedelta(days=1))
        NotificacaoCobranca.objects.create(parcela=parcela, canal='whatsapp', etapa='d0', valor=parcela.valor,
                                           enviado_em=timezone.now() - timedelta(days=1))
        self.assertEqual(montar_resumo(self.hoje)['cobrancas_email_ontem'], 1)

    def test_envia_para_todos_os_destinatarios(self):
        contrato = self.criar_contrato(self.hoje_as(23))
        self.criar_parcela(contrato, 2)
        DocumentoVeiculo.objects.create(veiculo=self.veiculo, tipo='seguro', data_validade=self.hoje + timedelta(days=5))
        enviar_resumo_diario(self.hoje)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ['dono@gmail.com', 'socio@gmail.com'])
        self.assertIn('1 devolução', email.subject)
        self.assertIn('em atraso', email.subject)
        self.assertIn('1 documento a renovar', email.subject)
        self.assertIn('ABC1D23', email.body)
        self.assertIn('Seguro do ABC1D23', email.alternatives[0][0])
        self.assertNotIn('&lt;', email.body)

    def test_dia_tranquilo_tambem_envia(self):
        enviar_resumo_diario(self.hoje)
        self.assertIn('Nenhuma pendência', mail.outbox[0].body)

    def test_sem_destinatario_nao_envia(self):
        self.config.emails_resumo_diario = ''
        self.config.save()
        resultado = enviar_resumo_diario(self.hoje)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(resultado['destinatarios'], [])

    def test_comando_simular_mostra_sem_enviar(self):
        saida = StringIO()
        call_command('enviar_resumo_diario', '--simular', stdout=saida)
        self.assertIn('Assunto: Resumo do dia', saida.getvalue())
        self.assertEqual(len(mail.outbox), 0)
