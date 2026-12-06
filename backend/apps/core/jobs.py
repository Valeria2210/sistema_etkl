import sqlite3
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .intelligence import anomaly_scan, inventory, train
from .models import Campaign, Delivery, Replenishment, Store
from .operations import launch


def backup():
    db = Path(settings.DATABASES["default"]["NAME"])
    folder = db.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"retail-{timezone.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.sqlite3"
    with sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    backups = sorted(folder.glob("retail-*.sqlite3"))
    for old in backups[:-14]:
        old.unlink(missing_ok=True)
    return str(target)


def send_deliveries(campaign_id=None, limit=2000):
    """Envío simulado: email/sms/whatsapp quedan registrados como enviados."""
    qs = Delivery.objects.filter(status="pendiente").select_related("campaign")
    if campaign_id:
        qs = qs.filter(campaign_id=campaign_id)
    qs = qs[:limit]
    now = timezone.now()
    sent = 0
    for d in qs:
        d.status = "enviado"
        d.sent_at = now
        sent += 1
    Delivery.objects.bulk_update(list(qs), ["status", "sent_at"], batch_size=500)
    return sent


def replenishment_scan():
    """Crea pedidos de reposición pendientes para stock bajo el mínimo + pronóstico."""
    created = 0
    for store in Store.objects.all():
        for row in inventory(store):
            if row["order"] > 0:
                _, made = Replenishment.objects.get_or_create(
                    stock_id=row["id"], received=None, defaults={"quantity": row["order"]})
                created += int(made)
    return created


@transaction.atomic
def automate():
    for audience in ("En riesgo", "Cumpleaños", "Cerca de nivel", "Carritos abandonados"):
        name = f"Automática {audience} {timezone.localdate()}"
        if not Campaign.objects.filter(name=name).exists():
            launch(name, audience)


def daily_pipeline():
    from .agent import propose
    from .intelligence import train_fraud
    n1 = train()
    n2 = anomaly_scan()
    n3 = replenishment_scan()
    n4 = train_fraud()
    n5 = propose()
    return {"clasificados": n1, "alertas": n2, "pedidos": n3, "fraude_entrenado": n4, "propuestas": n5}
