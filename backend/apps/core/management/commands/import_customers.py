"""Importa clientes desde Excel/CSV a la base única, limpiando y deduplicando.

Uso:
    python manage.py import_customers data_import/datos.xlsx
"""
import csv
import re
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.models import Customer, Gender, LoyaltyTier
from apps.core.xlsx_reader import iter_xlsx_rows

FIELDS = [
    "first_name", "last_name", "email", "email_shared", "phone", "phone_normalized", "date_of_birth", "gender",
    "street_address", "city", "postcode", "country", "loyalty_tier", "registration_date", "source",
]
TIERS = {t.value.lower(): t.value for t in LoyaltyTier}
GENDERS = {g.value.lower(): g.value for g in Gender}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean(value, max_len=None):
    value = (value or "").strip()
    value = re.sub(r"\s+", " ", value)
    return value[:max_len] if max_len else value


def parse_date(value):
    try:
        return date.fromisoformat(clean(value)[:10])
    except ValueError:
        return None


def normalize_phone(value):
    base = re.split(r"x", (value or "").lower())[0]  # quita la extensión
    digits = re.sub(r"\D", "", base)
    if digits.startswith("001"):
        digits = digits[3:]
    elif len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits[:20]


def read_rows(path: Path):
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            yield from csv.reader(fh)
    else:
        yield from iter_xlsx_rows(path)


class Command(BaseCommand):
    help = "Importa clientes (customers_master) desde .xlsx o .csv con limpieza y deduplicación."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Ruta al archivo .xlsx o .csv")
        parser.add_argument("--batch", type=int, default=2000)

    def handle(self, *args, **opts):
        path = Path(opts["path"])
        if not path.exists():
            raise CommandError(f"No existe el archivo: {path}")

        rows = read_rows(path)
        header = [h.strip().lower() for h in next(rows)]
        required = {"customer_id", "first_name", "last_name", "email"}
        if not required.issubset(header):
            raise CommandError(f"Faltan columnas obligatorias: {required - set(header)}")
        col = {name: i for i, name in enumerate(header)}

        stats = dict(read=0, invalid=0, dup_id=0, dup_person=0, shared_email=0, created=0, updated=0)
        seen_ids, seen_people = set(), set()
        email_owner_count = {}
        records = {}

        def get(row, name):
            i = col.get(name)
            return row[i] if i is not None and i < len(row) else ""

        for row in rows:
            stats["read"] += 1
            try:
                cid = int(clean(get(row, "customer_id")))
            except ValueError:
                stats["invalid"] += 1
                continue
            email = clean(get(row, "email")).lower()
            if not EMAIL_RE.match(email) or not clean(get(row, "first_name")):
                stats["invalid"] += 1
                continue
            if cid in seen_ids:
                stats["dup_id"] += 1
                continue
            first = clean(get(row, "first_name"), 100).title()
            last = clean(get(row, "last_name"), 100).title()
            phone = clean(get(row, "phone"), 40)
            phone_norm = normalize_phone(phone)
            # Misma persona = mismo nombre + (mismo email o mismo teléfono).
            name_key = (first.lower(), last.lower())
            keys = [("e", email, *name_key)]
            if phone_norm:
                keys.append(("p", phone_norm, *name_key))
            if any(k in seen_people for k in keys):
                stats["dup_person"] += 1
                continue
            seen_ids.add(cid)
            seen_people.update(keys)
            email_owner_count[email] = email_owner_count.get(email, 0) + 1
            records[cid] = dict(
                first_name=first,
                last_name=last,
                email=email,
                phone=phone,
                phone_normalized=phone_norm,
                date_of_birth=parse_date(get(row, "date_of_birth")),
                gender=GENDERS.get(clean(get(row, "gender")).lower(), ""),
                street_address=clean(get(row, "street_address"), 200),
                city=clean(get(row, "city"), 100),
                postcode=clean(get(row, "postcode"), 20),
                country=clean(get(row, "country"), 100),
                loyalty_tier=TIERS.get(clean(get(row, "loyalty_tier")).lower(), LoyaltyTier.BRONZE.value),
                registration_date=parse_date(get(row, "registration_date")),
                source="customers_master",
            )

        for data in records.values():
            data["email_shared"] = email_owner_count[data["email"]] > 1
            stats["shared_email"] += data["email_shared"]

        self.stdout.write(f"Filas leídas: {stats['read']:,}. Guardando {len(records):,} clientes...")
        batch = opts["batch"]
        existing = dict(Customer.objects.values_list("customer_id", "id"))

        with transaction.atomic():
            to_create = [Customer(customer_id=cid, **data) for cid, data in records.items() if cid not in existing]
            Customer.objects.bulk_create(to_create, batch_size=batch)
            stats["created"] = len(to_create)

            to_update = [
                Customer(id=existing[cid], customer_id=cid, **data) for cid, data in records.items() if cid in existing
            ]
            if to_update:
                Customer.objects.bulk_update(to_update, FIELDS, batch_size=batch)
            stats["updated"] = len(to_update)

        self.stdout.write(self.style.SUCCESS(
            "Importación terminada → "
            f"creados: {stats['created']:,} | actualizados: {stats['updated']:,} | "
            f"inválidos: {stats['invalid']:,} | duplicados por ID: {stats['dup_id']:,} | "
            f"misma persona repetida: {stats['dup_person']:,} | con email compartido (marcados): {stats['shared_email']:,}"
        ))
