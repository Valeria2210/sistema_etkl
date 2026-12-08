from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import agent as agent_ops
from .intelligence import (aging, churn_reasons, dashboard, inventory, model_metrics,
                           price_suggestions, recommendations, simulate)
from .language import intent, variants
from .models import (
    AgentAction, Alert, AuditEvent, Campaign, Customer, Interaction, Movement,
    ParkedCart, Product, Replenishment, Sale, SaleLine, Segment, Stock, Store, Wallet,
)
from .operations import (
    AUDIENCES, CHANNELS, TIERS, checkout, clear_cart, fraud_score, launch,
    process_return, save_cart, spent,
)
from .roles import Team, roles


def checked(schema, data):
    form = schema(data=data)
    form.is_valid(raise_exception=True)
    return form.validated_data


class LineInput(serializers.Serializer):
    product = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=10000)


class Basket(serializers.Serializer):
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
    store = serializers.PrimaryKeyRelatedField(queryset=Store.objects.all())
    items = LineInput(many=True, allow_empty=False, max_length=100)
    redeemed = serializers.IntegerField(min_value=0, default=0)

    def validate_items(self, lines):
        if len(set(i["product"] for i in lines)) != len(lines):
            raise ValidationError("Producto repetido en el carrito.")
        return lines


class Restock(serializers.Serializer):
    stock = serializers.PrimaryKeyRelatedField(queryset=Stock.objects.all())
    quantity = serializers.IntegerField(min_value=1, max_value=10000)


class Period(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    store = serializers.PrimaryKeyRelatedField(queryset=Store.objects.all(), required=False)
    question = serializers.CharField(max_length=250, required=False)


class Message(serializers.Serializer):
    message = serializers.CharField(max_length=500)


class Preferences(serializers.Serializer):
    preferences = serializers.CharField(max_length=300, allow_blank=True)


class CampaignInput(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    audience = serializers.ChoiceField(choices=AUDIENCES)
    channel = serializers.ChoiceField(choices=CHANNELS, default="email")
    unit_cost = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0, default="0.05")
    segment = serializers.PrimaryKeyRelatedField(queryset=Segment.objects.all(), required=False, allow_null=True)


class SegmentInput(serializers.Serializer):
    name = serializers.CharField(max_length=40)
    filters = serializers.JSONField(required=False)


class ReturnInput(serializers.Serializer):
    reason = serializers.CharField(max_length=240)


@api_view(["GET"])
@permission_classes([Team])
def stores(request):
    rows = list(Store.objects.order_by("code").values("id", "name", "code", "city", "external_id", "region", "store_type"))
    stock_counts = dict(Stock.objects.values_list("store_id").annotate(n=Count("id")))
    sale_counts = dict(Sale.objects.values("store_id").annotate(n=Count("id")))
    for r in rows:
        r["stock_rows"] = stock_counts.get(r["id"], 0)
        r["sales"] = sale_counts.get(r["id"], 0)
        r["has_inventory"] = r["stock_rows"] > 0
    return Response(rows)


@api_view(["GET"])
@permission_classes([Team])
def store_catalog(request, pk):
    """Catálogo disponible en una tienda: stock activo + histórico vendido ahí si no hay stock."""
    store = get_object_or_404(Store, pk=pk)
    has_stock = Stock.objects.filter(store=store, quantity__gt=0).exists()
    if has_stock:
        return Response({"mode": "stock", "rows": inventory(store)})
    rows = list(SaleLine.objects.filter(sale__store=store, sale__external_id__startswith="oltp:")
                .values("product_id").annotate(units=Sum("quantity"))
                .order_by("-units").values_list("product_id", "units")[:200])
    products = {p.pk: p for p in Product.objects.filter(pk__in=[r[0] for r in rows])}
    return Response({
        "mode": "historical",
        "rows": [{"product": r[0], "name": p.name, "sku": p.sku, "price": p.price,
                  "quantity": 0, "historical_units": r[1]}
                 for r in rows if (p := products.get(r[0])) is not None],
    })


@api_view(["GET"])
@permission_classes([Team])
def stock(request, pk):
    rows = inventory(get_object_or_404(Store, pk=pk))
    pending = set(Replenishment.objects.filter(received=None).values_list("stock_id", flat=True))
    for r in rows:
        r["pending_order"] = r["id"] in pending
    return Response(rows)


@api_view(["POST"])
@permission_classes([roles("Gerente")])
@transaction.atomic
def restock(request):
    data = checked(Restock, request.data)
    s = Stock.objects.select_for_update().get(pk=data["stock"].pk)
    s.quantity += data["quantity"]
    s.save(update_fields=["quantity"])
    Movement.objects.create(stock=s, delta=data["quantity"], actor=request.user)
    order = Replenishment.objects.filter(stock=s, received=None).first()
    if order:
        order.received = timezone.now()
        order.save(update_fields=["received"])
    return Response({"quantity": s.quantity}, status=201)


@api_view(["GET"])
@permission_classes([roles("Gerente")])
def orders(request):
    return Response(Replenishment.objects.filter(received=None).select_related("stock__product", "stock__store")
                    .values("id", "quantity", "ordered", product=F("stock__product__name"),
                            store=F("stock__store__name")))


@api_view(["POST"])
@permission_classes([roles("Cajero", "Gerente")])
def pos(request):
    data = checked(Basket, request.data)
    fraud = fraud_score(data["customer"], data["items"], data["redeemed"], cashier=request.user)
    if fraud["block"]:
        Alert.objects.create(customer=data["customer"], reason="; ".join(fraud["reasons"]),
                             score=fraud["score"], status="bloqueada")
        return Response({"detail": "Venta bloqueada por política antifraude.",
                         "reasons": fraud["reasons"], "score": fraud["score"]}, status=403)
    sale = checkout(**data, cashier=request.user, fraud=fraud)
    return Response({"id": sale.id, "total": sale.total, "earned": sale.earned,
                     "tier": sale.customer.loyalty_tier, "fraud_score": fraud["score"]}, status=201)


@api_view(["POST"])
@permission_classes([roles("Gerente")])
def sale_return(request, pk):
    sale = get_object_or_404(Sale.objects.select_related("customer", "store"), pk=pk)
    process_return(sale, checked(ReturnInput, request.data)["reason"], actor=request.user)
    return Response({"returned": sale.id}, status=201)


@api_view(["GET", "POST", "DELETE"])
@permission_classes([roles("Cajero", "Gerente")])
def parked_cart(request):
    if request.method == "GET":
        customer = get_object_or_404(Customer, pk=request.query_params.get("customer"))
        store = get_object_or_404(Store, pk=request.query_params.get("store"))
        cart = ParkedCart.objects.filter(customer=customer, store=store, active=True).first()
        return Response({"items": cart.items if cart else []})
    if request.method == "POST":
        data = checked(Basket, request.data)
        save_cart(data["customer"], data["store"], data["items"])
        return Response({"parked": True}, status=201)
    customer = get_object_or_404(Customer, pk=request.data.get("customer"))
    store = get_object_or_404(Store, pk=request.data.get("store"))
    clear_cart(customer, store)
    return Response({"parked": False})


def profile(customer):
    now = timezone.now()
    annual = spent(customer, now - timedelta(days=365), now)
    wallet = Wallet.objects.filter(customer=customer).first()
    next_tier = next(((limit, tier) for limit, tier in reversed(TIERS) if limit > annual), None)
    return {"id": customer.pk, "name": customer.full_name, "tier": customer.loyalty_tier,
            "points": wallet.points if wallet else 0, "annual": annual, "next": next_tier,
            "challenge": "Completado" if wallet and wallet.challenge_month == timezone.localdate().strftime("%Y-%m") else "Gasta 300 este mes y gana 50 puntos",
            "sales": list(customer.sales.order_by("-date").values("id", "date", "total", "earned", "redeemed",
                                                                  "store__name", "catalog_priced", "external_id")[:25])}


@api_view(["GET", "POST"])
@permission_classes([Team])
def crm(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    wallet, _ = Wallet.objects.get_or_create(customer=customer)
    if request.method == "POST":
        if "preferences" in request.data:
            wallet.preferences = checked(Preferences, request.data)["preferences"]
            wallet.save(update_fields=["preferences"])
        else:
            Interaction.objects.create(customer=customer, **checked(Message, request.data))
    return Response({**profile(customer), "segment": wallet.segment,
                     "preferences": wallet.preferences,
                     "risk": wallet.risk,
                     "interactions": Interaction.objects.filter(customer=customer).order_by("-pk").values("date", "message", "ticket")[:25],
                     "alerts": list(Alert.objects.filter(customer=customer, closed=False).values_list("reason", flat=True)[:25])})


def own_customer(user):
    return get_object_or_404(Customer, wallet__user=user)


@api_view(["GET"])
def loyalty(request):
    customer = own_customer(request.user)
    store = Store.objects.order_by("pk").first()
    rec = recommendations(customer, store) if store else {"offer": None, "products": []}
    return Response({**profile(customer), "offer": rec["offer"], "products": rec["products"]})


@api_view(["GET"])
@permission_classes([Team])
def recommend(request, pk, store=None):
    store_id = store or request.query_params.get("tienda")
    s = get_object_or_404(Store, pk=store_id) if store_id else Store.objects.order_by("pk").first()
    return Response(recommendations(get_object_or_404(Customer, pk=pk), s))


@api_view(["GET"])
@permission_classes([Team])
def next_offer(request, pk):
    s = Store.objects.filter(pk=request.query_params.get("tienda")).first() or Store.objects.order_by("pk").first()
    return Response({"offer": recommendations(get_object_or_404(Customer, pk=pk), s)["offer"]})


@api_view(["GET"])
@permission_classes([roles("Gerente", "Marketing")])
def churn(request):
    qs = Wallet.objects.filter(risk__isnull=False).select_related("customer").order_by("-risk")[:100]
    return Response([{"id": w.customer_id, "name": w.customer.full_name, "tier": w.customer.loyalty_tier,
                      "risk": round(w.risk, 3), "segment": w.segment,
                      "reasons": churn_reasons(w.customer)} for w in qs])


@api_view(["GET"])
@permission_classes([Team])
def forecast(request):
    store_id = request.query_params.get("tienda")
    if store_id:
        return Response(inventory(get_object_or_404(Store, pk=store_id)))
    return Response({s.code: inventory(s) for s in Store.objects.all()})


@api_view(["GET"])
@permission_classes([roles("Gerente", "Marketing")])
def bi(request):
    inputs = checked(Period, request.query_params)
    today = timezone.localdate()
    start, end = inputs.get("start", today - timedelta(days=29)), inputs.get("end", today)
    if start > end or end.year == 9999:
        raise ValidationError("Intervalo de fechas no válido.")

    def midnight(day):
        return timezone.make_aware(datetime.combine(day, time.min))

    report = dashboard(midnight(start), midnight(end + timedelta(days=1)), inputs.get("store"))
    q = inputs.get("question", "").lower()
    if q:
        metric = intent(q, {"caida": "Tiendas con ventas a la baja", "ranking": "Mejor tienda",
                            "ticket": "Ticket promedio", "retencion": "Retención de clientes",
                            "ventas": "Ingresos por ventas", "otro": "No compatible"})
        if metric is None:
            metric = next((key for key, words in (("caida", ("baja", "caída")), ("ranking", ("tienda", "ranking")),
                          ("ticket", ("ticket",)), ("retencion", ("reten",)), ("ventas", ("venta",)))
                          if any(w in q for w in words)), "otro")
        if metric == "caida":
            names = [r["name"] for r in report["stores"] if r["declining"]]
            answer = "Tiendas a la baja: " + (", ".join(names) or "ninguna")
        elif metric == "ranking":
            top = report["stores"][:1]
            answer = f"Lidera {top[0]['name']} con {top[0]['total']:.2f}." if top and top[0]["total"] else "Sin ventas."
        elif metric == "ticket":
            answer = f"Ticket medio: {report['ticket']:.2f}"
        elif metric == "retencion":
            answer = f"Retención: {report['retention']} %" if report["retention"] is not None else "Sin cohorte previa."
        elif metric == "ventas":
            answer = f"Ventas netas: {report['total']:.2f}"
        else:
            answer = "Pregunta por ventas, ticket, retención, ranking o tiendas a la baja."
        report["answer"] = answer
    return Response(report)


@api_view(["GET", "POST"])
@permission_classes([roles("Gerente", "Marketing")])
def campaigns(request):
    if request.method == "POST":
        data = checked(CampaignInput, request.data)
        launch(name=data["name"], audience=data["audience"], channel=data["channel"],
               unit_cost=data["unit_cost"], segment=data.get("segment"))
    rows = Campaign.objects.annotate(
        sent=Count("deliveries"), delivered=Count("deliveries", filter=Q(deliveries__status="enviado")),
        converted=Count("deliveries__conversion"),
        a=Count("deliveries", filter=Q(deliveries__variant="A")),
        a_converted=Count("deliveries__conversion", filter=Q(deliveries__variant="A")),
        revenue=Sum("deliveries__conversion__total", default=0))
    campaigns_out = []
    for c in rows.order_by("-date")[:50]:
        cost = float(c.unit_cost) * c.delivered
        roi = round((float(c.revenue) - cost) / cost * 100, 1) if cost else None
        campaigns_out.append({"name": c.name, "audience": c.audience, "channel": c.channel,
                              "sent": c.sent, "delivered": c.delivered, "converted": c.converted,
                              "a": c.a, "a_converted": c.a_converted, "copy_a": c.copy_a, "copy_b": c.copy_b,
                              "revenue": c.revenue, "roi": roi})
    return Response({"audiences": AUDIENCES, "channels": CHANNELS, "campaigns": campaigns_out},
                    status=201 if request.method == "POST" else 200)


@api_view(["GET", "POST"])
@permission_classes([roles("Gerente", "Marketing")])
def segments(request):
    if request.method == "POST":
        data = checked(SegmentInput, request.data)
        seg, _ = Segment.objects.update_or_create(name=data["name"], defaults={"filters": data.get("filters") or {}})
        return Response({"id": seg.pk, "name": seg.name, "filters": seg.filters}, status=201)
    return Response(Segment.objects.order_by("name").values("id", "name", "filters"))


@api_view(["POST"])
def assistant(request):
    customer = own_customer(request.user)
    text = checked(Message, request.data)["message"]
    q = text.lower()
    p = profile(customer)
    if not any(w in q for w in ("enoj", "molest", "queja", "persona", "reclam")):
        tool = intent(text, {"consultar_puntos": "Consultar saldo de puntos", "nivel_cliente": "Consultar nivel de fidelidad",
                             "estado_pedido": "Consultar última compra o pedido", "otro": "Derivar a una persona si hay queja o duda"})
        if tool == "consultar_puntos" or (tool is None and "punto" in q):
            return Response({"answer": f"Tienes {p['points']} puntos."})
        if tool == "nivel_cliente" or (tool is None and "nivel" in q):
            return Response({"answer": f"Tu nivel es {p['tier']}."})
        if tool == "estado_pedido" or (tool is None and ("pedido" in q or "compra" in q)):
            sale = next(iter(p["sales"]), None)
            return Response({"answer": f"Compra #{sale['id']} registrada por {sale['total']}." if sale else "Aún no tienes compras."})
    ticket = Interaction.objects.create(customer=customer, message=text, ticket=True)
    return Response({"answer": f"Atención humana solicitada. Ticket CRM #{ticket.pk}."})


@api_view(["GET"])
@permission_classes([roles("Gerente", "Marketing")])
def aging_report(request):
    return Response(aging())


@api_view(["GET", "POST"])
@permission_classes([roles("Gerente")])
def alerts(request):
    if request.method == "POST":
        class Resolve(serializers.Serializer):
            alert = serializers.PrimaryKeyRelatedField(queryset=Alert.objects.all())
            status = serializers.ChoiceField(choices=["descartada", "abierta"], default="descartada")
        data = checked(Resolve, request.data)
        alert = data["alert"]
        alert.status = data["status"]
        alert.closed = data["status"] == "descartada"
        alert.save(update_fields=["status", "closed"])
    return Response(Alert.objects.filter(closed=False).select_related("sale", "customer")
                    .order_by("-pk").values("id", "sale_id", "customer_id", "customer__first_name",
                                           "customer__last_name", "reason", "score", "status", "sale__date")[:100])


@api_view(["GET"])
@permission_classes([roles("Gerente")])
def audit(request):
    return Response(AuditEvent.objects.order_by("-pk").select_related("actor")
                    .values("id", "actor__username", "date", "method", "route", "status")[:200])


@api_view(["GET"])
@permission_classes([Team])
def offer(request, pk):
    """Oferta 1:1 para coaching del cajero: producto, motivo y guion de venta."""
    customer = get_object_or_404(Customer, pk=pk)
    store = Store.objects.filter(pk=request.query_params.get("tienda")).first() or Store.objects.order_by("pk").first()
    rec = recommendations(customer, store)
    wallet = Wallet.objects.filter(customer=customer).first()
    tier_next = profile(customer)["next"]
    script = []
    if rec["offer"]:
        script.append(f"Ofrece {rec['offer']}: {rec['offer_reason'] or 'afinidad con sus compras'}.")
    if tier_next:
        script.append(f"Le faltan {tier_next[0]-float(profile(customer)['annual']):.0f} para {tier_next[1]}; recuérdalo.")
    if wallet and wallet.risk and wallet.risk >= 0.65:
        script.append("Cliente en riesgo de abandono: trato preferente y menciona su beneficio.")
    return Response({"offer": rec["offer"], "why": rec.get("offer_reason"),
                     "products": rec["products"], "script": " ".join(script) or "Trato estándar."})


@api_view(["GET", "POST"])
@permission_classes([roles("Gerente")])
def pricing(request):
    store = get_object_or_404(Store, pk=request.query_params.get("tienda") or request.data.get("store"))
    if request.method == "POST":
        class PriceApply(serializers.Serializer):
            stock = serializers.PrimaryKeyRelatedField(queryset=Stock.objects.all())
            price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
        data = checked(PriceApply, request.data)
        stock = data["stock"]
        stock.price_override = data["price"]
        stock.save(update_fields=["price_override"])
        return Response({"id": stock.pk, "price_override": stock.price_override}, status=201)
    return Response(price_suggestions(store))


@api_view(["POST"])
@permission_classes([roles("Gerente", "Marketing")])
def what_if(request):
    class Sim(serializers.Serializer):
        store = serializers.PrimaryKeyRelatedField(queryset=Store.objects.all())
        price_delta = serializers.FloatField(min_value=-80, max_value=80)
    data = checked(Sim, request.data)
    return Response(simulate(data["store"], data["price_delta"]))


@api_view(["GET"])
@permission_classes([roles("Gerente", "Marketing")])
def metrics(request):
    return Response(model_metrics())


@api_view(["GET"])
@permission_classes([Team])
def notifications(request):
    return Response({
        "alerts": Alert.objects.filter(closed=False).count(),
        "actions": AgentAction.objects.filter(status="pending").count(),
        "orders": Replenishment.objects.filter(received=None).count(),
        "tickets": Interaction.objects.filter(ticket=True, date__gte=timezone.now() - timedelta(days=7)).count(),
    })


@api_view(["GET", "POST"])
@permission_classes([roles("Gerente")])
def agent_actions(request):
    if request.method == "POST":
        class Decide(serializers.Serializer):
            action = serializers.PrimaryKeyRelatedField(queryset=AgentAction.objects.all())
            decision = serializers.ChoiceField(choices=["apply", "reject"])
        data = checked(Decide, request.data)
        action = data["action"]
        if data["decision"] == "apply":
            agent_ops.apply(action)
        else:
            action.status = "rejected"
            action.save(update_fields=["status"])
        return Response({"id": action.pk, "status": action.status})
    agent_ops.propose()
    return Response(AgentAction.objects.order_by("-pk")[:30].values("id", "kind", "title", "detail", "status", "created"))


@api_view(["POST"])
@permission_classes([roles("Gerente", "Marketing")])
def universal_agent(request):
    from .universal import ask
    return Response(ask(checked(Message, request.data)["message"]))
