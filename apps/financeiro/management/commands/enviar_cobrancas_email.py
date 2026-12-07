from django.core.management.base import BaseCommand

from apps.financeiro.cobranca_email import enviar_cobrancas_email


class Command(BaseCommand):
    help = 'Envia por e-mail a etapa do dia da régua de cobrança de cada parcela em aberto.'

    def add_arguments(self, parser):
        parser.add_argument('--simular', action='store_true', help='Só lista quem receberia, sem enviar.')

    def handle(self, *args, simular=False, **options):
        resultado = enviar_cobrancas_email(simular=simular)
        if not simular and not resultado['ativa']:
            self.stdout.write(self.style.WARNING(
                'Cobrança por e-mail desligada em Financeiro > Configurações. Nada foi enviado.'
            ))
            return

        rotulo = dict(self._rotulos())
        for parcela, etapa, destino in resultado['previstos']:
            self.stdout.write(f'[simulação] {parcela.contrato.numero} {parcela.rotulo} - {rotulo[etapa]} -> {destino}')
        for parcela, etapa, destino in resultado['enviados']:
            self.stdout.write(self.style.SUCCESS(f'Enviado: {parcela.contrato.numero} {parcela.rotulo} - {rotulo[etapa]} -> {destino}'))
        for parcela, etapa in resultado['sem_email']:
            self.stdout.write(self.style.WARNING(
                f'Sem e-mail: {parcela.contrato.cliente.nome_exibicao} ({parcela.contrato.numero} {parcela.rotulo})'
            ))
        for parcela, etapa, motivo in resultado['falhas']:
            self.stdout.write(self.style.ERROR(f'Falhou: {parcela.contrato.numero} {parcela.rotulo} - {motivo}'))

        total = len(resultado['previstos']) if simular else len(resultado['enviados'])
        verbo = 'seriam enviados' if simular else 'enviados'
        self.stdout.write(f'{total} e-mail(s) {verbo}; {len(resultado["sem_email"])} sem e-mail; {len(resultado["falhas"])} falha(s).')

    @staticmethod
    def _rotulos():
        from apps.financeiro.models import NotificacaoCobranca
        return NotificacaoCobranca.ETAPA
