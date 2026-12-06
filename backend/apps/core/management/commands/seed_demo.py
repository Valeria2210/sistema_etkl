from datetime import timedelta
from random import Random

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.models import Customer, Product, Review, Stock, Store
from apps.core.operations import checkout


class Command(BaseCommand):
    help = "Crea un catálogo y ventas sintéticas sin reutilizar fichas importadas."

    @transaction.atomic
    def handle(self, *args, **options):
        if Customer.objects.filter(source="seed_demo_v1").exists():
            self.stdout.write("Demo ya cargada; sin cambios.")
            return
        if Store.objects.filter(code__startswith="demo-").exists() or Product.objects.filter(sku__startswith="DEMO-").exists():
            raise CommandError("El prefijo demo ya está ocupado. No se modificó el catálogo.")
        rng, now = Random(42), timezone.now()
        start = Customer.objects.aggregate(last=Max("customer_id"))["last"] or 0
        people = Customer.objects.bulk_create([
            Customer(customer_id=start+i+1, first_name=f"Demo {i+1:03}", last_name="Retail",
                     email=f"demo-{i+1}@example.invalid", source="seed_demo_v1",
                     registration_date=(now-timedelta(days=365)).date()) for i in range(500)])
        stores = Store.objects.bulk_create([Store(code=f"demo-{i}", name=f"Demo · {name}")
                                           for i, name in enumerate(("Centro", "Norte", "Sur", "Oeste", "Online"))])
        categories = ["Hogar", "Tecnología", "Moda", "Deporte"]
        names = ["Lámpara", "Auriculares", "Chaqueta", "Mochila"]
        products = Product.objects.bulk_create([
            Product(sku=f"DEMO-{i+1:03}", name=f"{names[i%4]} {i//4+1:02}", category=categories[i%4],
                    price=20+(i%19)*5, cost=12+(i%19)*3) for i in range(200)])
        Stock.objects.bulk_create([Stock(store=s, product=p, quantity=1000) for s in stores for p in products])
        for i in range(1500):
            days = 364-i*364//1499
            # Una cohorte deja de comprar; Centro y el primer SKU pierden demanda.
            customer = people[i%500] if days>60 else people[250+i%250]
            store = stores[i%5] if days>30 else stores[1+i%4]
            product = products[0] if 30<days<=60 and i%3 == 0 else rng.choice(products[1:])
            checkout(customer=customer, store=store, items=[{"product": product.pk, "quantity": rng.randint(1, 5)}],
                     date=now-timedelta(days=days), channel="online" if store == stores[-1] else "tienda")
        # Fixture de inventario bajo y opinión para la demostración.
        Stock.objects.filter(store=stores[0], product=products[0]).update(minimum=1000)
        Review.objects.create(product=products[0], message="Artículo defectuoso")
        from django.contrib.auth import get_user_model
        from apps.core.models import Wallet
        cliente = get_user_model().objects.filter(username="cliente").first()
        wallet = Wallet.objects.filter(customer=people[0]).first()
        if cliente and wallet and not wallet.user_id:
            wallet.user = cliente
            wallet.save(update_fields=["user"])
        self.stdout.write("500 clientes demo, 5 tiendas, 200 productos y 1500 ventas creadas.")
