import django
from django.conf import settings
from django.db import connection
from django.db.models import Count
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Customer
from .roles import Team, role
from .language import provider
from .serializers import CustomerSerializer


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    """Estado del sistema: API, base de datos SQLite, cola de tareas y Gemini."""
    db_ok = True
    journal_mode = None
    try:
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA journal_mode;")
            journal_mode = cursor.fetchone()[0]
    except Exception:  # pragma: no cover
        db_ok = False

    return Response(
        {
            "status": "ok" if db_ok else "degraded",
            "app": "Elite Retail Hub",
            "django": django.get_version(),
            "database": {"engine": "sqlite", "ok": db_ok, "journal_mode": journal_mode},
            "task_queue": "django-q2",
            "ai_provider": provider()[0],
            "ai_model": provider()[1],
            "gemini_configured": bool(settings.GEMINI_API_KEY),
            "gemini_model": settings.GEMINI_MODEL,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    u = request.user
    return Response({"username": u.username, "email": u.email, "is_staff": u.is_staff, "role": role(u)})


class CustomerViewSet(viewsets.ReadOnlyModelViewSet):
    """Clientes de la base única. Filtros: ?loyalty_tier=Gold&city=...&search=..."""

    queryset = Customer.objects.all()
    permission_classes = [Team]
    serializer_class = CustomerSerializer
    filterset_fields = ["loyalty_tier", "gender", "city", "country"]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["first_name", "last_name", "email", "=customer_id", "phone_normalized"]
    ordering_fields = ["customer_id", "registration_date", "last_name"]


@api_view(["GET"])
@permission_classes([Team])
def customer_stats(request):
    qs = Customer.objects.all()
    by_tier = {r["loyalty_tier"]: r["n"] for r in qs.values("loyalty_tier").annotate(n=Count("id"))}
    by_gender = {r["gender"] or "N/D": r["n"] for r in qs.values("gender").annotate(n=Count("id"))}
    by_year = [
        {"year": r["registration_date__year"], "n": r["n"]}
        for r in qs.exclude(registration_date=None)
        .values("registration_date__year")
        .annotate(n=Count("id"))
        .order_by("registration_date__year")
    ]
    return Response(
        {
            "total": qs.count(),
            "by_tier": {t: by_tier.get(t, 0) for t in ["Bronze", "Silver", "Gold", "Platinum"]},
            "by_gender": by_gender,
            "registrations_by_year": by_year,
        }
    )
