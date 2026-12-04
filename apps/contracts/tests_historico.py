from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from apps.customers.models import CNHCliente

from .models import Contrato, HistoricoContrato, ParcelaContrato
from .tests import ContratosTestBase


class HistoricoDoFluxoTests(ContratosTestBase):

    def setUp(self):
        super().setUp()
        self.gestor = User.objects.create_superuser('gestor_hist', 'h@teste.com', 'senha123')
        self.client.force_login(self.gestor)
        CNHCliente.objects.create(
            cliente=self.cliente, numero='12345678900', estado_emissor='SP',
            categoria='b', validade=timezone.localdate() + timedelta(days=365),
        )

    def acoes(self, contrato):
        return list(contrato.historico.order_by('criado_em', 'pk').values_list('acao', flat=True))

    def test_fluxo_completo_fica_registrado_com_usuario(self):
        contrato = self.criar_contrato(caucao_valor=Decimal('0.00'), criado_por=self.gestor)
        devolucao = timezone.localtime(contrato.data_devolucao_prevista).strftime('%Y-%m-%dT%H:%M')
        self.client.post(reverse('contratos:checkout', args=[contrato.pk]), {
            'data_devolucao_prevista': devolucao, 'km_saida': 1000, 'combustivel_saida': 'cheio',
            'caucao_situacao': 'pendente',
        })
        Contrato.objects.filter(pk=contrato.pk).update(data_saida=timezone.now() - timedelta(days=2))
        checkin = {
            'data_devolucao_real': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
            'km_devolucao': '1300', 'combustivel_devolucao': 'cheio', 'obs_devolucao': '',
            'motivo_encerramento': 'cliente_solicitou',
        }
        self.client.post(reverse('contratos:checkin', args=[contrato.pk]), checkin)
        self.client.post(reverse('contratos:reverter-checkin', args=[contrato.pk]))
        self.client.post(reverse('contratos:checkin', args=[contrato.pk]), checkin)
        self.client.post(reverse('contratos:encerrar', args=[contrato.pk]))

        contrato.refresh_from_db()
        self.assertEqual(contrato.situacao, 'encerrado')
        acoes = self.acoes(contrato)
        for acao in ('criacao', 'checkout', 'checkin', 'reversao_checkin', 'encerramento'):
            self.assertIn(acao, acoes)
        self.assertLess(acoes.index('criacao'), acoes.index('checkout'))
        self.assertEqual(acoes[-1], 'encerramento')
        self.assertFalse(contrato.historico.filter(usuario__isnull=True).exists())
        checkout = contrato.historico.get(acao='checkout')
        self.assertEqual(checkout.descricao, 'Saída do veículo ABC1D23 com 1.000 km, combustível Cheio.')
        self.assertEqual((checkout.situacao_anterior, checkout.situacao_nova), ('aberto', 'ativo'))

    def test_adicional_e_avaria_ficam_registrados(self):
        contrato = self.criar_contrato()
        self.client.post(reverse('contratos:adicionais', args=[contrato.pk]), {
            'tipo': 'gps', 'descricao': 'GPS portátil', 'diaria': '10.00', 'quantidade': 1,
        })
        self.client.post(reverse('contratos:avarias', args=[contrato.pk]), {
            'descricao': 'Risco na porta', 'localizacao': 'Porta', 'valor_cobrado': '250.00', 'situacao': 'identificada',
        })

        adicional = contrato.historico.get(acao='inclusao_adicional')
        avaria = contrato.historico.get(acao='registro_avaria')
        self.assertEqual(adicional.descricao, 'GPS: GPS portátil — R$ 10,00/dia x 1.')
        self.assertEqual(avaria.descricao, 'Risco na porta — R$ 250,00.')
        self.assertEqual(avaria.usuario, self.gestor)

    def test_assinatura_registra_o_cliente_sem_usuario(self):
        contrato = self.criar_contrato()
        self.client.logout()

        self.client.post(reverse('contratos:assinar', args=[contrato.token_assinatura]), REMOTE_ADDR='10.1.2.3')

        registro = contrato.historico.get(acao='assinatura')
        self.assertIsNone(registro.usuario)
        self.assertIn('10.1.2.3', registro.descricao)

    def test_contrato_retroativo_marca_na_criacao(self):
        contrato = self.criar_contrato(origem_retroativa=True, situacao='ativo', data_saida=timezone.now())

        self.assertIn('registro retroativo', contrato.historico.get(acao='criacao').descricao)


class LinhaDoTempoTests(ContratosTestBase):

    def setUp(self):
        super().setUp()
        self.gestor = User.objects.create_superuser('gestor_tempo', 't@teste.com', 'senha123')

    def test_junta_historico_e_pagamentos_do_mais_novo_para_o_mais_antigo(self):
        contrato = self.criar_contrato(situacao='ativo', data_saida=timezone.now())
        parcela = ParcelaContrato.objects.create(
            contrato=contrato, numero=1, valor=Decimal('700.00'), data_vencimento=timezone.localdate(),
        )
        parcela.quitar(Decimal('700.00'), 'pix', timezone.now(), self.gestor, '')

        eventos = contrato.linha_do_tempo()

        self.assertEqual([e['titulo'] for e in eventos], ['Pagamento Registrado', 'Contrato Criado'])
        self.assertEqual(eventos[0]['descricao'], 'R$ 700,00 — Locação, PIX.')
        self.assertEqual(eventos[0]['usuario'], self.gestor)

    def test_aparece_na_tela_do_contrato(self):
        contrato = self.criar_contrato()
        self.client.force_login(self.gestor)

        resposta = self.client.get(reverse('contratos:detalhe', args=[contrato.pk]))

        self.assertContains(resposta, 'id="historico-contrato"')
        self.assertContains(resposta, 'Contrato Criado')
        self.assertContains(resposta, 'Veículo ABC1D23, diária R$ 100,00')

    def test_registro_antigo_ou_incompleto_nao_quebra_a_tela(self):
        contrato = self.criar_contrato()
        HistoricoContrato.objects.create(contrato=contrato, acao='prorrogacao', dados={'formato': 'antigo'})
        HistoricoContrato.objects.create(contrato=contrato, acao='cancelamento')

        titulos = [e['titulo'] for e in contrato.linha_do_tempo()]

        self.assertIn('Prorrogação', titulos)
        self.assertIn('Cancelamento', titulos)


class HistoricoSoLeituraNoAdminTests(ContratosTestBase):

    def test_admin_nao_cria_edita_nem_apaga(self):
        self.client.force_login(User.objects.create_superuser('admin_hist', 'a@teste.com', 'senha123'))
        registro = self.criar_contrato().historico.get()

        self.assertEqual(self.client.get(reverse('admin:contracts_historicocontrato_add')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('admin:contracts_historicocontrato_delete', args=[registro.pk])).status_code, 403,
        )
        self.client.post(reverse('admin:contracts_historicocontrato_change', args=[registro.pk]), {'motivo': 'alterado'})
        registro.refresh_from_db()
        self.assertEqual(registro.motivo, '')
        self.assertTrue(HistoricoContrato.objects.filter(pk=registro.pk).exists())
        self.assertEqual(Contrato.objects.count(), 1)
