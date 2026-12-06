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
