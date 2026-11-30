import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token

from warehouse.models import (
    OccupancyHistory,
    Pallet,
    Shuttle,
    WarehouseLocation,
    WAREHOUSE_LOCATION_CODES,
)


class Command(BaseCommand):
    help = "Create or update reproducible warehouse demo accounts and data."

    def handle(self, *args, **options):
        account_specs = [
            ("EVAL_ADMIN_USERNAME", "EVAL_ADMIN_PASSWORD", "admin"),
            ("EVAL_AUDITOR_USERNAME", "EVAL_AUDITOR_PASSWORD", "auditor"),
            ("EVAL_TECHNICIAN_USERNAME", "EVAL_TECHNICIAN_PASSWORD", "technician"),
        ]
        credentials = []
        missing = []
        for username_key, password_key, role in account_specs:
            username = os.environ.get(username_key, "").strip()
            password = os.environ.get(password_key, "")
            if not username:
                missing.append(username_key)
            if not password:
                missing.append(password_key)
            credentials.append((username, password, role))
        if missing:
            raise CommandError("Required environment variables are missing or empty: " + ", ".join(missing))
        usernames = [username for username, _, _ in credentials]
        if len(set(usernames)) != len(usernames):
            raise CommandError("The three demo usernames must be distinct.")

        User = get_user_model()
        with transaction.atomic():
            for username, password, role in credentials:
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={"role": role, "is_active": True},
                )
                password_changed = created or not user.check_password(password)
                was_inactive = not user.is_active
                user.role = role
                user.is_active = True
                update_fields = ["role", "is_active"]
                if password_changed:
                    user.set_password(password)
                    update_fields.append("password")
                user.save(update_fields=update_fields)
                if not created and (password_changed or was_inactive):
                    Token.objects.filter(user=user).delete()
                if created:
                    self.stdout.write(f"Created {role} account: {username}")
                else:
                    self.stdout.write(f"Updated {role} account: {username}")

            for code in WAREHOUSE_LOCATION_CODES:
                WarehouseLocation.objects.update_or_create(
                    code=code,
                    defaults={"is_transfer_point": code == "A1"},
                )

            Shuttle.objects.update_or_create(
                identifier="SHUTTLE-01",
                defaults={"status": "idle", "battery_percentage": 95},
            )

            demo_pallets = [
                ("DEMO-PALLET-001", "DEMO-BC-001", "Widget A", 24, "B1"),
                ("DEMO-PALLET-002", "DEMO-BC-002", "Widget B", 12, "C1"),
                ("DEMO-PALLET-003", "DEMO-BC-003", "Widget C", 36, "D2"),
                ("DEMO-PALLET-004", "DEMO-BC-004", "Packing Material", 18, "E3"),
                ("DEMO-PALLET-005", "DEMO-BC-005", "Spare Parts", 7, "B4"),
            ]
            for pallet_number, barcode, product_name, quantity, code in demo_pallets:
                Pallet.objects.get_or_create(
                    pallet_number=pallet_number,
                    defaults={
                        "barcode": barcode,
                        "product_name": product_name,
                        "quantity": quantity,
                        "location": WarehouseLocation.objects.get(code=code),
                    },
                )

            today = timezone.localdate()
            occupied_counts = (6, 8, 7, 9, 10, 8, 11)
            for days_ago, occupied in enumerate(reversed(occupied_counts), start=1):
                snapshot_date = today - timedelta(days=days_ago)
                OccupancyHistory.objects.update_or_create(
                    date=snapshot_date,
                    defaults={"occupied_count": occupied, "free_count": 24 - occupied},
                )

        self.stdout.write(self.style.SUCCESS("Demo warehouse data is ready."))
