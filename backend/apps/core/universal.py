"""Agente universal de gerencia: LLM elige herramienta -> se ejecuta -> LLM/plantilla responde."""
import json
from datetime import datetime, time, timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from .intelligence import aging, churn_reasons, dashboard, inventory
from .language import safe_generate
from .models import AgentAction, Alert, Campaign, Customer, Replenishment, Stock, Store, Wallet


TOOLS = {
    "resumen_ventas": "Ventas, ingresos, tickets y retención en un período",
    "ranking_tiendas": "Qué tienda vende más o lidera el ranking",
    "tiendas_baja": "Tiendas con ventas a la baja frente al período anterior",
    "clientes_riesgo": "Clientes en riesgo de abandono o churn",
    "inventario": "Stock bajo, pedidos de reposición o faltantes de una tienda",
    "productos": "Productos top, sin rotación o que envejecen",
    "forecast": "Pronóstico de demanda de una tienda o producto",
    "campanas": "Campañas de marketing, conversiones e ingresos atribuidos",
    "alertas": "Alertas de fraude u operaciones bloqueadas",
    "clientes": "Cuántos clientes hay, por nivel de fidelidad o ciudad",
    "mercado": "Cómo está el mercado: tendencias, demanda y comportamiento de compra",
    "propuestas": "Acciones pendientes del agente autónomo",
    "otro": "Saludo, ayuda o pregunta fuera de alcance",
}


def _period(params):
    days = int(params.get("days") or 30)
    days = min(max(days, 1), 365)
    end = timezone.localdate()
    start = end - timedelta(days=days - 1)
    store = None
    if params.get("store"):
        s = params["store"]
        store = Store.objects.filter(name__icontains=s).first() or Store.objects.filter(pk=s if str(s).isdigit() else -1).first()
    return start, end, store


def run_tool(name, params):
    start, end, store = _period(params)
    midnight = lambda d: timezone.make_aware(datetime.combine(d, time.min))
    report = dashboard(midnight(start), midnight(end + timedelta(days=1)), store) if name in (
        "resumen_ventas", "ranking_tiendas", "tiendas_baja", "mercado") else None

    if name == "resumen_ventas":
        return {"dias": (end - start).days + 1, "tienda": store.name if store else "todas",
                "ventas_netas": report["total"], "tickets": report["sales"],
                "ticket_medio": round(report["ticket"], 2), "retencion": report["retention"],
                "amount_note": report["amount_note"]}
    if name == "ranking_tiendas":
        return [{"tienda": s["name"], "ventas": s["total"], "periodo_anterior": s["previous"],
                 "amount_note": report["amount_note"]} for s in report["stores"]]
    if name == "tiendas_baja":
        low = [s for s in report["stores"] if s["declining"]]
        return {"a_la_baja": [{"tienda": s["name"], "actual": s["total"], "anterior": s["previous"]} for s in low],
                "amount_note": report["amount_note"]}
    if name == "clientes_riesgo":
        qs = Wallet.objects.filter(risk__isnull=False).select_related("customer").order_by("-risk")[:10]
        return {"total_en_riesgo": Wallet.objects.filter(risk__gte=0.65).count(),
                "top": [{"cliente": w.customer.full_name, "riesgo": round(w.risk, 2),
                         "motivos": churn_reasons(w.customer)} for w in qs]}
    if name == "inventario":
        s = store or Store.objects.order_by("pk").first()
        rows = [r for r in inventory(s) if r["order"] > 0]
        return {"tienda": s.name, "productos_a_reponer": len(rows),
                "pedidos_pendientes": Replenishment.objects.filter(received=None).count(),
                "top": [{"producto": r["name"], "stock": r["quantity"], "pedir": r["order"]} for r in rows[:8]]}
    if name == "productos":
        return {"envejeciendo": aging()[:10]}
    if name == "forecast":
        s = store or Store.objects.order_by("pk").first()
        top = sorted(inventory(s), key=lambda r: -r["forecast"])[:8]
        return {"tienda": s.name, "pronostico_semanal": [{"producto": r["name"], "unidades": r["forecast"]} for r in top]}
    if name == "campanas":
        rows = Campaign.objects.annotate(sent=Count("deliveries"), conv=Count("deliveries__conversion"),
                                         rev=Sum("deliveries__conversion__total")).order_by("-date")[:5]
        return [{"campana": c.name, "enviados": c.sent, "conversiones": c.conv, "ingresos": c.rev or 0} for c in rows]
    if name == "alertas":
        qs = Alert.objects.filter(closed=False).order_by("-pk")[:10]
        return {"abiertas": Alert.objects.filter(closed=False).count(),
                "ultimas": [{"venta": a.sale_id, "regla": a.reason, "score": a.score, "estado": a.status} for a in qs]}
    if name == "clientes":
        tiers = {r["loyalty_tier"]: r["n"] for r in Customer.objects.values("loyalty_tier").annotate(n=Count("id"))}
        return {"total": Customer.objects.count(), "por_nivel": tiers}
    if name == "mercado":
        low = [s["name"] for s in report["stores"] if s["declining"]]
        aged = aging()[:5]
        return {"tendencia": "a la baja" if len(low) > len(report["stores"]) / 2 else "estable o al alza",
                "tiendas_debiles": low, "productos_perdiendo_traccion": [a["name"] for a in aged],
                "clientes_en_riesgo": Wallet.objects.filter(risk__gte=0.65).count(),
                "ticket_medio": round(report["ticket"], 2), "amount_note": report["amount_note"]}
    if name == "propuestas":
        return list(AgentAction.objects.filter(status="pending").values("kind", "title")[:10])
    return {"ayuda": "Puedes preguntar por ventas, tiendas, inventario, clientes en riesgo, campañas, alertas, forecast o el estado del mercado."}


def parse(question):
    data = safe_generate(
        "Elige la herramienta adecuada para la pregunta del gerente y extrae parámetros opcionales: "
        "store (nombre de tienda) y days (número de días del período). Herramientas: " + json.dumps(TOOLS, ensure_ascii=False),
        question,
        {"tool": {"type": "string", "enum": list(TOOLS)},
         "store": {"type": "string"},
         "days": {"type": "integer"}})
    tool = data.get("tool") if data.get("tool") in TOOLS else None
    params = {k: v for k, v in {"store": data.get("store"), "days": data.get("days")}.items() if v and v != "none"}
    if tool is None:
        q = question.lower()
        tool = next((k for k, words in (
            ("resumen_ventas", ("ventas", "vendimos", "ingresos", "factur")),
            ("ranking_tiendas", ("ranking", "mejor tienda", "tienda que más")),
            ("tiendas_baja", ("baja", "caída", "peor tienda")),
            ("clientes_riesgo", ("riesgo", "abandono", "churn", "perder clientes")),
            ("inventario", ("stock", "inventario", "faltante", "reponer", "reposición")),
            ("productos", ("producto", "envejec", "sin rotación")),
            ("forecast", ("pronóstico", "forecast", "demanda")),
            ("campanas", ("campaña", "marketing", "conversi")),
            ("alertas", ("fraude", "alerta", "bloquead")),
            ("clientes", ("cuántos clientes", "nivel", "fidelidad", "tier")),
            ("mercado", ("mercado", "tendencia", "cómo va", "como esta el")),
            ("propuestas", ("propuesta", "agente", "pendiente")),
        ) if any(w in q for w in words)), "otro")
    return tool, params


def compose(question, tool, data):
    brief = safe_generate(
        "Eres el copiloto del gerente de retail. Responde en español, breve (3 frases máx.), con los datos exactos "
        "del JSON; si vienen listas, resume los 3 primeros y el total. No inventes cifras.",
        json.dumps({"pregunta": question, "datos": data}, ensure_ascii=False, default=str)[:6000],
        {"respuesta": {"type": "string"}})
    if isinstance(brief.get("respuesta"), str) and brief["respuesta"].strip():
        return brief["respuesta"].strip()
    return _local_answer(tool, data)


def _local_answer(tool, d):
    if tool == "resumen_ventas":
        return f"En {d['dias']} días ({d['tienda']}): {d['ventas_netas']:,.0f} en {d['tickets']} tickets, ticket medio {d['ticket_medio']}, retención {d['retencion'] or '—'} %."
    if tool == "ranking_tiendas":
        top = d[:1]
        return f"Lidera {top[0]['tienda']} con {top[0]['ventas']:,.0f}." if top and top[0]["ventas"] else "Sin ventas en el período."
    if tool == "tiendas_baja":
        names = [s["tienda"] for s in d["a_la_baja"]]
        return "Tiendas a la baja: " + (", ".join(names) or "ninguna") + "."
    if tool == "clientes_riesgo":
        return f"Hay {d['total_en_riesgo']} clientes en riesgo alto. Top: " + ", ".join(x["cliente"] for x in d["top"][:3]) + "."
    if tool == "inventario":
        return f"{d['tienda']}: {d['productos_a_reponer']} productos por reponer, {d['pedidos_pendientes']} pedidos pendientes."
    if tool == "productos":
        names = [a["name"] for a in d["envejeciendo"][:3]]
        return "Productos perdiendo tracción: " + (", ".join(names) or "ninguno") + "."
    if tool == "forecast":
        return f"Pronóstico semanal en {d['tienda']}: " + ", ".join(f"{p['producto']} ({p['unidades']})" for p in d["pronostico_semanal"][:3]) + "."
    if tool == "campanas":
        return "Últimas campañas: " + "; ".join(f"{c['campana']} ({c['conversiones']} conv.)" for c in d[:3]) + "."
    if tool == "alertas":
        return f"{d['abiertas']} alertas abiertas."
    if tool == "clientes":
        return f"{d['total']:,} clientes. Por nivel: " + ", ".join(f"{k} {v}" for k, v in d["por_nivel"].items()) + "."
    if tool == "mercado":
        return f"Tendencia {d['tendencia']}. Tiendas débiles: {', '.join(d['tiendas_debiles']) or 'ninguna'}. {d['clientes_en_riesgo']} clientes en riesgo."
    if tool == "propuestas":
        return f"{len(d)} propuestas pendientes: " + "; ".join(a["title"] for a in d[:3]) + "." if d else "Sin propuestas pendientes."
    return "Puedes preguntar por ventas, tiendas, inventario, clientes en riesgo, campañas, alertas, forecast o el mercado."


def ask(question):
    tool, params = parse(question)
    data = run_tool(tool, params) if tool != "otro" else run_tool("otro", {})
    answer = compose(question, tool, data)
    notes = [row.get("amount_note") for row in (data if isinstance(data, list) else [data])]
    if any(notes):
        answer += " " + next(note for note in notes if note)
    return {"answer": answer, "tool": tool, "data": data}
