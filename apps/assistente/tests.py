from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.contracts.models import ParcelaContrato
from apps.financeiro.tests import FinanceiroTestBase

from .ferramentas import Ferramentas
from .seguranca import banco_e_demo, motivo_indisponivel
from .servico import Resposta
from .templatetags.assistente_tags import texto_assistente


class BancoDemoTests(SimpleTestCase):

    def test_reconhece_o_banco_demo(self):
        self.assertTrue(banco_e_demo('C:/projeto/db_demo.sqlite3'))

    def test_banco_real_nao_e_demo(self):
        self.assertFalse(banco_e_demo('C:/projeto/db.sqlite3'))
        self.assertFalse(banco_e_demo('alugafacil'))
        self.assertFalse(banco_e_demo('C:/demo/db.sqlite3'))


class TravaDoAssistenteTests(SimpleTestCase):

    @override_settings(GEMINI_API_KEY='')
    def test_sem_chave_fica_desligado(self):
        self.assertIn('chave do Gemini', motivo_indisponivel())

    @override_settings(GEMINI_API_KEY='chave-teste', ASSISTENTE_SOMENTE_DEMO=True)
    def test_com_banco_real_recusa_responder(self):
        with patch('apps.assistente.seguranca.banco_e_demo', return_value=False):
            self.assertIn('banco de demonstração', motivo_indisponivel())

    @override_settings(GEMINI_API_KEY='chave-teste', ASSISTENTE_SOMENTE_DEMO=True)
    def test_com_banco_demo_libera(self):
        with patch('apps.assistente.seguranca.banco_e_demo', return_value=True):
            self.assertIsNone(motivo_indisponivel())

    @override_settings(GEMINI_API_KEY='chave-teste', ASSISTENTE_SOMENTE_DEMO=False)
    def test_trava_desligada_libera_qualquer_banco(self):
        with patch('apps.assistente.seguranca.banco_e_demo', return_value=False):
            self.assertIsNone(motivo_indisponivel())


class FerramentasTests(FinanceiroTestBase):

    def setUp(self):
        super().setUp()
        self.gestor = User.objects.create_superuser('gestor_assist', 'g@teste.com', 'senha123')
        self.sem_acesso = User.objects.create_user('atendente_assist', 'a@teste.com', 'senha123')
        contrato = self.criar_contrato()
        self.hoje = timezone.localdate()
        ParcelaContrato.objects.create(contrato=contrato, numero=1, valor=Decimal('300.00'),
                                       data_vencimento=self.hoje + timedelta(days=2))

    def test_sem_permissao_nenhuma_ferramenta_devolve_dados(self):
        ferramentas = Ferramentas(self.sem_acesso)
        for ferramenta in ferramentas.lista():
            self.assertEqual(set(ferramenta()), {'erro'}, ferramenta.__name__)
        self.assertEqual(ferramentas.telas, {})

    def test_cobrancas_traz_a_parcela_da_semana_e_a_tela_de_origem(self):
        ferramentas = Ferramentas(self.gestor)

        dados = ferramentas.cobrancas_proximos_dias(7)

        self.assertEqual(dados['quantidade_a_vencer'], 1)
        self.assertEqual(dados['parcelas_a_vencer'][0]['valor'], 'R$ 300,00')
        self.assertEqual(dados['parcelas_a_vencer'][0]['placa'], 'ABC1D23')
        self.assertIn(reverse('financeiro:agenda'), ferramentas.telas)

    def test_nao_devolve_dados_pessoais_sensiveis(self):
        self.cliente.cpf = '529.982.247-25'
        self.cliente.save()
        ferramentas = Ferramentas(self.gestor)

        texto = str([ferramenta() for ferramenta in ferramentas.lista()])

        self.assertNotIn('529.982.247-25', texto)
        self.assertNotIn('52998224725', texto)

    def test_todas_as_ferramentas_rodam_sem_erro(self):
        ferramentas = Ferramentas(self.gestor)
        for ferramenta in ferramentas.lista():
            self.assertNotIn('erro', ferramenta(), ferramenta.__name__)
        self.assertEqual(ferramentas.resultado_financeiro(2026, 13)['periodo'], 'ano de 2026')


class TextoAssistenteTests(SimpleTestCase):

    def test_escapa_html_e_aceita_negrito_e_lista(self):
        html = texto_assistente('Total **R$ 10,00**\n- <script>x</script>\n- item 2')

        self.assertIn('<strong>R$ 10,00</strong>', html)
        self.assertIn('<li>&lt;script&gt;x&lt;/script&gt;</li>', html)
        self.assertNotIn('<script>', html)


@override_settings(GEMINI_API_KEY='chave-teste')
class PerguntarViewTests(FinanceiroTestBase):

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client.force_login(User.objects.create_superuser('gestor_view', 'v@teste.com', 'senha123'))
        self.url = reverse('assistente:perguntar')

    def test_banco_real_bloqueia_sem_chamar_o_gemini(self):
        with patch('apps.assistente.views.perguntar') as perguntar:
            resposta = self.client.post(self.url, {'pergunta': 'Quem está atrasado?'})

        perguntar.assert_not_called()
        self.assertContains(resposta, 'banco de demonstração')

    @patch('apps.assistente.views.motivo_indisponivel', return_value=None)
    def test_responde_mostra_atalho_e_guarda_o_historico(self, _):
        retorno = Resposta(texto='São **2** clientes.', telas={'/relatorios/inadimplencia/': 'Inadimplência'})
        with patch('apps.assistente.views.perguntar', return_value=retorno) as perguntar:
            self.client.post(self.url, {'pergunta': 'Quem está atrasado?'})
            resposta = self.client.post(self.url, {'pergunta': 'E o maior?'})

        self.assertContains(resposta, 'São <strong>2</strong> clientes.')
        self.assertContains(resposta, 'href="/relatorios/inadimplencia/"')
        historico_enviado = perguntar.call_args_list[1].args[2]
        self.assertEqual([m['texto'] for m in historico_enviado], ['Quem está atrasado?', 'São **2** clientes.'])

    @patch('apps.assistente.views.motivo_indisponivel', return_value=None)
    @patch('apps.assistente.views.LIMITE_DIARIO', 1)
    def test_limite_diario(self, _):
        with patch('apps.assistente.views.perguntar', return_value=Resposta(texto='ok')) as perguntar:
            self.client.post(self.url, {'pergunta': 'primeira'})
            resposta = self.client.post(self.url, {'pergunta': 'segunda'})

        self.assertEqual(perguntar.call_count, 1)
        self.assertContains(resposta, 'limite de 1 perguntas por dia')

    def test_botao_flutuante_aparece_com_chave_configurada(self):
        resposta = self.client.get(reverse('core:dashboard'))

        self.assertContains(resposta, 'class="alugaia-botao"')
        self.assertContains(resposta, 'id="painelAssistente"')

    @patch('apps.assistente.views.motivo_indisponivel', return_value=None)
    def test_conversa_continua_visivel_ao_trocar_de_tela(self, _):
        with patch('apps.assistente.views.perguntar', return_value=Resposta(texto='São **2** clientes.')):
            self.client.post(self.url, {'pergunta': 'Quem está atrasado?'})

        resposta = self.client.get(reverse('core:dashboard'))

        self.assertContains(resposta, '<div class="assist-pergunta">Quem está atrasado?</div>')
        self.assertContains(resposta, 'São <strong>2</strong> clientes.')
        self.assertNotContains(resposta, 'id="assistenteVazio"')

    @override_settings(GEMINI_API_KEY='')
    def test_sem_chave_o_botao_nao_aparece(self):
        self.assertNotContains(self.client.get(reverse('core:dashboard')), 'painelAssistente')
