from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from django.utils import timezone


class LoyaltyTier(models.TextChoices):
    BRONZE = "Bronze", "Bronze"
    SILVER = "Silver", "Silver"
    GOLD = "Gold", "Gold"
    PLATINUM = "Platinum", "Platinum"


class Gender(models.TextChoices):
    MALE = "Male", "Masculino"
    FEMALE = "Female", "Femenino"
    OTHER = "Other", "Otro"


class Customer(models.Model):
    """Ficha única del cliente: base común para CRM, fidelidad, ventas e IA."""

    customer_id = models.PositiveIntegerField("ID cliente", unique=True)
    document = models.CharField(max_length=40, unique=True, null=True, blank=True)
    first_name = models.CharField("nombre", max_length=100)
    last_name = models.CharField("apellido", max_length=100)
    email = models.EmailField("email", db_index=True)
    email_shared = models.BooleanField(
        "email compartido", default=False, help_text="Otro cliente distinto usa el mismo email (revisar calidad)."
    )
    phone = models.CharField("teléfono", max_length=40, blank=True)
    phone_normalized = models.CharField("teléfono normalizado", max_length=20, blank=True, db_index=True)
    date_of_birth = models.DateField("fecha de nacimiento", null=True, blank=True)
    gender = models.CharField("género", max_length=10, choices=Gender.choices, blank=True)
    street_address = models.CharField("dirección", max_length=200, blank=True)
    city = models.CharField("ciudad", max_length=100, blank=True, db_index=True)
    postcode = models.CharField("código postal", max_length=20, blank=True)
    country = models.CharField("país", max_length=100, blank=True)
    loyalty_tier = models.CharField(
        "nivel", max_length=10, choices=LoyaltyTier.choices, default=LoyaltyTier.BRONZE, db_index=True
    )
    registration_date = models.DateField("fecha de registro", null=True, blank=True, db_index=True)
    source = models.CharField("origen", max_length=30, default="customers_master")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering = ["customer_id"]

    def __str__(self):
        return f"{self.customer_id} · {self.first_name} {self.last_name}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


class Store(models.Model):
    external_id = models.PositiveIntegerField(unique=True, null=True, blank=True)
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    city = models.CharField(max_length=100, blank=True)
    opening_hours = models.CharField(max_length=100, blank=True)
    area_m2 = models.PositiveIntegerField(default=0)
    daily_traffic = models.PositiveIntegerField(default=0)
    store_type = models.CharField(max_length=40, blank=True)
    region = models.CharField(max_length=100, blank=True)
    manager_external_id = models.PositiveIntegerField(null=True, blank=True)
    opening_year = models.PositiveIntegerField(null=True, blank=True)
    square_footage = models.PositiveIntegerField(null=True, blank=True)

    def __str__(self):
        return self.name


class Supplier(models.Model):
    external_id = models.PositiveIntegerField(unique=True)
    company_name = models.CharField(max_length=100)
    contact_person = models.CharField(max_length=100)
    contact_email = models.EmailField()
    phone_number = models.CharField(max_length=40)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=100)
    country = models.CharField(max_length=100)
    credit_limit = models.DecimalField(max_digits=14, decimal_places=2)
    payment_terms = models.CharField(max_length=80)

    def __str__(self):
        return self.company_name


class Staff(models.Model):
    external_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=100)
    job_title = models.CharField(max_length=80)
    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    hire_date = models.DateField()
    is_full_time = models.BooleanField()

    def __str__(self):
        return self.name


class Product(models.Model):
    external_id = models.PositiveIntegerField(unique=True, null=True, blank=True)
    sku = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=80)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0.01)])
    cost = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    active = models.BooleanField(default=True)
    category_record = models.ForeignKey("Category", null=True, blank=True, on_delete=models.PROTECT)
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.PROTECT)
    weight_kg = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    reorder_level = models.PositiveIntegerField(null=True, blank=True)
    brand = models.CharField(max_length=100, blank=True)
    color = models.CharField(max_length=80, blank=True)
    material = models.CharField(max_length=80, blank=True)

    def __str__(self):
        return f"{self.sku} - {self.name}"


class Stock(models.Model):
    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=0)
    minimum = models.PositiveIntegerField(default=5)
    maximum = models.PositiveIntegerField(default=2000)
    price_override = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["store", "product"], name="unique_store_product")]


class Wallet(models.Model):
    customer = models.OneToOneField(Customer, on_delete=models.CASCADE, related_name="wallet")
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    points = models.PositiveIntegerField(default=0)
    challenge_month = models.CharField(max_length=7, blank=True)
    risk = models.FloatField(null=True, blank=True)
    segment = models.CharField(max_length=40, default="Sin clasificar")
    preferences = models.CharField(max_length=300, blank=True)


class Sale(models.Model):
    external_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    source_digest = models.CharField(max_length=64, blank=True)
    catalog_priced = models.BooleanField(default=False)
    staff = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.PROTECT)
    payment_method = models.CharField(max_length=40, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="sales")
    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    date = models.DateTimeField(default=timezone.now, db_index=True)
    channel = models.CharField(max_length=10, default="tienda")
    total = models.DecimalField(max_digits=14, decimal_places=2)
    earned = models.PositiveIntegerField(default=0)
    redeemed = models.PositiveIntegerField(default=0)


class SaleLine(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2)


class Movement(models.Model):
    stock = models.ForeignKey(Stock, on_delete=models.PROTECT)
    delta = models.IntegerField()
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.PROTECT)
    date = models.DateTimeField(default=timezone.now)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)


class Alert(models.Model):
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.CASCADE)
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.CASCADE)
    reason = models.CharField(max_length=120)
    score = models.FloatField(default=0)
    status = models.CharField(max_length=12, choices=[("abierta", "Abierta"), ("bloqueada", "Bloqueada"), ("descartada", "Descartada")], default="abierta")
    closed = models.BooleanField(default=False)


class Interaction(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    message = models.CharField(max_length=500)
    date = models.DateTimeField(auto_now_add=True)
    ticket = models.BooleanField(default=False)


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    message = models.CharField(max_length=500)
    date = models.DateTimeField(default=timezone.now)


class Campaign(models.Model):
    name = models.CharField(max_length=100)
    audience = models.CharField(max_length=40)
    segment = models.ForeignKey("Segment", null=True, blank=True, on_delete=models.SET_NULL, related_name="campaigns")
    channel = models.CharField(max_length=12, default="email", choices=[("email", "Email"), ("sms", "SMS"), ("whatsapp", "WhatsApp")])
    unit_cost = models.DecimalField(max_digits=6, decimal_places=2, default="0.05", validators=[MinValueValidator(0)])
    date = models.DateTimeField(default=timezone.now)
    copy_a = models.CharField(max_length=240)
    copy_b = models.CharField(max_length=240)


class Delivery(models.Model):
    campaign = models.ForeignKey(Campaign, related_name="deliveries", on_delete=models.CASCADE)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    variant = models.CharField(max_length=1)
    status = models.CharField(max_length=12, choices=[("pendiente", "Pendiente"), ("enviado", "Enviado"), ("fallido", "Fallido")], default="pendiente")
    sent_at = models.DateTimeField(null=True, blank=True)
    conversion = models.OneToOneField(Sale, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign", "customer"], name="unique_recipient")]


class AuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    date = models.DateTimeField(auto_now_add=True)
    method = models.CharField(max_length=8)
    route = models.CharField(max_length=200)
    status = models.PositiveSmallIntegerField()


class Category(models.Model):
    external_id = models.PositiveIntegerField(unique=True, null=True, blank=True)
    name = models.CharField(max_length=80, unique=True)
    department = models.CharField(max_length=80, blank=True)
    manager_name = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.name


class Segment(models.Model):
    name = models.CharField(max_length=40, unique=True)
    filters = models.JSONField(default=dict)


class ParkedCart(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    items = models.JSONField()
    updated = models.DateTimeField(auto_now=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "store"], name="unique_parked_cart")]


class Replenishment(models.Model):
    stock = models.ForeignKey(Stock, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    ordered = models.DateTimeField(auto_now_add=True)
    received = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["stock"], condition=models.Q(received=None), name="one_pending_order")]


class ReturnRequest(models.Model):
    sale = models.OneToOneField(Sale, on_delete=models.PROTECT)
    reason = models.CharField(max_length=240)
    date = models.DateTimeField(auto_now_add=True)


class AgentAction(models.Model):
    kind = models.CharField(max_length=20, choices=[("campaign", "Campaña"), ("replenishment", "Reposición"), ("markdown", "Liquidación")])
    title = models.CharField(max_length=160)
    detail = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=[("pending", "Pendiente"), ("applied", "Aplicada"), ("rejected", "Rechazada")], default="pending")
    created = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True, blank=True)
