from django.core.management.base import BaseCommand
from django_q.models import Schedule


class Command(BaseCommand):
    help = "Activa tareas diarias en el worker django-q2."

    def handle(self, *args, **options):
        for func in ("apps.core.intelligence.train", "apps.core.intelligence.anomaly_scan",
                     "apps.core.intelligence.train_fraud", "apps.core.jobs.replenishment_scan",
                     "apps.core.agent.propose", "apps.core.jobs.automate", "apps.core.jobs.backup"):
            Schedule.objects.get_or_create(name=func, defaults={"func": func, "schedule_type": Schedule.DAILY})
        self.stdout.write("Tareas diarias configuradas.")
