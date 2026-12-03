from django.test import TestCase

from .forms import ClienteForm
from .models import Cliente


class DocumentoUnicoComOuSemPontuacaoTests(TestCase):

    def form(self, **dados):
        base = {'tipo': 'pf', 'nome': 'Novo Cliente', 'situacao': 'ativo'}
        base.update(dados)
        return ClienteForm(data=base)

    def test_cpf_sem_pontuacao_ja_cadastrado_com_pontuacao_e_recusado(self):
        Cliente.objects.create(nome='Existente', cpf='529.982.247-25')

        form = self.form(cpf='52998224725')
        form.is_valid()

        self.assertIn('Já existe um cliente cadastrado com este CPF.', form.errors.get('cpf', []))

    def test_cpf_com_pontuacao_ja_cadastrado_sem_pontuacao_e_recusado(self):
        Cliente.objects.create(nome='Existente', cpf='52998224725')

        form = self.form(cpf='529.982.247-25')
        form.is_valid()

        self.assertIn('Já existe um cliente cadastrado com este CPF.', form.errors.get('cpf', []))

    def test_cpf_digitado_sem_pontuacao_e_gravado_formatado(self):
        form = self.form(cpf='52998224725')
        form.is_valid()

        self.assertNotIn('cpf', form.errors)
        self.assertEqual(form.cleaned_data['cpf'], '529.982.247-25')

    def test_cnpj_sem_pontuacao_ja_cadastrado_e_recusado(self):
        Cliente.objects.create(nome='Empresa', tipo='pj', cnpj='11.222.333/0001-81')

        form = self.form(tipo='pj', cnpj='11222333000181')
        form.is_valid()

        self.assertIn('Já existe um cliente cadastrado com este CNPJ.', form.errors.get('cnpj', []))
