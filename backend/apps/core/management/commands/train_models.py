from django.core.management.base import BaseCommand

from apps.core.intelligence import train


class Command(BaseCommand):
    help = "Recalcula segmentos RFM y probabilidad de no volver en 60 días."

    def handle(self, *args, **options):
        self.stdout.write(f"Clientes clasificados: {train()}")
