from datetime import timedelta
from decimal import Decimal
from random import Random

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (
    Alert, Campaign, Customer, Delivery, Movement, ParkedCart, Product, ReturnRequest,
    Sale, SaleLine, Segment, Stock, Wallet,
)
from .language import variants


TIERS = [(5000, "Platinum"), (2000, "Gold"), (500, "Silver"), (0, "Bronze")]
CHANNELS = ("email", "sms", "whatsapp")
AUDIENCES = ("En riesgo", "VIP", "Cumpleaños", "Cerca de Silver", "Cerca de nivel", "Carritos abandonados", "Segmento guardado")


def spent(customer, since, until):
    return customer.sales.filter(date__range=(since, until), catalog_priced=False).aggregate(s=Sum("total"))["s"] or 0


def fraud_score(customer, items, redeemed, cashier=None, date=None):
    """Puntúa una compra antes de registrarla. >=0.8 bloquea; >0 abre alerta."""
    date = date or timezone.now()
    product_ids = [i["product"] for i in items]
    prices = dict(Product.objects.filter(id__in=product_ids).values_list("id", "price"))
    gross = sum(prices.get(i["product"], 0) * i["quantity"] for i in items)
    wallet = Wallet.objects.filter(customer=customer).first()
    reasons, score = [], 0.0
    if gross >= 2000:
        score += 0.35
        reasons.append("Importe elevado")
    if redeemed >= 1000 or (wallet and redeemed > wallet.points * 0.8):
        score += 0.4
        reasons.append("Canje elevado")
    if customer.sales.filter(date__gte=date - timedelta(minutes=10)).count() >= 4:
        score += 0.5
        reasons.append("Frecuencia inusual")
    if ReturnRequest.objects.filter(sale__customer=customer, date__gte=date - timedelta(days=90)).count() >= 3:
        score += 0.4
        reasons.append("Devoluciones repetidas")
    if any(i["quantity"] >= 100 for i in items):
        score += 0.2
        reasons.append("Cantidad atípica")
    model_prob = _fraud_model_prob(customer, gross, redeemed, items)
    if model_prob is not None:
        if model_prob >= 0.7 and score < 0.5:
            reasons.append("Patrón similar a fraudes confirmados")
        score = max(score, model_prob)
    return {"score": min(score, 1.0), "reasons": reasons, "block": min(score, 1.0) >= 0.8, "gross": gross}


_FRAUD_MODEL = {"path": None, "model": None}


def _fraud_model_prob(customer, gross, redeemed, items):
    """Aprendizaje continuo: regresión entrenada con alertas revisadas (jobs.train_fraud)."""
    try:
        import pickle
        from pathlib import Path
        from django.conf import settings
        path = Path(settings.DATABASES["default"]["NAME"]).parent / "fraud_model.pkl"
        if _FRAUD_MODEL["path"] != path:
            _FRAUD_MODEL["path"] = path
            _FRAUD_MODEL["model"] = pickle.loads(path.read_bytes()) if path.exists() else None
        model = _FRAUD_MODEL["model"]
        if not model:
            return None
        qty = sum(i["quantity"] for i in items)
        purchases = customer.sales.count()
        return float(model.predict_proba([[float(gross), redeemed, qty, purchases]])[0][1])
    except Exception:
        return None


@transaction.atomic
def checkout(*, customer, store, items, cashier=None, redeemed=0, date=None, channel="tienda", fraud=None):
    date = date or timezone.now()
    wallet, _ = Wallet.objects.select_for_update().get_or_create(customer=customer)
    basket = []
    gross = Decimal("0")
    for item in items:
        stock = Stock.objects.select_for_update().select_related("product").filter(
            store=store, product_id=item["product"], product__active=True
        ).first()
        qty = item["quantity"]
        if not stock or stock.quantity < qty:
            raise ValidationError("Inventario insuficiente para completar la venta.")
        gross += (stock.price_override or stock.product.price) * qty
        basket.append((stock, qty))
    discount = Decimal(redeemed) / 100
    if redeemed > wallet.points or discount > gross:
        raise ValidationError("Canje superior al saldo o al importe de la compra.")
    total = gross - discount
    local = timezone.localtime(date)
    month = local.strftime("%Y-%m")
    bonus = 0
    if wallet.challenge_month != month and total + spent(customer, local.replace(day=1, hour=0, minute=0, second=0, microsecond=0), date) >= 300:
        bonus = 50
        wallet.challenge_month = month
    sale = Sale.objects.create(customer=customer, store=store, cashier=cashier, total=total,
                               earned=int(total) + bonus, redeemed=redeemed, date=date, channel=channel)
    for stock, qty in basket:
        stock.quantity -= qty
        stock.save(update_fields=["quantity"])
        SaleLine.objects.create(sale=sale, product=stock.product, price=stock.price_override or stock.product.price, quantity=qty)
        Movement.objects.create(sale=sale, stock=stock, delta=-qty, actor=cashier, date=date)
    wallet.points += sale.earned - redeemed
    wallet.save(update_fields=["points", "challenge_month"])
    annual = spent(customer, date - timedelta(days=365), date)
    customer.loyalty_tier = next(tier for limit, tier in TIERS if annual >= limit)
    customer.save(update_fields=["loyalty_tier"])
    if fraud and fraud["reasons"]:
        Alert.objects.bulk_create([
            Alert(sale=sale, customer=customer, reason=reason, score=fraud["score"], status="abierta")
            for reason in fraud["reasons"]
        ])
    delivery = Delivery.objects.filter(customer=customer, conversion=None, status="enviado",
                                       campaign__date__range=(date - timedelta(days=7), date)).order_by("-campaign__date", "-pk").first()
    if delivery:
        delivery.conversion = sale
        delivery.save(update_fields=["conversion"])
    ParkedCart.objects.filter(customer=customer, store=store, active=True).update(active=False)
    return sale


def process_return(sale, reason, actor=None):
    if sale.catalog_priced:
        raise ValidationError("La venta histórica no tiene importe ni stock comprobados para una devolución automática.")
    if ReturnRequest.objects.filter(sale=sale).exists():
        raise ValidationError("La venta ya tiene una devolución registrada.")
    with transaction.atomic():
        ReturnRequest.objects.create(sale=sale, reason=reason)
        for line in sale.lines.select_related("product"):
            stock = Stock.objects.select_for_update().filter(store=sale.store, product=line.product).first()
            if stock:
                stock.quantity += line.quantity
                stock.save(update_fields=["quantity"])
                Movement.objects.create(stock=stock, delta=line.quantity, sale=sale, actor=actor)
        wallet = Wallet.objects.filter(customer=sale.customer).first()
        if wallet and wallet.points:
            wallet.points = max(0, wallet.points - sale.earned)
            wallet.save(update_fields=["points"])
    return sale


def save_cart(customer, store, items):
    cart, _ = ParkedCart.objects.update_or_create(customer=customer, store=store,
                                                  defaults={"items": items, "active": True})
    return cart


def clear_cart(customer, store):
    ParkedCart.objects.filter(customer=customer, store=store).update(active=False)


def _annual_spend(qs):
    return qs.annotate(annual=Sum("sales__total", filter=Q(sales__date__gte=timezone.now() - timedelta(days=365))))


def _segment_targets(segment):
    qs = Customer.objects.all()
    f = segment.filters or {}
    if f.get("tier"):
        qs = qs.filter(loyalty_tier=f["tier"])
    if f.get("city"):
        qs = qs.filter(city__icontains=f["city"])
    if f.get("segment"):
        qs = qs.filter(wallet__segment=f["segment"])
    if f.get("risk_min") is not None:
        qs = qs.filter(wallet__risk__gte=float(f["risk_min"]))
    return qs


def _audience_targets(audience, segment=None):
    today = timezone.localdate()
    now = timezone.now()
    if audience == "En riesgo":
        return Customer.objects.filter(wallet__risk__gte=0.65)
    if audience == "VIP":
        return Customer.objects.filter(Q(wallet__segment="VIP") | Q(loyalty_tier__in=["Gold", "Platinum"]))
    if audience == "Cumpleaños":
        return Customer.objects.filter(date_of_birth__month=today.month, date_of_birth__day=today.day)
    if audience == "Cerca de Silver":
        return _annual_spend(Customer.objects.all()).filter(annual__gte=400, annual__lt=500)
    if audience == "Cerca de nivel":
        qs = _annual_spend(Customer.objects.all())
        return qs.filter(Q(annual__gte=400, annual__lt=500) | Q(annual__gte=1900, annual__lt=2000) | Q(annual__gte=4900, annual__lt=5000))
    if audience == "Carritos abandonados":
        return Customer.objects.filter(parkedcart__active=True, parkedcart__updated__lt=now - timedelta(hours=2)).distinct()
    if audience == "Segmento guardado":
        if not segment:
            raise ValidationError("Selecciona un segmento guardado.")
        return _segment_targets(segment)
    raise ValidationError("Segmento desconocido.")


@transaction.atomic
def record_campaign(name, audience, copy, channel="email", unit_cost=Decimal("0.05"), segment=None):
    targets = _audience_targets(audience, segment)
    campaign = Campaign.objects.create(name=name, audience=audience, segment=segment, channel=channel,
                                       unit_cost=unit_cost, copy_a=copy[0], copy_b=copy[1])
    ids = list(targets.values_list("pk", flat=True))
    Random(campaign.pk).shuffle(ids)
    Delivery.objects.bulk_create([Delivery(campaign=campaign, customer_id=pk, variant="AB"[i % 2])
                                 for i, pk in enumerate(ids)], batch_size=500)
    return campaign


def launch(name, audience, channel="email", unit_cost=Decimal("0.05"), segment=None):
    if audience not in AUDIENCES:
        raise ValidationError("Segmento desconocido.")
    if channel not in CHANNELS:
        raise ValidationError("Canal desconocido.")
    campaign = record_campaign(name, audience, variants(name, audience), channel, unit_cost, segment)
    try:
        from django_q.tasks import async_task
        async_task("apps.core.jobs.send_deliveries", campaign.pk)
    except Exception:
        pass
    return campaign
