from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.contracts.models import HistoricoContrato, PagamentoContrato, ParcelaContrato, Reserva
from apps.core.models import PerfilAcesso
from apps.financeiro.models import ContaReceber, MultaTransito
from apps.financeiro.resultado import resultado_por_veiculo
from apps.financeiro.tests import FinanceiroTestBase
from apps.fleet.models import HistoricoKmVeiculo, Veiculo
from apps.manutencao.models import OrdemManutencao


class CorrecaoVeiculoBase(FinanceiroTestBase):

    def setUp(self):
        super().setUp()
        self.gestor = User.objects.create_superuser('gestor_correcao', 'g@teste.com', 'senha123')
        self.correto = Veiculo.objects.create(
            placa='XYZ9K88', marca='Chevrolet', modelo='Onix', km_atual=30000,
            ano_fabricacao=2023, ano_modelo=2024, cor='Prata', grupo=self.grupo,
        )
        HistoricoKmVeiculo.objects.create(veiculo=self.veiculo, km=15000, origem='manutencao')
        self.veiculo.km_atual = 15000
        self.veiculo.save()

    def contrato_ativo(self, **kwargs):
        contrato = self.criar_contrato(
            situacao='ativo', data_saida=timezone.now() - timedelta(days=1), km_saida=15200, **kwargs,
        )
        self.veiculo.situacao = 'em_uso'
        self.veiculo.km_atual = 15200
        self.veiculo.save()
        return contrato


class CorrigirVeiculoContratoAtivoTests(CorrecaoVeiculoBase):

    def setUp(self):
        super().setUp()
        self.contrato = self.contrato_ativo()
        self.parcela = ParcelaContrato.objects.create(
            contrato=self.contrato, numero=1, valor=Decimal('700.00'),
            data_vencimento=timezone.localdate(),
        )
        self.parcela.quitar(Decimal('700.00'), 'pix', timezone.now(), self.gestor, '')

    def test_troca_o_veiculo_e_acerta_situacao_e_km_dos_dois_carros(self):
        self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado na saída', self.gestor, km_saida=30050)

        self.contrato.refresh_from_db()
        self.veiculo.refresh_from_db()
        self.correto.refresh_from_db()
        self.assertEqual(self.contrato.veiculo, self.correto)
        self.assertEqual(self.contrato.km_saida, 30050)
        self.assertEqual(self.contrato.situacao, 'ativo')
        self.assertEqual(self.veiculo.situacao, 'disponivel')
        self.assertEqual(self.veiculo.km_atual, 15000)
        self.assertEqual(self.correto.situacao, 'em_uso')
        self.assertEqual(self.correto.km_atual, 30050)

    def test_historico_de_km_sai_do_carro_errado_e_vai_para_o_correto(self):
        self.contrato.save()
        self.assertTrue(HistoricoKmVeiculo.objects.filter(veiculo=self.veiculo, contrato=self.contrato).exists())

        self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado na saída', self.gestor, km_saida=30050)

        self.assertFalse(HistoricoKmVeiculo.objects.filter(veiculo=self.veiculo, contrato=self.contrato).exists())
        registro = HistoricoKmVeiculo.objects.get(veiculo=self.correto, contrato=self.contrato)
        self.assertEqual((registro.km, registro.origem), (30050, 'contrato_saida'))

    def test_dinheiro_do_contrato_nao_muda_e_a_receita_passa_para_o_carro_correto(self):
        conta = ContaReceber.objects.get(contrato=self.contrato)
        antes = (conta.valor_total, conta.valor_pago, conta.situacao)
        parcelas_antes = list(self.contrato.parcelas.values_list('pk', 'valor', 'situacao'))
        pagamentos_antes = list(PagamentoContrato.objects.filter(contrato=self.contrato).values_list('pk', 'valor'))
        hoje = timezone.localdate()

        self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado na saída', self.gestor, km_saida=30050)

        conta.refresh_from_db()
        self.assertEqual((conta.valor_total, conta.valor_pago, conta.situacao), antes)
        self.assertEqual(list(self.contrato.parcelas.values_list('pk', 'valor', 'situacao')), parcelas_antes)
        self.assertEqual(
            list(PagamentoContrato.objects.filter(contrato=self.contrato).values_list('pk', 'valor')), pagamentos_antes,
        )
        resultado = resultado_por_veiculo(hoje.year, hoje.month)
        self.assertEqual(resultado[self.correto.pk]['receita'], Decimal('700.00'))
        self.assertEqual(resultado.get(self.veiculo.pk, {}).get('receita', Decimal('0')), Decimal('0'))

    def test_registra_no_historico_com_motivo_e_placas(self):
        self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado na saída', self.gestor, km_saida=30050)

        registro = HistoricoContrato.objects.get(contrato=self.contrato, acao='correcao_veiculo')
        self.assertEqual(registro.usuario, self.gestor)
        self.assertEqual(registro.motivo, 'Lançado o carro errado na saída')
        self.assertEqual(registro.dados['veiculo_anterior']['placa'], 'ABC1D23')
        self.assertEqual(registro.dados['veiculo_novo']['placa'], 'XYZ9K88')
        self.assertEqual(registro.dados['km_saida_anterior'], 15200)

    def test_retira_assinatura_feita_com_a_placa_errada(self):
        self.contrato.assinado_em = timezone.now()
        self.contrato.ip_assinatura = '10.0.0.1'
        self.contrato.save()

        avisos = self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado', self.gestor, km_saida=30050)

        self.contrato.refresh_from_db()
        self.assertIsNone(self.contrato.assinado_em)
        self.assertIsNone(self.contrato.ip_assinatura)
        self.assertTrue(any('assinatura' in aviso for aviso in avisos))

    def test_nao_mexe_no_km_do_carro_errado_se_ele_mudou_depois_da_saida(self):
        self.veiculo.km_atual = 16000
        self.veiculo.save()

        avisos = self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado', self.gestor, km_saida=30050)

        self.veiculo.refresh_from_db()
        self.assertEqual(self.veiculo.km_atual, 16000)
        self.assertTrue(any('ABC1D23' in aviso for aviso in avisos))

    def test_km_do_carro_correto_nunca_diminui(self):
        self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado', self.gestor, km_saida=29000)

        self.correto.refresh_from_db()
        self.assertEqual(self.correto.km_atual, 30000)

    def test_avisa_quando_o_carro_correto_e_de_outro_grupo(self):
        from apps.fleet.models import GrupoVeiculo
        outro = GrupoVeiculo.objects.create(nome='Grupo B', categoria=self.grupo.categoria, diaria=Decimal('150.00'))
        self.correto.grupo = outro
        self.correto.save()

        avisos = self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado', self.gestor, km_saida=30050)

        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.diaria, Decimal('100.00'))
        self.assertTrue(any('outro grupo' in aviso for aviso in avisos))


class BloqueiosDaCorrecaoTests(CorrecaoVeiculoBase):

    def setUp(self):
        super().setUp()
        self.contrato = self.contrato_ativo()

    def assert_nada_mudou(self):
        self.contrato.refresh_from_db()
        self.veiculo.refresh_from_db()
        self.correto.refresh_from_db()
        self.assertEqual(self.contrato.veiculo, self.veiculo)
        self.assertEqual(self.contrato.km_saida, 15200)
        self.assertEqual((self.veiculo.situacao, self.veiculo.km_atual), ('em_uso', 15200))
        self.assertEqual((self.correto.situacao, self.correto.km_atual), ('disponivel', 30000))
        self.assertFalse(HistoricoContrato.objects.filter(acao='correcao_veiculo').exists())

    def corrigir(self, veiculo=None, km_saida=30050):
        with self.assertRaises(ValidationError) as erro:
            self.contrato.corrigir_veiculo(veiculo or self.correto, 'Lançado o carro errado', self.gestor, km_saida=km_saida)
        self.assert_nada_mudou()
        return ' '.join(erro.exception.messages)

    def test_recusa_carro_que_nao_esta_disponivel(self):
        self.correto.situacao = 'manutencao'
        self.correto.save()
        with self.assertRaises(ValidationError) as erro:
            self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado', self.gestor, km_saida=30050)
        self.assertIn('Em Manutenção', ' '.join(erro.exception.messages))
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.veiculo, self.veiculo)

    def test_recusa_carro_em_outro_contrato(self):
        self.criar_contrato(veiculo=self.correto)
        self.assertIn('já está no contrato', self.corrigir())

    def test_recusa_carro_com_reserva_confirmada_de_outro_cliente(self):
        Reserva.objects.create(
            cliente=self.cliente, grupo_veiculo=self.grupo, veiculo=self.correto, situacao='confirmada',
            data_retirada=timezone.now() + timedelta(days=3), data_devolucao=timezone.now() + timedelta(days=5),
        )
        self.assertIn('reserva confirmada', self.corrigir())

    def test_recusa_o_mesmo_carro(self):
        self.veiculo.situacao = 'disponivel'
        self.veiculo.save()
        with self.assertRaises(ValidationError):
            self.contrato.corrigir_veiculo(self.veiculo, 'Lançado o carro errado', self.gestor, km_saida=1)

    def test_contrato_ativo_exige_km_de_saida(self):
        self.assertIn('KM de saída', self.corrigir(km_saida=None))

    def test_recusa_com_multa_vinculada_ao_carro_errado(self):
        MultaTransito.objects.create(
            veiculo=self.veiculo, contrato=self.contrato, data_infracao=timezone.localdate(),
            descricao='Velocidade', valor=Decimal('130.16'),
        )
        self.assertIn('multa', self.corrigir())

    def test_recusa_com_ordem_de_manutencao_vinculada(self):
        OrdemManutencao.objects.create(veiculo=self.veiculo, contrato=self.contrato, descricao='Pneu')
        self.assertIn('ordem de manutenção', self.corrigir())

    def test_recusa_contrato_ja_devolvido(self):
        self.contrato.situacao = 'aguardando_devolucao'
        self.contrato.save()
        with self.assertRaises(ValidationError):
            self.contrato.corrigir_veiculo(self.correto, 'Lançado o carro errado', self.gestor, km_saida=30050)
        self.correto.refresh_from_db()
        self.assertEqual(self.correto.situacao, 'disponivel')


class CorrigirVeiculoContratoAbertoTests(CorrecaoVeiculoBase):

    def test_contrato_aberto_so_troca_o_carro(self):
        contrato = self.criar_contrato()

        contrato.corrigir_veiculo(self.correto, 'Selecionado o carro errado', self.gestor)

        contrato.refresh_from_db()
        self.veiculo.refresh_from_db()
        self.correto.refresh_from_db()
        self.assertEqual(contrato.veiculo, self.correto)
        self.assertIsNone(contrato.km_saida)
        self.assertEqual((self.veiculo.situacao, self.veiculo.km_atual), ('disponivel', 15000))
        self.assertEqual((self.correto.situacao, self.correto.km_atual), ('disponivel', 30000))

    def test_contrato_vindo_de_reserva_leva_a_reserva_junto(self):
        reserva = Reserva.objects.create(
            cliente=self.cliente, grupo_veiculo=self.grupo, veiculo=self.veiculo, situacao='ativa',
            data_retirada=timezone.now(), data_devolucao=timezone.now() + timedelta(days=5),
        )
        self.veiculo.situacao = 'reservado'
        self.veiculo.save()
        contrato = self.criar_contrato(reserva=reserva)

        contrato.corrigir_veiculo(self.correto, 'Selecionado o carro errado', self.gestor)

        reserva.refresh_from_db()
        self.veiculo.refresh_from_db()
        self.correto.refresh_from_db()
        self.assertEqual(reserva.veiculo, self.correto)
        self.assertEqual(self.veiculo.situacao, 'disponivel')
        self.assertEqual(self.correto.situacao, 'reservado')


class CorrigirVeiculoTelaTests(CorrecaoVeiculoBase):

    def setUp(self):
        super().setUp()
        self.contrato = self.contrato_ativo()
        self.url = reverse('contratos:corrigir-veiculo', args=[self.contrato.pk])

    def test_gestor_corrige_pela_tela(self):
        self.client.force_login(self.gestor)
        self.assertContains(self.client.get(self.url), 'XYZ9K88')

        resposta = self.client.post(self.url, {
            'veiculo': self.correto.pk, 'km_saida': 30050, 'motivo': 'Lançado o carro errado na saída',
        })

        self.assertRedirects(resposta, reverse('contratos:detalhe', args=[self.contrato.pk]))
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.veiculo, self.correto)

    def test_motivo_e_obrigatorio(self):
        self.client.force_login(self.gestor)
        resposta = self.client.post(self.url, {'veiculo': self.correto.pk, 'km_saida': 30050, 'motivo': ''})

        self.assertEqual(resposta.status_code, 200)
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.veiculo, self.veiculo)

    def test_quem_so_opera_contrato_nao_corrige(self):
        perfil = PerfilAcesso.criar('Operador')
        perfil.definir_permissoes(['contratos_consultar', 'contratos_operar'])
        operador = User.objects.create_user('operador_correcao', password='Senha-forte-123')
        operador.groups.add(perfil.grupo)
        self.client.force_login(operador)

        resposta = self.client.post(self.url, {
            'veiculo': self.correto.pk, 'km_saida': 30050, 'motivo': 'Lançado o carro errado na saída',
        })

        self.assertNotEqual(resposta.get('Location'), reverse('contratos:detalhe', args=[self.contrato.pk]))
        self.contrato.refresh_from_db()
        self.assertEqual(self.contrato.veiculo, self.veiculo)
        self.assertNotContains(
            self.client.get(reverse('contratos:detalhe', args=[self.contrato.pk])), 'Corrigir veículo',
        )

    def test_opcao_aparece_no_menu_do_gestor(self):
        self.client.force_login(self.gestor)
        self.assertContains(self.client.get(reverse('contratos:detalhe', args=[self.contrato.pk])), self.url)
