from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import desk, views

router = DefaultRouter()
router.register("customers", views.CustomerViewSet, basename="customer")

urlpatterns = [
    path("health/", views.health, name="health"),
    path("auth/me/", views.me, name="me"),
    path("customers/stats/", views.customer_stats, name="customer-stats"),
    path("customers/<int:pk>/360/", desk.crm),
    path("stores/", desk.stores),
    path("stores/<int:pk>/catalog/", desk.store_catalog),
    path("stores/<int:pk>/stock/", desk.stock),
    path("inventory/restock/", desk.restock),
    path("inventory/orders/", desk.orders),
    path("sales/", desk.pos),
    path("sales/cart/", desk.parked_cart),
    path("sales/<int:pk>/return/", desk.sale_return),
    path("loyalty/me/", desk.loyalty),
    path("ai/recommend/<int:pk>/", desk.recommend),
    path("ai/recommend/<int:pk>/<int:store>/", desk.recommend),
    path("ai/next-offer/<int:pk>/", desk.next_offer),
    path("ai/offer/<int:pk>/", desk.offer),
    path("ai/churn/", desk.churn),
    path("ai/forecast/", desk.forecast),
    path("ai/assistant/", desk.assistant),
    path("analytics/", desk.bi),
    path("analytics/aging/", desk.aging_report),
    path("analytics/simulate/", desk.what_if),
    path("analytics/metrics/", desk.metrics),
    path("marketing/", desk.campaigns),
    path("marketing/segments/", desk.segments),
    path("security/alerts/", desk.alerts),
    path("security/audit/", desk.audit),
    path("inventory/pricing/", desk.pricing),
    path("notifications/", desk.notifications),
    path("agent/", desk.agent_actions),
    path("agent/chat/", desk.universal_agent),
    path("", include(router.urls)),
]
