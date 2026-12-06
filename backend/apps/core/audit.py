from django.db import DatabaseError
import logging

from .models import AuditEvent


def audit_writes(get_response):
    def middleware(request):
        response = get_response(request)
        if request.path.startswith(("/api/", "/admin/")) and request.method in ("POST", "PUT", "PATCH", "DELETE"):
            actor = getattr(request, "user", None)
            try:
                AuditEvent.objects.create(actor=actor if getattr(actor, "is_authenticated", False) else None,
                                          method=request.method, route=request.path[:200], status=response.status_code)
            except DatabaseError:
                logging.getLogger(__name__).exception("No se pudo guardar el evento de auditoría")
        return response
    return middleware
