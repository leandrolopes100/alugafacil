from django.core.management.base import BaseCommand

from apps.core.resumo_diario import enviar_resumo_diario


class Command(BaseCommand):
    help = 'Envia o resumo diário da locadora para os e-mails cadastrados em Financeiro > Configurações.'

    def add_arguments(self, parser):
        parser.add_argument('--simular', action='store_true', help='Mostra o resumo no terminal, sem enviar.')

    def handle(self, *args, simular=False, **options):
        from django.template.loader import render_to_string
        from apps.core.emails import contexto_email

        resultado = enviar_resumo_diario(simular=simular)
        if simular:
            self.stdout.write(f'Assunto: {resultado["assunto"]}\n')
            self.stdout.write(render_to_string('emails/resumo_diario.txt', contexto_email(resultado['resumo'])))
            return
        if not resultado['destinatarios']:
            self.stdout.write(self.style.WARNING(
                'Nenhum e-mail em "Quem recebe o resumo diário" (Financeiro > Configurações). Nada foi enviado.'
            ))
            return
        self.stdout.write(self.style.SUCCESS(f'Resumo enviado para {", ".join(resultado["destinatarios"])}.'))
