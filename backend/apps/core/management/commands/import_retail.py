"""Carga histórica de los siete CSV, sin ejecutar checkout ni alterar inventario/puntos."""
import csv
import hashlib
import json
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from itertools import islice
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.core.models import Category, Customer, Product, Sale, SaleLine, Staff, Store, Supplier
from .import_customers import EMAIL_RE, FIELDS, GENDERS, TIERS, normalize_phone


FILES = {
    "customers_master": "customer_id,first_name,last_name,email,phone,date_of_birth,gender,street_address,city,postcode,country,loyalty_tier,registration_date",
    "store_locations": "store_id,store_name,store_type,region,manager_id,opening_year,square_footage",
    "staff_records": "staff_id,staff_name,job_title,store_id,hire_date,is_full_time",
    "supplier_directory": "supplier_id,company_name,contact_person,contact_email,phone_number,address,city,country,credit_limit,payment_terms",
    "product_categories": "category_id,category_name,department,manager_name",
    "products_catalog": "product_id,product_name,sku_code,category_id,supplier_id,unit_cost,retail_price,weight_kg,is_active,reorder_level,brand,color,material",
    "sales_raw_oltp": "txn_id,customer_id,product_id,store_id,staff_id,quantity,payment_method,event_time",
}
BATCH = 1000


def batches(rows):
    iterator = iter(rows)
    while batch := list(islice(iterator, BATCH)):
        yield batch


def text(row, key, limit=100):
    value = row[key].strip()
    if not value or len(value) > limit:
        raise ValueError(f"campo {key}: vacío o demasiado largo")
    return value


def integer(row, key, minimum=1):
    value = int(row[key])
    if not minimum <= value <= 2147483647:
        raise ValueError(f"campo {key}: entero fuera de rango")
    return value


def money(row, key, places=2, minimum=Decimal("0")):
    value = Decimal(row[key])
    quantum = Decimal(10) ** -places
    if not value.is_finite() or value < minimum or value >= Decimal("100000000") or value != value.quantize(quantum):
        raise ValueError(f"campo {key}: decimal fuera de rango")
    return value


def boolean(row, key):
    value = row[key].lower()
    if value not in ("true", "false", "1", "0"):
        raise ValueError(f"campo {key}: booleano inválido")
    return value in ("true", "1")


def customer_values(row):
    email = text(row, "email", 254).lower()
    if not EMAIL_RE.match(email):
        raise ValueError("email inválido")
    gender, tier = GENDERS.get(row["gender"].lower()), TIERS.get(row["loyalty_tier"].lower())
    if gender is None or tier is None:
        raise ValueError("género o nivel inválido")
    return dict(
        customer_id=integer(row, "customer_id"), first_name=text(row, "first_name").title(),
        last_name=text(row, "last_name").title(), email=email, phone=text(row, "phone", 40),
        phone_normalized=normalize_phone(row["phone"]), date_of_birth=date.fromisoformat(row["date_of_birth"]),
        gender=gender, street_address=text(row, "street_address", 200), city=text(row, "city"),
        postcode=text(row, "postcode", 20), country=text(row, "country"), loyalty_tier=tier,
        registration_date=date.fromisoformat(row["registration_date"]), source="customers_master",
    )


class Command(BaseCommand):
    help = "Valida e importa los siete CSV; --dry-run no escribe y las ventas repetidas se omiten."

    def add_arguments(self, parser):
        parser.add_argument("directory")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--timezone", default=settings.TIME_ZONE,
                            help="Zona horaria de event_time cuando no contiene un offset.")
        parser.add_argument("--report", help="Ruta privada para el informe JSON (sin datos personales).")

    def rows(self, name):
        path = self.root / f"{name}.csv"
        with path.open(newline="", encoding="utf-8-sig") as source:
            reader = csv.DictReader(source)
            if not set(FILES[name].split(",")).issubset(reader.fieldnames or []):
                raise CommandError(f"{path.name}: faltan columnas")
            for number, row in enumerate(reader, 2):
                if None in row or any(v is None for v in row.values()):
                    raise CommandError(f"{path.name}:{number}: estructura CSV inválida")
                yield number, {k: v.strip() for k, v in row.items()}

    def master_values(self, name, r):
        if name == "store_locations":
            return dict(external_id=integer(r, "store_id"), name=text(r, "store_name"),
                        store_type=text(r, "store_type", 40), region=text(r, "region"),
                        manager_external_id=integer(r, "manager_id"), opening_year=integer(r, "opening_year"),
                        square_footage=integer(r, "square_footage"))
        if name == "staff_records":
            return dict(external_id=integer(r, "staff_id"), name=text(r, "staff_name"),
                        job_title=text(r, "job_title", 80), store_external_id=integer(r, "store_id"),
                        hire_date=date.fromisoformat(r["hire_date"]), is_full_time=boolean(r, "is_full_time"))
        if name == "supplier_directory":
            values = {k: text(r, k, limit) for k, limit in (
                ("company_name", 100), ("contact_person", 100), ("contact_email", 254),
                ("phone_number", 40), ("address", 200), ("city", 100), ("country", 100), ("payment_terms", 80))}
            if not EMAIL_RE.match(values["contact_email"]):
                raise ValueError("contact_email inválido")
            return dict(external_id=integer(r, "supplier_id"), credit_limit=money(r, "credit_limit"), **values)
        if name == "product_categories":
            return dict(external_id=integer(r, "category_id"), name=text(r, "category_name", 80),
                        department=text(r, "department", 80), manager_name=text(r, "manager_name"))
        return dict(external_id=integer(r, "product_id"), name=text(r, "product_name"),
                    sku=text(r, "sku_code", 50), category_external_id=integer(r, "category_id"),
                    supplier_external_id=integer(r, "supplier_id"), cost=money(r, "unit_cost"),
                    price=money(r, "retail_price", minimum=Decimal("0.01")),
                    weight_kg=money(r, "weight_kg", 3), active=boolean(r, "is_active"),
                    reorder_level=integer(r, "reorder_level", 0), brand=text(r, "brand"),
                    color=text(r, "color", 80), material=text(r, "material", 80))

    def sales(self):
        for number, row in self.rows("sales_raw_oltp"):
            try:
                event = datetime.fromisoformat(row["event_time"])
                if timezone.is_naive(event):
                    event = timezone.make_aware(event, self.tz)
                values = dict(external_id="oltp:" + text(row, "txn_id", 70),
                              customer=integer(row, "customer_id"), product=integer(row, "product_id"),
                              store=integer(row, "store_id"), staff=integer(row, "staff_id"),
                              quantity=integer(row, "quantity"), date=event,
                              payment_method=text(row, "payment_method", 40),
                              source_digest=hashlib.sha256(json.dumps(
                                  row, sort_keys=True, ensure_ascii=False).encode()).hexdigest())
                for key, table in (("customer", "customers_master"), ("product", "products_catalog"),
                                   ("store", "store_locations"), ("staff", "staff_records")):
                    if values[key] not in self.ids[table]:
                        raise ValueError(f"referencia ausente: {key}")
                yield values
            except (ValueError, ArithmeticError) as exc:
                raise CommandError(f"sales_raw_oltp.csv:{number}: {exc}") from exc

    def existing_sales(self, batch):
        existing = dict(Sale.objects.filter(external_id__in=[r["external_id"] for r in batch])
                        .values_list("external_id", "source_digest"))
        for row in batch:
            if row["external_id"] in existing and existing[row["external_id"]] != row["source_digest"]:
                raise CommandError(f"Venta {row['external_id']}: contenido distinto al importado; no se sobrescribe.")
        return existing

    def validate(self):
        self.ids, self.masters, self.emails = {}, {}, Counter()
        counts, hashes = {}, {}
        for name in FILES:
            path = self.root / f"{name}.csv"
            if not path.is_file():
                raise CommandError(f"Falta {path.name}")
            with path.open("rb") as source:
                hashes[name] = hashlib.file_digest(source, "sha256").hexdigest()
        for name in FILES:
            if name == "sales_raw_oltp":
                continue
            seen, records = set(), {}
            for number, row in self.rows(name):
                try:
                    values = customer_values(row) if name == "customers_master" else self.master_values(name, row)
                    key = values["customer_id"] if name == "customers_master" else values["external_id"]
                    if key in seen:
                        raise ValueError("ID repetido")
                    seen.add(key)
                    if name == "customers_master":
                        self.emails[values["email"]] += 1
                    else:
                        records[key] = values
                except (ValueError, ArithmeticError) as exc:
                    raise CommandError(f"{name}.csv:{number}: {exc}") from exc
            self.ids[name], self.masters[name], counts[name] = seen, records, len(seen)
        for record in self.masters["staff_records"].values():
            if record["store_external_id"] not in self.ids["store_locations"]:
                raise CommandError("Empleado con tienda inexistente")
        for record in self.masters["products_catalog"].values():
            if (record["category_external_id"] not in self.ids["product_categories"]
                    or record["supplier_external_id"] not in self.ids["supplier_directory"]):
                raise CommandError("Producto con categoría/proveedor inexistente")
        for name, field in (("products_catalog", "sku"), ("product_categories", "name")):
            values = [r[field] for r in self.masters[name].values()]
            if len(values) != len(set(values)):
                raise CommandError(f"{name}: {field} repetido")
        # No fusionar accidentalmente datos demo/manuales con identificadores del CSV.
        for model, name, natural in ((Product, "products_catalog", "sku"), (Category, "product_categories", "name")):
            occupied = dict(model.objects.values_list(natural, "external_id"))
            for row in self.masters[name].values():
                if row[natural] in occupied and occupied[row[natural]] != row["external_id"]:
                    raise CommandError(f"{name}: colisión con un registro existente")
        for cid, source in Customer.objects.values_list("customer_id", "source").iterator():
            if cid in self.ids["customers_master"] and source != "customers_master":
                raise CommandError(f"Cliente {cid}: ID ocupado por otro origen")
        for code, external_id in Store.objects.values_list("code", "external_id"):
            if code.startswith("csv-store-") and external_id is None:
                raise CommandError("Código de tienda CSV ocupado por un registro manual")
        seen, count, skipped, units, amount, first, last = set(), 0, 0, 0, Decimal("0"), None, None
        for batch in batches(self.sales()):
            skipped += len(self.existing_sales(batch))
            for row in batch:
                if row["external_id"] in seen:
                    raise CommandError(f"Venta repetida en CSV: {row['external_id']}")
                seen.add(row["external_id"])
                count += 1
                units += row["quantity"]
                amount += self.masters["products_catalog"][row["product"]]["price"] * row["quantity"]
                first = min(first, row["date"]) if first else row["date"]
                last = max(last, row["date"]) if last else row["date"]
        counts["sales_raw_oltp"] = count
        unresolved = sorted({r["manager_external_id"] for r in self.masters["store_locations"].values()}
                            - self.ids["staff_records"])
        return dict(rows=counts, sha256=hashes, timezone=str(self.tz), sales_existing=skipped,
                    units=units, catalog_estimated_total=str(amount), first_sale=str(first), last_sale=str(last),
                    unresolved_manager_ids=unresolved,
                    notes=["Importes estimados con catálogo; CSV sin precio histórico.",
                           "No se importan existencias ni se calculan puntos o canjes.",
                           "manager_external_id conserva la referencia original aunque no exista en staff."])

    def save_masters(self):
        maps = {}
        for model, name in ((Supplier, "supplier_directory"), (Category, "product_categories"),
                            (Store, "store_locations"), (Staff, "staff_records"), (Product, "products_catalog")):
            maps[name] = {}
            for external_id, original in self.masters[name].items():
                values = original.copy()
                values.pop("external_id")
                if model is Store:
                    values["code"] = f"csv-store-{external_id}"
                    values["area_m2"] = round(values["square_footage"] * 0.09290304)
                elif model is Staff:
                    values["store"] = maps["store_locations"][values.pop("store_external_id")]
                elif model is Product:
                    category = maps["product_categories"][values.pop("category_external_id")]
                    values.update(category_record=category, category=category.name,
                                  supplier=maps["supplier_directory"][values.pop("supplier_external_id")])
                obj, _ = model.objects.update_or_create(external_id=external_id, defaults=values)
                maps[name][external_id] = obj
        for batch in batches(self.rows("customers_master")):
            people = []
            for _, row in batch:
                values = customer_values(row)
                values["email_shared"] = self.emails[values["email"]] > 1
                people.append(Customer(**values))
            Customer.objects.bulk_create(people, batch_size=500, update_conflicts=True,
                                         unique_fields=["customer_id"], update_fields=FIELDS + ["updated_at"])
        return maps

    @transaction.atomic
    def apply(self):
        maps = self.save_masters()
        people = dict(Customer.objects.values_list("customer_id", "pk"))
        created, skipped = 0, 0
        for batch in batches(self.sales()):
            existing = self.existing_sales(batch)
            pending = [r for r in batch if r["external_id"] not in existing]
            sales = [Sale(
                external_id=r["external_id"], source_digest=r["source_digest"], catalog_priced=True,
                customer_id=people[r["customer"]], store=maps["store_locations"][r["store"]],
                staff=maps["staff_records"][r["staff"]], date=r["date"], channel="importado",
                payment_method=r["payment_method"],
                total=maps["products_catalog"][r["product"]].price * r["quantity"],
            ) for r in pending]
            Sale.objects.bulk_create(sales, batch_size=500)
            SaleLine.objects.bulk_create([
                SaleLine(sale=sale, product=maps["products_catalog"][r["product"]],
                         quantity=r["quantity"], price=maps["products_catalog"][r["product"]].price)
                for sale, r in zip(sales, pending)
            ], batch_size=500)
            created += len(sales)
            skipped += len(existing)
            if (created + skipped) % 100000 == 0:
                self.stdout.write(f"Ventas procesadas: {created + skipped:,}")
        return dict(sales_created=created, sales_skipped=skipped)

    def handle(self, *args, **options):
        self.root = Path(options["directory"])
        self.tz = ZoneInfo(options["timezone"])
        report = self.validate()
        self.stdout.write(json.dumps(report, ensure_ascii=False))
        if not options["dry_run"]:
            report.update(self.apply())
        report["dry_run"] = options["dry_run"]
        if options["report"]:
            path = Path(options["report"])
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            path.chmod(0o600)
        self.stdout.write(self.style.SUCCESS(json.dumps(report, ensure_ascii=False)))
