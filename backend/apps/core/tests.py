from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (Alert, Campaign, Customer, Delivery, ParkedCart, Product, Stock, Store, Wallet)
from .operations import checkout, fraud_score, launch, process_return, save_cart


@pytest.fixture
def tienda(db):
    store = Store.objects.create(code="t1", name="Tienda Test")
    producto = Product.objects.create(sku="T-1", name="Artículo", price=50, cost=20)
    Stock.objects.create(store=store, product=producto, quantity=100, minimum=10)
    return store, producto


@pytest.fixture
def cliente(db):
    return Customer.objects.create(customer_id=1, first_name="Ana", last_name="Prueba",
                                   email="ana@test.local", source="test")


def user_con_rol(rol):
    u = get_user_model().objects.create_user(username=rol.lower(), password="x")
    u.groups.add(Group.objects.get_or_create(name=rol)[0])
    return u


@pytest.mark.django_db
def test_health_endpoint():
    response = APIClient().get("/api/health/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"]["ok"] is True


@pytest.mark.django_db
def test_checkout_descuenta_stock_y_suma_puntos(tienda, cliente):
    store, producto = tienda
    sale = checkout(customer=cliente, store=store, items=[{"product": producto.pk, "quantity": 3}])
    assert sale.total == 150
    assert Stock.objects.get(product=producto).quantity == 97
    assert Wallet.objects.get(customer=cliente).points == 150


@pytest.mark.django_db
def test_checkout_falla_sin_stock(tienda, cliente):
    store, producto = tienda
    with pytest.raises(Exception):
        checkout(customer=cliente, store=store, items=[{"product": producto.pk, "quantity": 999}])


@pytest.mark.django_db
def test_fraude_bloquea_venta_atipica(tienda, cliente):
    store, producto = tienda
    fraud = fraud_score(cliente, [{"product": producto.pk, "quantity": 120}], redeemed=2000)
    assert fraud["block"] is True
    assert fraud["score"] >= 0.8


@pytest.mark.django_db
def test_pos_permiso_y_bloqueo(tienda, cliente):
    store, producto = tienda
    cajero = user_con_rol("Cajero")
    api = APIClient()
    api.force_authenticate(cajero)
    ok = api.post("/api/sales/", {"customer": cliente.pk, "store": store.pk,
                                  "items": [{"product": producto.pk, "quantity": 1}], "redeemed": 0}, format="json")
    assert ok.status_code == 201
    bloqueada = api.post("/api/sales/", {"customer": cliente.pk, "store": store.pk,
                                       "items": [{"product": producto.pk, "quantity": 200}], "redeemed": 5000}, format="json")
    assert bloqueada.status_code == 403
    assert Alert.objects.filter(customer=cliente, status="bloqueada").exists()


@pytest.mark.django_db
def test_carrito_aparcado_y_disparador(tienda, cliente):
    store, producto = tienda
    cart = save_cart(cliente, store, [{"product": producto.pk, "quantity": 2}])
    ParkedCart.objects.filter(pk=cart.pk).update(updated=timezone.now() - timedelta(hours=3))
    campaign = launch("Recuperar carritos", "Carritos abandonados", channel="sms")
    assert Delivery.objects.filter(campaign=campaign, customer=cliente).exists()
    checkout(customer=cliente, store=store, items=[{"product": producto.pk, "quantity": 1}])
    assert not ParkedCart.objects.filter(customer=cliente, active=True).exists()


@pytest.mark.django_db
def test_devolucion_repone_stock(tienda, cliente):
    store, producto = tienda
    sale = checkout(customer=cliente, store=store, items=[{"product": producto.pk, "quantity": 2}])
    process_return(sale, "Defectuoso")
    assert Stock.objects.get(product=producto).quantity == 100
    assert Wallet.objects.get(customer=cliente).points == 0


@pytest.fixture
def retail_csv(tmp_path):
    import csv
    from .management.commands.import_retail import FILES
    rows = {
        "customers_master": [50001, "Ana", "Prueba", "ana@example.invalid", "123456789", "1990-01-01",
                             "Female", "Calle 1", "Ciudad", "12345", "País", "Bronze", "2024-01-01"],
        "store_locations": [1, "Tienda CSV", "Supermarket", "West", 101, 2020, 1000],
        "staff_records": [201, "Empleado Prueba", "Cashier", 1, "2020-01-01", "True"],
        "supplier_directory": [1, "Proveedor", "Contacto", "proveedor@example.invalid", "123", "Calle 2",
                               "Ciudad", "País", "5000", "Net 30"],
        "product_categories": [1, "Categoría CSV", "General", "Responsable"],
        "products_catalog": [1001, "Producto CSV", "CSV-1001", 1, 1, "10.00", "25.00", "1.2",
                             1, 5, "Marca", "Rojo", "Metal"],
        "sales_raw_oltp": [10000001, 50001, 1001, 1, 201, 2, "Points", "2025-01-10 10:30:00"],
    }
    for name, row in rows.items():
        with (tmp_path / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(FILES[name].split(","))
            writer.writerow(row)
    return tmp_path


@pytest.mark.django_db
def test_retail_import_idempotent_preserves_ledgers(retail_csv, tienda, cliente):
    from django.core.management import call_command
    from .models import Category, Sale, SaleLine, Staff, Supplier
    from .operations import spent
    from .intelligence import dashboard
    store, product = tienda
    Wallet.objects.create(customer=cliente, points=123)
    call_command("import_retail", str(retail_csv), dry_run=True)
    assert not Sale.objects.exists()
    assert not Supplier.objects.exists()
    call_command("import_retail", str(retail_csv))
    call_command("import_retail", str(retail_csv))
    assert Customer.objects.count() == 2
    assert Sale.objects.count() == SaleLine.objects.count() == Staff.objects.count() == Supplier.objects.count() == 1
    sale = Sale.objects.get()
    assert sale.customer.customer_id == 50001
    assert sale.staff.external_id == 201
    assert sale.total == Decimal("50") and sale.catalog_priced
    assert sale.payment_method == "Points" and sale.earned == sale.redeemed == 0
    assert not Wallet.objects.filter(customer=sale.customer).exists()
    assert Wallet.objects.get(customer=cliente).points == 123
    assert Stock.objects.count() == 1 and Stock.objects.get(store=store, product=product).quantity == 100
    assert Category.objects.get().external_id == 1
    start, end = sale.date - timedelta(days=1), sale.date + timedelta(days=1)
    assert spent(sale.customer, start, end) == 0
    report = dashboard(start, end)
    assert report["estimated_sales"] == 1 and report["estimated_total"] == 50 and report["amount_note"]
    with pytest.raises(Exception, match="histórica"):
        process_return(sale, "No debe devolver stock")


@pytest.mark.django_db
def test_retail_import_rejects_missing_reference_before_writing(retail_csv):
    from django.core.management import call_command, CommandError
    from .models import Sale, Supplier
    path = retail_csv / "sales_raw_oltp.csv"
    path.write_text(path.read_text().replace(",1001,", ",9999,"))
    with pytest.raises(CommandError, match="referencia ausente"):
        call_command("import_retail", str(retail_csv))
    assert not Customer.objects.exists() and not Supplier.objects.exists() and not Sale.objects.exists()


@pytest.mark.django_db
def test_retail_import_rejects_changed_transaction(retail_csv):
    from django.core.management import call_command, CommandError
    from .models import Sale
    call_command("import_retail", str(retail_csv))
    path = retail_csv / "sales_raw_oltp.csv"
    path.write_text(path.read_text().replace(",2,Points,", ",3,Points,"))
    with pytest.raises(CommandError, match="contenido distinto"):
        call_command("import_retail", str(retail_csv))
    assert Sale.objects.count() == 1 and Sale.objects.get().total == 50


@pytest.mark.django_db
def test_metrics_handles_classes_ordered_by_import(monkeypatch):
    from . import intelligence
    # Los IDs históricos preceden a la demo: una división por posición dejaba una sola clase.
    history = {i: [i % 60 + 1, i % 10 + 1, i + 100] for i in range(100)}
    monkeypatch.setattr(intelligence, "rfm", lambda cutoff: history)
    original = intelligence.Sale.objects.filter
    class Returned:
        def values_list(self, *args, **kwargs):
            return list(range(90, 100))
    monkeypatch.setattr(intelligence.Sale.objects, "filter", lambda **kwargs: Returned()
                        if set(kwargs) == {"date__gte"} else original(**kwargs))
    assert intelligence.model_metrics()["churn_accuracy"] is not None


@pytest.mark.django_db
def test_recommendations_keep_affinity_when_scoped_to_catalog(tienda, cliente):
    from .intelligence import recommendations
    store, product = tienda
    second = Product.objects.create(sku="T-2", name="Complemento", price=20, cost=10)
    Stock.objects.create(store=store, product=second, quantity=10)
    other = Customer.objects.create(customer_id=2, first_name="Otro", last_name="Cliente",
                                    email="otro@example.invalid")
    checkout(customer=cliente, store=store, items=[{"product": product.pk, "quantity": 1}])
    checkout(customer=other, store=store, items=[{"product": product.pk, "quantity": 1},
                                               {"product": second.pk, "quantity": 1}])
    result = recommendations(cliente, store)
    assert result["products"][0]["id"] == second.pk
    assert "también" in result["products"][0]["why"]
