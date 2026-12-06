from rest_framework import serializers

from .models import Customer


class CustomerSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = Customer
        fields = [
            "id", "customer_id", "full_name", "first_name", "last_name", "email", "email_shared", "phone",
            "date_of_birth", "gender", "street_address", "city", "postcode", "country",
            "loyalty_tier", "registration_date",
        ]
