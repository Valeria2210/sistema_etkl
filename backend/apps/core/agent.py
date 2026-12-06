"""Agente autónomo de operaciones: propone acciones y espera aprobación humana."""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .intelligence import aging, price_suggestions
from .jobs import replenishment_scan
from .models import AgentAction, Replenishment, Store, Wallet
from .operations import launch


def propose():
    """Genera propuestas pendientes según el estado del negocio. Idempotente por día+título."""
    today = timezone.localdate()
    made = 0

    risk = Wallet.objects.filter(risk__gte=0.65).count()
    title = f"Campaña anti-abandono ({risk} clientes en riesgo)"
    if risk >= 5 and not AgentAction.objects.filter(title=title, created__date=today).exists():
        AgentAction.objects.create(kind="campaign", title=title, detail={"audience": "En riesgo", "channel": "email"})
        made += 1

    pending = Replenishment.objects.filter(received=None).count()
    title = f"Recibir {pending} pedidos de reposición"
    if pending and not AgentAction.objects.filter(title=title, created__date=today).exists():
        AgentAction.objects.create(kind="replenishment", title=title, detail={"orders": pending})
        made += 1

    for s in Store.objects.all():
        marks = price_suggestions(s)
        liquid = [m for m in marks if m["suggested"] < m["current"]]
        if len(liquid) >= 3:
            title = f"Liquidación dinámica en {s.name} ({len(liquid)} productos)"
            if not AgentAction.objects.filter(title=title, created__date=today).exists():
                AgentAction.objects.create(kind="markdown", title=title,
                                           detail={"store": s.pk, "count": len(liquid)})
                made += 1
        break  # una propuesta por día basta para la demo

    return made


@transaction.atomic
def apply(action):
    if action.status != "pending":
        return action
    if action.kind == "campaign":
        launch(action.title, action.detail["audience"], channel=action.detail.get("channel", "email"))
    elif action.kind == "replenishment":
        replenishment_scan()
    elif action.kind == "markdown":
        from .models import Stock
        store = Store.objects.get(pk=action.detail["store"])
        for m in price_suggestions(store):
            if m["suggested"] < m["current"]:
                Stock.objects.filter(pk=m["id"]).update(price_override=m["suggested"])
    action.status = "applied"
    action.applied_at = timezone.now()
    action.save(update_fields=["status", "applied_at"])
    return action
