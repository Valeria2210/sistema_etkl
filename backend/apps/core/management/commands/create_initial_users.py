"""Crea (o actualiza) los usuarios iniciales a partir de las variables del .env."""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Crea los usuarios de demostración por rol definidos en el .env."

    def handle(self, *args, **opts):
        User = get_user_model()
        groups = {name: Group.objects.get_or_create(name=name)[0]
                  for name in ("Admin", "Gerente", "Cajero", "Marketing", "Cliente")}
        users = [
            (os.getenv("DJANGO_SUPERUSER_USERNAME", "admin"), os.getenv("DJANGO_SUPERUSER_EMAIL", "admin@eliteretail.local"),
             os.getenv("DJANGO_SUPERUSER_PASSWORD", "Admin12345!"), "Admin"),
            (os.getenv("GERENTE_USERNAME", "gerente"), os.getenv("GERENTE_EMAIL", "gerente@eliteretail.local"),
             os.getenv("GERENTE_PASSWORD", "Gerente12345!"), "Gerente"),
            (os.getenv("CAJERO_USERNAME", "cajero"), os.getenv("CAJERO_EMAIL", "cajero@eliteretail.local"),
             os.getenv("CAJERO_PASSWORD", "Cajero12345!"), "Cajero"),
            (os.getenv("MARKETING_USERNAME", "marketing"), os.getenv("MARKETING_EMAIL", "marketing@eliteretail.local"),
             os.getenv("MARKETING_PASSWORD", "Marketing12345!"), "Marketing"),
            (os.getenv("CLIENTE_USERNAME", "cliente"), os.getenv("CLIENTE_EMAIL", "cliente@eliteretail.local"),
             os.getenv("CLIENTE_PASSWORD", "Cliente12345!"), "Cliente"),
        ]
        for username, email, password, group in users:
            user, created = User.objects.get_or_create(username=username, defaults={"email": email})
            if created:
                user.set_password(password)
            user.email = email
            user.is_staff = group != "Cliente"
            user.is_superuser = group == "Admin"
            user.save()
            user.groups.add(groups[group])
            self.stdout.write(f"{'Creado' if created else 'Ya existía'}: {username} (rol={group})")
        from apps.core.models import Customer, Wallet
        cliente = User.objects.filter(username=users[4][0]).first()
        wallet = Wallet.objects.filter(customer__source="seed_demo_v1").order_by("pk").first()
        if cliente and wallet and not wallet.user_id:
            wallet.user = cliente
            wallet.save(update_fields=["user"])
            self.stdout.write(f"Cliente '{cliente.username}' vinculado al cliente {wallet.customer.full_name}")
