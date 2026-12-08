from django.contrib import admin

from .models import (
    Alert, AuditEvent, Campaign, Category, Customer, Delivery, Interaction,
    Movement, ParkedCart, Product, Replenishment, ReturnRequest, Review, Sale,
    Segment, Staff, Stock, Store, Supplier, Wallet,
)


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("customer_id", "first_name", "last_name", "email", "city", "loyalty_tier", "registration_date")
    list_filter = ("loyalty_tier", "gender", "email_shared", "country")
    search_fields = ("customer_id", "first_name", "last_name", "email", "phone_normalized", "city", "document")
    list_per_page = 50
    show_full_result_count = False


admin.site.register([Store, Product, Category, Wallet, Interaction, Review, Alert, Segment, ParkedCart])


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("external_id", "company_name", "country", "payment_terms")
    search_fields = ("company_name", "external_id")


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = ("external_id", "name", "job_title", "store", "is_full_time")
    list_filter = ("job_title", "store")
    search_fields = ("external_id", "name")
    list_select_related = ("store",)


class LedgerAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register([AuditEvent, Sale, Stock, Movement, Campaign, Delivery, Replenishment, ReturnRequest], LedgerAdmin)
