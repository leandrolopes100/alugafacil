from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.template import Context, Template
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.contracts.models import ParcelaContrato

from .models import DespesaOperacional, MultaTransito, ParcelaDespesa
from .tests import FinanceiroTestBase


class UrlPaginaTagTests(TestCase):

    def renderizar(self, querystring, numero, param='page'):
        request = RequestFactory().get(f'/lista/?{querystring}')
        template = Template('{% load core_tags %}{% url_pagina numero param %}')
        return template.render(Context({'request': request, 'numero': numero, 'param': param}))

    def test_troca_so_a_pagina_e_mantem_os_filtros(self):
        url = self.renderizar('situacao=pago&page=2&busca=joao', 3)

        self.assertEqual(url, '?situacao=pago&amp;page=3&amp;busca=joao')

    def test_parametro_proprio_nao_mexe_na_outra_paginacao(self):
        url = self.renderizar('pg_atraso=2', 4, 'pg_proximas')

        self.assertEqual(url, '?pg_atraso=2&amp;pg_proximas=4')


class PaginacaoTelasFinanceiroTests(FinanceiroTestBase):

    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('gestor_pag', 'pag@teste.com', 'senha123'))
        self.hoje = timezone.localdate()

    def test_despesas_avanca_alem_da_pagina_2(self):
        mes = self.hoje.strftime('%Y-%m')
        DespesaOperacional.objects.bulk_create([
            DespesaOperacional(categoria='lavagem', descricao=f'Lavagem {i}',
                               valor=Decimal('10.00'), data_competencia=self.hoje)
            for i in range(65)
        ])

        resposta = self.client.get(reverse('financeiro:despesas'), {'mes': mes, 'page': 2})

        self.assertEqual(resposta.context['page_obj'].number, 2)
        self.assertContains(resposta, f'href="?mes={mes}&amp;page=3"')
        self.assertContains(resposta, f'href="?mes={mes}&amp;page=1"')

    def test_contas_a_pagar_pagina_a_lista_com_filtro_e_total_de_tudo(self):
        seguro = DespesaOperacional.objects.create(
            categoria='seguro', descricao='Seguro frota', valor=Decimal('350.00'),
            data_competencia=self.hoje,
        )
        lavagem = DespesaOperacional.objects.create(
            categoria='lavagem', descricao='Lavagem', valor=Decimal('99.00'),
            data_competencia=self.hoje,
        )
        ParcelaDespesa.objects.bulk_create([
            ParcelaDespesa(despesa=seguro, numero=i, valor=Decimal('10.00'),
                           data_vencimento=self.hoje + timedelta(days=i))
            for i in range(1, 36)
        ])
        ParcelaDespesa.objects.create(despesa=lavagem, numero=1, valor=Decimal('99.00'),
                                      data_vencimento=self.hoje + timedelta(days=1))

        resposta = self.client.get(reverse('financeiro:contas-pagar'), {'categoria': 'seguro', 'page': 2})

        pagina = resposta.context['page_obj']
        self.assertEqual(pagina.number, 2)
        self.assertEqual(len(pagina.object_list), 5)
        self.assertEqual(resposta.context['total_listado'], Decimal('350.00'))
        self.assertEqual(resposta.context['modo_inicial'], 'lista')
        self.assertContains(resposta, 'href="?categoria=seguro&amp;page=1"')

    def test_contas_a_pagar_sem_filtro_na_pagina_2_abre_no_modo_lista(self):
        resposta = self.client.get(reverse('financeiro:contas-pagar'), {'page': 2})

        self.assertEqual(resposta.context['modo_inicial'], 'lista')

    def test_multas_mostra_a_navegacao_quando_passa_de_uma_pagina(self):
        MultaTransito.objects.bulk_create([
            MultaTransito(veiculo=self.veiculo, data_infracao=self.hoje - timedelta(days=200 + i),
                          descricao=f'Infração {i}', valor=Decimal('88.38'))
            for i in range(21)
        ])

        resposta = self.client.get(reverse('financeiro:multas'))

        self.assertContains(resposta, 'Mostrando 1–20 de 21 multas')
        self.assertContains(resposta, 'href="?page=2"')

    def test_agenda_pagina_as_proximas_sem_mexer_nos_totais(self):
        contrato = self.criar_contrato()
        ParcelaContrato.objects.bulk_create([
            ParcelaContrato(contrato=contrato, numero=i, valor=Decimal('100.00'),
                            data_vencimento=self.hoje + timedelta(days=10 + i))
            for i in range(1, 26)
        ])

        resposta = self.client.get(reverse('financeiro:agenda'), {'pg_proximas': 2})

        self.assertEqual(len(resposta.context['proximas']), 25)
        self.assertEqual(resposta.context['pagina_proximas'].number, 2)
        self.assertEqual(len(resposta.context['pagina_proximas'].object_list), 5)
        self.assertContains(resposta, 'Próximas — 25 cobranças')
        self.assertContains(resposta, 'Mostrando 21–25 de 25 parcelas')


class PaginacaoListasCadastroTests(FinanceiroTestBase):

    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('gestor_cad', 'cad@teste.com', 'senha123'))

    def test_clientes_pagina_2_mantem_a_busca(self):
        from apps.customers.models import Cliente
        Cliente.objects.bulk_create([Cliente(nome=f'Maria {i:02d}') for i in range(25)])

        resposta = self.client.get(reverse('clientes:lista'), {'busca': 'Maria', 'page': 2})

        self.assertEqual(resposta.context['page_obj'].paginator.count, 25)
        self.assertContains(resposta, 'Mostrando 21–25 de 25 clientes')
        self.assertContains(resposta, 'href="?busca=Maria&amp;page=1"')


class PaginacaoRelatoriosTests(FinanceiroTestBase):

    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('gestor_rel', 'rel@teste.com', 'senha123'))

    def test_relatorio_de_contratos_lista_os_contratos_do_periodo(self):
        contrato = self.criar_contrato()

        resposta = self.client.get(reverse('core:relatorio-contratos'),
                                   {'ano': timezone.localdate().year, 'mes': ''})

        self.assertContains(resposta, contrato.numero)
        self.assertNotContains(resposta, 'Nenhum contrato no período')
