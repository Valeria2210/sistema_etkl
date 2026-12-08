from collections import Counter, defaultdict
from datetime import timedelta
from math import sqrt

from django.db.models import Avg, Count, F, Max, Q, Sum
from django.utils import timezone

from .models import Alert, Product, Review, Sale, SaleLine, Stock, Store, Wallet


def rfm(cutoff):
    rows = Sale.objects.filter(date__lt=cutoff, date__gte=cutoff-timedelta(days=365)).values("customer_id").annotate(
        last=Max("date"), frequency=Count("id"), monetary=Sum("total"))
    return {r["customer_id"]: [(cutoff-r["last"]).days, r["frequency"], float(r["monetary"])] for r in rows}


def train():
    from sklearn.cluster import KMeans
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    now = timezone.now()
    cutoff = now - timedelta(days=60)
    history, current = rfm(cutoff), rfm(now)
    returned = set(Sale.objects.filter(date__gte=cutoff).values_list("customer_id", flat=True))
    labels = [int(pk not in returned) for pk in history]
    clf = None
    if len(set(labels)) == 2:
        clf = make_pipeline(StandardScaler(), LogisticRegression(random_state=42)).fit(list(history.values()), labels)
    features = list(current.values())
    if not features:
        return 0
    count = min(3, len(set(map(tuple, features))))
    scaled = StandardScaler().fit_transform(features)
    clusters = KMeans(n_clusters=count, random_state=42, n_init=10).fit_predict(scaled)
    ordered = sorted(set(clusters), key=lambda c: sum(row[2] for row, k in zip(features, clusters) if k == c) / sum(clusters == c))
    segments = {k: (["Regular"] if count == 1 else ["Ocasional", "VIP"] if count == 2 else ["Ocasional", "Regular", "VIP"])[i]
                for i, k in enumerate(ordered)}
    risks = clf.predict_proba(features)[:, 1] if clf else [min(1, r[0]/90) for r in features]
    Wallet.objects.bulk_create([Wallet(customer_id=pk, risk=float(risk), segment=segments[k])
                                for pk, risk, k in zip(current, risks, clusters)], update_conflicts=True,
                               unique_fields=["customer"], update_fields=["risk", "segment"], batch_size=500)
    return len(current)


def recommendations(customer, store):
    stocks = list(Stock.objects.filter(store=store, quantity__gt=0, product__active=True).select_related("product"))
    if not stocks:
        return {"products": [], "offer": None, "offer_reason": None}
    owned = list(SaleLine.objects.filter(sale__customer=customer).values_list("product_id", flat=True).distinct())
    relevant = {s.product_id for s in stocks} | set(owned)
    buyers = defaultdict(set)
    for product, buyer in SaleLine.objects.filter(product_id__in=relevant).values_list(
            "product_id", "sale__customer_id").distinct().iterator(chunk_size=2000):
        buyers[product].add(buyer)
    ranked = []
    for stock in stocks:
        p = stock.product
        if p.pk in owned:
            continue
        ids = buyers[p.pk]
        score = max((len(ids & buyers[o]) / sqrt(len(ids) * len(buyers[o]))
                     for o in owned if ids and buyers[o]), default=0)
        ranked.append((score, len(ids), p.price-p.cost, p))
    ranked.sort(key=lambda r: (-r[0], -r[1], r[3].pk))
    offer = max(ranked, key=lambda r: (0.01+r[0])*float(r[2]), default=None)
    names = dict(Product.objects.filter(pk__in=owned[:3]).values_list("pk", "name"))
    return {"products": [{"id": p.id, "name": p.name, "price": p.price,
                          "why": f"Quienes compraron {names.get(o, 'lo mismo que tú')} también lo eligen" if score else "Popular en esta tienda"}
                         for score, _, _, p in ranked[:5] for o in [owned[0] if owned else 0]],
            "offer": offer[3].name if offer else None,
            "offer_reason": "Margen alto y afinidad con tus compras" if offer else None}


def anomaly_scan():
    from sklearn.ensemble import IsolationForest

    window = Sale.objects.filter(date__gte=timezone.now()-timedelta(days=90))
    rows = list(window.annotate(units=Sum("lines__quantity", default=0)).order_by("-date").values_list(
        "id", "total", "redeemed", "units")[:5000])
    if len(rows) < 50:
        return 0
    flags = IsolationForest(contamination=0.01, random_state=42).fit_predict([r[1:] for r in rows])
    n = 0
    for row, flag in zip(rows, flags):
        if flag == -1:
            sale = Sale.objects.filter(pk=row[0]).values("customer_id").first()
            _, created = Alert.objects.get_or_create(
                sale_id=row[0], customer_id=sale["customer_id"] if sale else None,
                reason="Patrón atípico (IsolationForest)")
            n += int(created)
    return n


def inventory(store):
    demand = dict(SaleLine.objects.filter(sale__store=store, sale__date__gte=timezone.now()-timedelta(days=28))
                  .values_list("product_id").annotate(units=Sum("quantity")))
    rows = []
    for s in Stock.objects.filter(store=store, product__active=True).select_related("product").order_by("product__name"):
        weekly = (demand.get(s.product_id, 0)+3)//4
        rows.append({"id": s.pk, "product": s.product_id, "name": s.product.name, "sku": s.product.sku,
                     "price": s.product.price, "quantity": s.quantity, "minimum": s.minimum,
                     "forecast": weekly, "order": max(0, weekly+s.minimum-s.quantity)})
    return rows


def dashboard(start, end, store=None):
    scope = Sale.objects.filter(store=store) if store else Sale.objects.all()
    sales = scope.filter(date__gte=start, date__lt=end)
    prior = scope.filter(date__gte=start-(end-start), date__lt=start)
    customers = prior.order_by().values("customer_id").distinct()
    repeat = sales.filter(customer_id__in=customers).values("customer_id").distinct().count()
    previous = dict(prior.values_list("store_id").annotate(revenue=Sum("total")))
    current = dict(sales.values_list("store_id").annotate(revenue=Sum("total")))
    stores = Store.objects.filter(pk=store.pk) if store else Store.objects.all()
    ranking = sorted([{"name": s.name, "total": current.get(s.pk, 0), "previous": previous.get(s.pk, 0),
                       "declining": current.get(s.pk, 0) < previous.get(s.pk, 0)} for s in stores],
                     key=lambda r: -r["total"])
    lines = SaleLine.objects.filter(sale__in=sales)
    categories = list(lines.values("product__category").annotate(total=Sum(F("quantity")*F("price"))).order_by("-total"))
    agg = sales.aggregate(revenue=Sum("total", default=0), ticket=Avg("total", default=0), sales=Count("id"),
                          estimated_sales=Count("id", filter=Q(catalog_priced=True)),
                          estimated_total=Sum("total", filter=Q(catalog_priced=True), default=0))
    note = ("Incluye importes estimados con precios de catálogo: el CSV histórico no contiene precios cobrados."
            if agg["estimated_sales"] or prior.filter(catalog_priced=True).exists() else "")
    summary = {"total": agg["revenue"], "ticket": agg["ticket"], "sales": agg["sales"],
               "estimated_sales": agg["estimated_sales"], "estimated_total": agg["estimated_total"], "amount_note": note}
    return {**summary, "retention": round(100*repeat/customers.count(), 1) if customers.exists() else None,
            "stores": ranking, "categories": categories}


def aging():
    now = timezone.now()
    recent = now-timedelta(days=30)
    products = Product.objects.filter(active=True).annotate(
        units=Sum("saleline__quantity", filter=Q(saleline__sale__date__gte=recent), default=0),
        prior=Sum("saleline__quantity", filter=Q(saleline__sale__date__gte=recent-timedelta(days=30),
                                                 saleline__sale__date__lt=recent), default=0))
    sentiment = Counter()
    for cat, text in Review.objects.filter(date__gte=recent).values_list("product__category", "message"):
        words = text.lower().split()
        sentiment[cat] += sum(w in ("bueno", "excelente", "recomiendo") for w in words)
        sentiment[cat] -= sum(w in ("malo", "roto", "defectuoso") for w in words)
    return [{"name": p.name, "category": p.category, "recent": p.units, "previous": p.prior,
             "sentiment": sentiment[p.category], "action": "Revisar retiro" if sentiment[p.category]<0 else "Revisar demanda"}
            for p in products if p.units < p.prior]


def churn_reasons(customer, cutoff=None):
    """Explicabilidad: por qué el cliente tiene riesgo."""
    cutoff = cutoff or timezone.now()
    last = customer.sales.aggregate(last=Max("date"))["last"]
    reasons = []
    if last:
        days = (cutoff - last).days
        if days > 60:
            reasons.append(f"{days} días sin comprar")
    freq = customer.sales.filter(date__gte=cutoff - timedelta(days=90)).count()
    if freq == 0:
        reasons.append("Sin actividad en 90 días")
    elif freq < 2:
        reasons.append("Frecuencia de compra baja")
    if not reasons:
        reasons.append("Patrón similar a clientes que abandonaron")
    return reasons


def train_fraud():
    """Aprendizaje continuo: aprende de las alertas revisadas por el gerente."""
    import pickle
    from pathlib import Path
    from django.conf import settings
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    reviewed = Alert.objects.filter(status__in=["bloqueada", "descartada"], sale__isnull=False).select_related("sale")
    rows, labels = [], []
    for a in reviewed:
        qty = a.sale.lines.aggregate(u=Sum("quantity"))["u"] or 0
        rows.append([float(a.sale.total), a.sale.redeemed, qty, a.sale.customer.sales.count()])
        labels.append(1 if a.status == "bloqueada" else 0)
    if len(set(labels)) < 2 or len(rows) < 10:
        return 0
    model = make_pipeline(StandardScaler(), LogisticRegression(random_state=42)).fit(rows, labels)
    Path(settings.DATABASES["default"]["NAME"]).parent.joinpath("fraud_model.pkl").write_bytes(pickle.dumps(model))
    return len(rows)


def price_suggestions(store):
    """Precios dinámicos por tienda: markdown en exceso/envejecidos, recargo en escasez."""
    rows = inventory(store)
    out = []
    for r in rows:
        forecast = max(r["forecast"], 1)
        coverage = r["quantity"] / forecast
        factor, why = 1.0, None
        if r["forecast"] == 0 and r["quantity"] > 0:
            factor, why = 0.8, "Sin demanda reciente: liquidar"
        elif coverage > 8:
            factor, why = 0.9, "Sobrestock: más de 8 semanas de cobertura"
        elif coverage < 1:
            factor, why = 1.1, "Escasez frente a la demanda prevista"
        if why:
            out.append({**r, "current": r["price"], "suggested": round(float(r["price"]) * factor, 2), "why": why})
    return out


def simulate(store, price_delta):
    """Gemelo digital: qué pasa si el precio cambia price_delta % (elasticidad -1.2)."""
    elasticity = -1.2
    rows = inventory(store)
    base_rev = new_rev = 0.0
    details = []
    for r in rows:
        qty = r["forecast"]
        base_rev += qty * float(r["price"])
        new_price = float(r["price"]) * (1 + price_delta / 100)
        new_qty = qty * (1 + elasticity * price_delta / 100)
        new_rev += max(0, new_qty) * new_price
        if qty:
            details.append({"name": r["name"], "demand_now": round(qty, 1), "demand_new": round(new_qty, 1)})
    return {"revenue_now": round(base_rev, 2), "revenue_new": round(new_rev, 2),
            "delta": round(new_rev - base_rev, 2), "elasticity": elasticity,
            "top": sorted(details, key=lambda d: -d["demand_now"])[:8]}


def model_metrics():
    """Calidad del modelo: precisión de churn sobre holdout y error de forecast (MAPE semanal)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.model_selection import train_test_split

    now = timezone.now()
    cutoff = now - timedelta(days=60)
    history = rfm(cutoff)
    returned = set(Sale.objects.filter(date__gte=cutoff).values_list("customer_id", flat=True))
    X, y = list(history.values()), [int(pk not in returned) for pk in history]
    churn_acc = None
    if len(set(y)) == 2 and min(Counter(y).values()) >= 2 and len(X) >= 50:
        train_x, test_x, train_y, test_y = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
        clf = make_pipeline(StandardScaler(), LogisticRegression(random_state=42)).fit(train_x, train_y)
        churn_acc = round(clf.score(test_x, test_y) * 100, 1)
    # Error de forecast: compara el pronóstico (media de 4 semanas) con la semana real más reciente por tienda.
    errors = []
    for store in Store.objects.all():
        weekly = [SaleLine.objects.filter(sale__store=store, sale__date__gte=now - timedelta(days=7 * w),
                                          sale__date__lt=now - timedelta(days=7 * (w - 1)))
                  .aggregate(u=Sum("quantity"))["u"] or 0 for w in (4, 3, 2)]
        actual = SaleLine.objects.filter(sale__store=store, sale__date__gte=now - timedelta(days=7)).aggregate(u=Sum("quantity"))["u"] or 0
        forecast = sum(weekly) / 3 if weekly else 0
        if actual:
            errors.append(abs(actual - forecast) / actual)
    mape = round(sum(errors) / len(errors) * 100, 1) if errors else None
    alerts = Alert.objects.filter(status__in=["bloqueada", "descartada"])
    return {"churn_accuracy": churn_acc, "forecast_mape": mape,
            "alerts_reviewed": alerts.count(), "alerts_confirmed": alerts.filter(status="bloqueada").count()}
