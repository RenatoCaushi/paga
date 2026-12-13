import json

from django.core.management.base import BaseCommand

from calculator.emails import send_due_emails


class Command(BaseCommand):
    help = "Dërgon kujtesat e afatit të deklaratës dhe email-et për normat e reja."

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(send_due_emails()))
