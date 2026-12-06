from django.core.management.base import BaseCommand

from apps.core.jobs import backup


class Command(BaseCommand):
    help = "Copia SQLite mediante su API de backup, incluyendo el estado WAL."

    def handle(self, *args, **options):
        self.stdout.write(backup())
