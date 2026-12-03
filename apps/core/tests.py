from django.test import SimpleTestCase, TestCase

from .templatetags.core_tags import absoluto, brl, documento, km, telefone
from .utils import numero_whatsapp


class NumeroWhatsappTests(SimpleTestCase):

    def test_celular_com_mascara(self):
        self.assertEqual(numero_whatsapp('(11) 98765-4321'), '5511987654321')

    def test_celular_ja_com_codigo_do_pais(self):
        self.assertEqual(numero_whatsapp('+55 11 98765-4321'), '5511987654321')

    def test_celular_antigo_sem_nono_digito_recebe_o_9(self):
        self.assertEqual(numero_whatsapp('11 8765-4321'), '5511987654321')

    def test_telefone_fixo_e_recusado(self):
        self.assertIsNone(numero_whatsapp('(11) 3456-7890'))

    def test_vazio_ou_incompleto_e_recusado(self):
        self.assertIsNone(numero_whatsapp(''))
        self.assertIsNone(numero_whatsapp(None))
        self.assertIsNone(numero_whatsapp('98765-4321'))



class FiltrosDeFormatacaoTests(SimpleTestCase):

    def test_brl_com_milhar_e_centavos(self):
        self.assertEqual(brl(1234567.5), 'R$ 1.234.567,50')

    def test_brl_negativo_leva_sinal_antes_do_simbolo(self):
        self.assertEqual(brl(-750.02), '− R$ 750,02')

    def test_brl_vazio_ou_invalido_vira_zero(self):
        self.assertEqual(brl(None), 'R$ 0,00')
        self.assertEqual(brl('abc'), 'R$ 0,00')

    def test_brl_arredondado_para_zero_nao_fica_negativo(self):
        self.assertEqual(brl(-0.001), 'R$ 0,00')

    def test_absoluto_tira_o_sinal(self):
        self.assertEqual(brl(absoluto(-750.02)), 'R$ 750,02')
        self.assertEqual(absoluto(None), 0)

    def test_km_com_milhar(self):
        self.assertEqual(km(42000), '42.000 km')
        self.assertEqual(km(0), '0 km')

    def test_km_vazio(self):
        self.assertEqual(km(None), '—')

    def test_documento_formata_cpf_e_cnpj(self):
        self.assertEqual(documento('15334007091'), '153.340.070-91')
        self.assertEqual(documento('12345678000190'), '12.345.678/0001-90')
        self.assertEqual(documento('153.340.070-91'), '153.340.070-91')

    def test_documento_fora_do_padrao_volta_como_veio(self):
        self.assertEqual(documento('RG 1234'), 'RG 1234')
        self.assertEqual(documento(None), '')

    def test_telefone_celular_e_fixo(self):
        self.assertEqual(telefone('48998560833'), '(48) 99856-0833')
        self.assertEqual(telefone('4832345678'), '(48) 3234-5678')
        self.assertEqual(telefone('(11) 3234-5678'), '(11) 3234-5678')

    def test_telefone_fora_do_padrao_volta_como_veio(self):
        self.assertEqual(telefone('+1 555 0100'), '+1 555 0100')
        self.assertEqual(telefone(''), '')


class TelaLoginTests(TestCase):

    def setUp(self):
        from django.contrib.auth.models import User
        self.usuario = User.objects.create_user('atendente.demo', password='Senha#123')

    def entrar(self, usuario, senha, **extra):
        from django.urls import reverse
        return self.client.post(reverse('login'), {'username': usuario, 'password': senha, **extra})

    def test_tela_renderiza_com_favicon_e_campos_acessiveis(self):
        from django.urls import reverse
        resposta = self.client.get(reverse('login'))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'favicon-32.png')
        self.assertContains(resposta, 'autocomplete="current-password"')
        self.assertContains(resposta, 'aria-label="Mostrar senha"')
        self.assertContains(resposta, 'img/aluga-facil-logo.svg')
        self.assertContains(resposta, 'Sistema de Gestão')

    def test_senha_errada_mostra_erro_claro_e_mantem_o_usuario(self):
        resposta = self.entrar('atendente.demo', 'errada')
        self.assertContains(resposta, 'Usuário ou senha incorretos')
        self.assertContains(resposta, 'value="atendente.demo"')
        self.assertContains(resposta, 'aria-invalid="true"')
        self.assertContains(resposta, 'role="alert"')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_conta_desativada_tem_mensagem_propria(self):
        from django.contrib.auth.models import User
        from django.test import override_settings
        self.usuario.is_active = False
        self.usuario.save()
        with override_settings(AUTHENTICATION_BACKENDS=['django.contrib.auth.backends.AllowAllUsersModelBackend']):
            resposta = self.entrar('atendente.demo', 'Senha#123')
        self.assertContains(resposta, 'Este acesso está desativado')

    def test_campos_vazios_sem_javascript_mostram_aviso(self):
        resposta = self.entrar('', '')
        self.assertContains(resposta, 'Preencha o usuário e a senha para entrar.')

    def test_login_correto_vai_para_o_next(self):
        resposta = self.entrar('atendente.demo', 'Senha#123', next='/contratos/')
        self.assertRedirects(resposta, '/contratos/', fetch_redirect_response=False)
        self.assertIn('_auth_user_id', self.client.session)

    def test_next_externo_e_ignorado(self):
        resposta = self.entrar('atendente.demo', 'Senha#123', next='https://site-malicioso.com/')
        self.assertRedirects(resposta, '/', fetch_redirect_response=False)

    def test_usuario_ja_logado_vai_direto_para_o_painel(self):
        from django.urls import reverse
        self.client.force_login(self.usuario)
        resposta = self.client.get(reverse('login'))
        self.assertRedirects(resposta, '/', fetch_redirect_response=False)

    def test_aviso_de_continuar_quando_vem_de_pagina_protegida(self):
        resposta = self.client.get('/login/?next=/financeiro/')
        self.assertContains(resposta, 'Entre para continuar de onde parou.')


class PeriodoInvalidoTests(TestCase):

    URLS = [
        ('financeiro:fluxo', []),
        ('core:relatorio-dre', []),
        ('core:relatorio-contratos', []),
        ('core:relatorio-frota', []),
        ('core:relatorio-clientes', []),
        ('core:relatorio-exportar', ['contratos']),
        ('core:relatorio-exportar', ['frota']),
    ]
    PARAMETROS = [
        {'mes': '13'}, {'mes': '0'}, {'mes': 'abc'}, {'ano': 'x'},
        {'ano': '99999'}, {'ano': '-1'}, {'ano': '2026', 'mes': '-3'},
    ]

    def setUp(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_superuser('gestor_periodo', 'p@teste.com', 'senha123'))

    def test_mes_ou_ano_invalido_volta_para_o_periodo_atual_sem_erro(self):
        from django.urls import reverse
        for nome, args in self.URLS:
            for parametros in self.PARAMETROS:
                with self.subTest(url=nome, args=args, parametros=parametros):
                    self.assertEqual(self.client.get(reverse(nome, args=args), parametros).status_code, 200)

    def test_leitura_do_periodo(self):
        from datetime import date
        from .utils import ler_ano_mes
        hoje = date(2026, 11, 15)
        self.assertEqual(ler_ano_mes({'ano': '2025', 'mes': '3'}, hoje, 11), (2025, 3))
        self.assertEqual(ler_ano_mes({'mes': '13'}, hoje, 11), (2026, 11))
        self.assertEqual(ler_ano_mes({'ano': 'x'}, hoje, 0), (2026, 0))
        self.assertEqual(ler_ano_mes({'ano': '2025', 'mes': ''}, hoje, 11), (2025, 0))
        self.assertEqual(ler_ano_mes({'ano': '1999'}, hoje, 11), (2026, 11))
