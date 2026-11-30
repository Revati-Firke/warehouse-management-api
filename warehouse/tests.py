import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, close_old_connections, transaction
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from warehouse.models import OccupancyHistory, Pallet, Shuttle, WarehouseLocation


User = get_user_model()
DEMO_ENV = {
    "EVAL_ADMIN_USERNAME": "seed-admin",
    "EVAL_ADMIN_PASSWORD": "Seed-Admin-Only!2026",
    "EVAL_AUDITOR_USERNAME": "seed-auditor",
    "EVAL_AUDITOR_PASSWORD": "Seed-Auditor-Only!2026",
    "EVAL_TECHNICIAN_USERNAME": "seed-technician",
    "EVAL_TECHNICIAN_PASSWORD": "Seed-Technician-Only!2026",
}


class WarehouseApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username="admin", password="StrongPassword!123", role=User.Role.ADMIN
        )
        cls.auditor = User.objects.create_user(
            username="auditor", password="StrongPassword!123", role=User.Role.AUDITOR
        )
        cls.technician = User.objects.create_user(
            username="technician", password="StrongPassword!123", role=User.Role.TECHNICIAN
        )
        cls.inactive = User.objects.create_user(
            username="inactive",
            password="StrongPassword!123",
            role=User.Role.TECHNICIAN,
            is_active=False,
        )
        for column in "ABCDE":
            for row in range(1, 6):
                code = f"{column}{row}"
                WarehouseLocation.objects.create(code=code, is_transfer_point=(code == "A1"))
        Shuttle.objects.create(identifier="SHUTTLE-01", status="idle", battery_percentage=95)

    def setUp(self):
        self.admin_token = Token.objects.get_or_create(user=self.admin)[0]
        self.auditor_token = Token.objects.get_or_create(user=self.auditor)[0]
        self.technician_token = Token.objects.get_or_create(user=self.technician)[0]

    def authorize(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

    def load_payload(self, **overrides):
        payload = {
            "pallet_number": "PALLET-100",
            "barcode": "BARCODE-100",
            "product_name": "Test Product",
            "quantity": 10,
            "location_code": "B1",
        }
        payload.update(overrides)
        return payload

    def test_health_is_public(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "ok"})

    def test_login_returns_user_role_and_rejects_inactive_accounts(self):
        response = self.client.post(
            reverse("login"),
            {"username": "technician", "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["role"], "technician")
        inactive_response = self.client.post(
            reverse("login"),
            {"username": "inactive", "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(inactive_response.status_code, 401)

    def test_passwords_are_hashed_and_deactivated_tokens_are_rejected(self):
        self.assertNotEqual(self.technician.password, "StrongPassword!123")
        self.assertTrue(self.technician.check_password("StrongPassword!123"))
        inactive_token = Token.objects.create(user=self.inactive)
        self.authorize(inactive_token)
        response = self.client.get(reverse("current-user"))
        self.assertEqual(response.status_code, 401)

    def test_unauthenticated_requests_are_rejected(self):
        response = self.client.get(reverse("warehouse-locations"))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.post(reverse("pallet-load"), {}, format="json").status_code, 401)
        self.assertEqual(
            self.client.post(reverse("pallet-unload"), {"location_code": "B1"}, format="json").status_code,
            401,
        )

    def test_auditor_can_read_but_cannot_load(self):
        self.authorize(self.auditor_token)
        self.assertEqual(self.client.get(reverse("warehouse-locations")).status_code, 200)
        response = self.client.post(reverse("pallet-load"), self.load_payload(), format="json")
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_users_but_technician_cannot(self):
        self.authorize(self.admin_token)
        response = self.client.post(
            reverse("user-list-create"),
            {"username": "new-auditor", "password": "GoodPass!12345", "role": "auditor"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["role"], "auditor")
        invalid_role = self.client.post(
            reverse("user-list-create"),
            {"username": "new-admin", "password": "GoodPass!67890", "role": "admin"},
            format="json",
        )
        self.assertEqual(invalid_role.status_code, 400)

        self.authorize(self.technician_token)
        denied = self.client.get(reverse("user-list-create"))
        self.assertEqual(denied.status_code, 403)

    def test_role_access_matrix_for_reads_load_unload_and_user_management(self):
        stored_pallet = Pallet.objects.create(
            pallet_number="ROLE-PALLET",
            barcode="ROLE-BARCODE",
            product_name="Role Test",
            quantity=1,
            location=WarehouseLocation.objects.get(code="B1"),
        )
        role_tokens = [
            (User.Role.ADMIN, self.admin_token),
            (User.Role.AUDITOR, self.auditor_token),
            (User.Role.TECHNICIAN, self.technician_token),
        ]
        for role, token in role_tokens:
            with self.subTest(role=role):
                self.authorize(token)
                self.assertEqual(self.client.get(reverse("warehouse-locations")).status_code, 200)
                self.assertEqual(self.client.get(reverse("pallet-list")).status_code, 200)
                self.assertEqual(
                    self.client.get(reverse("pallet-detail", args=[stored_pallet.pk])).status_code, 200
                )
                self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
                self.assertEqual(self.client.get(reverse("shuttle")).status_code, 200)
                history_status = self.client.get(reverse("occupancy-history")).status_code
                self.assertEqual(history_status, 403 if role == User.Role.TECHNICIAN else 200)
                users_status = self.client.get(reverse("user-list-create")).status_code
                self.assertEqual(users_status, 200 if role == User.Role.ADMIN else 403)

                location_code = {
                    User.Role.ADMIN: "B2",
                    User.Role.AUDITOR: "C2",
                    User.Role.TECHNICIAN: "D2",
                }[role]
                payload = self.load_payload(
                    pallet_number=f"{role}-PALLET",
                    barcode=f"{role}-BARCODE",
                    location_code=location_code,
                )
                load_response = self.client.post(reverse("pallet-load"), payload, format="json")
                if role == User.Role.AUDITOR:
                    self.assertEqual(load_response.status_code, 403)
                    self.assertEqual(
                        self.client.post(
                            reverse("pallet-unload"),
                            {"location_code": "B1"},
                            format="json",
                        ).status_code,
                        403,
                    )
                else:
                    self.assertEqual(load_response.status_code, 201)
                    self.assertEqual(
                        self.client.post(
                            reverse("pallet-unload"),
                            {"location_code": location_code},
                            format="json",
                        ).status_code,
                        200,
                    )

    def test_admin_can_reset_password_and_deactivate_access(self):
        self.authorize(self.admin_token)
        response = self.client.post(
            reverse("user-password", args=[self.technician.pk]),
            {"new_password": "New-Technician-Password!2026"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.technician).exists())
        self.assertTrue(self.technician.__class__.objects.get(pk=self.technician.pk).check_password(
            "New-Technician-Password!2026"
        ))

        technician_token = Token.objects.create(user=self.technician)
        deactivated = self.client.post(reverse("user-deactivate", args=[self.technician.pk]))
        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(Token.objects.filter(key=technician_token.key).exists())

        self.authorize(technician_token)
        self.assertEqual(self.client.get(reverse("current-user")).status_code, 401)

    def test_load_persists_pallet_and_rejects_invalid_or_occupied_destinations(self):
        self.authorize(self.technician_token)
        response = self.client.post(reverse("pallet-load"), self.load_payload(), format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["location_code"], "B1")
        self.assertTrue(Pallet.objects.filter(pallet_number="PALLET-100").exists())

        occupied = self.client.post(
            reverse("pallet-load"),
            self.load_payload(pallet_number="PALLET-101", barcode="BARCODE-101"),
            format="json",
        )
        self.assertEqual(occupied.status_code, 409)
        self.assertIn("already occupied", str(occupied.data).lower())

        transfer = self.client.post(
            reverse("pallet-load"),
            self.load_payload(pallet_number="PALLET-102", barcode="BARCODE-102", location_code="A1"),
            format="json",
        )
        self.assertEqual(transfer.status_code, 400)

    def test_load_rejects_duplicate_pallet_number_and_barcode(self):
        self.authorize(self.technician_token)
        Pallet.objects.create(
            pallet_number="PALLET-EXISTING",
            barcode="BARCODE-EXISTING",
            product_name="Existing",
            quantity=1,
            location=WarehouseLocation.objects.get(code="B1"),
        )
        duplicate_number = self.client.post(
            reverse("pallet-load"),
            self.load_payload(pallet_number="PALLET-EXISTING", location_code="C1"),
            format="json",
        )
        self.assertEqual(duplicate_number.status_code, 409)
        duplicate_barcode = self.client.post(
            reverse("pallet-load"),
            self.load_payload(barcode="BARCODE-EXISTING", location_code="C1"),
            format="json",
        )
        self.assertEqual(duplicate_barcode.status_code, 409)

    def test_load_validates_required_fields_and_positive_quantity(self):
        self.authorize(self.technician_token)
        missing = self.client.post(reverse("pallet-load"), {}, format="json")
        self.assertEqual(missing.status_code, 400)
        invalid_quantity = self.client.post(
            reverse("pallet-load"), self.load_payload(quantity=0), format="json"
        )
        self.assertEqual(invalid_quantity.status_code, 400)
        negative_quantity = self.client.post(
            reverse("pallet-load"), self.load_payload(quantity=-1), format="json"
        )
        self.assertEqual(negative_quantity.status_code, 400)
        for code in ("ZZ", "F1"):
            with self.subTest(location_code=code):
                invalid_location = self.client.post(
                    reverse("pallet-load"),
                    self.load_payload(location_code=code),
                    format="json",
                )
                self.assertEqual(invalid_location.status_code, 400)
                self.assertIn("location_code", invalid_location.data)

    def test_unload_removes_pallet_and_frees_location(self):
        pallet = Pallet.objects.create(
            pallet_number="PALLET-UNLOAD",
            barcode="BARCODE-UNLOAD",
            product_name="Unload Me",
            quantity=3,
            location=WarehouseLocation.objects.get(code="B1"),
        )
        self.authorize(self.technician_token)
        response = self.client.post(
            reverse("pallet-unload"), {"location_code": "B1"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["unloaded"])
        self.assertFalse(Pallet.objects.filter(pk=pallet.pk).exists())
        empty_unload = self.client.post(
            reverse("pallet-unload"), {"location_code": "B1"}, format="json"
        )
        self.assertEqual(empty_unload.status_code, 409)
        for code in ("ZZ", "A1"):
            with self.subTest(location_code=code):
                invalid_unload = self.client.post(
                    reverse("pallet-unload"), {"location_code": code}, format="json"
                )
                self.assertEqual(invalid_unload.status_code, 400)

    def test_missing_pallet_detail_returns_not_found(self):
        self.authorize(self.technician_token)
        response = self.client.get(reverse("pallet-detail", args=[99999]))
        self.assertEqual(response.status_code, 404)

    def test_dashboard_and_seven_day_history(self):
        Pallet.objects.create(
            pallet_number="PALLET-DASH",
            barcode="BARCODE-DASH",
            product_name="Dashboard",
            quantity=4,
            location=WarehouseLocation.objects.get(code="B1"),
        )
        today = timezone.localdate()
        for days_ago in range(1, 8):
            OccupancyHistory.objects.create(
                date=today - timedelta(days=days_ago),
                occupied_count=days_ago,
                free_count=24 - days_ago,
            )

        self.authorize(self.auditor_token)
        current = self.client.get(reverse("dashboard"))
        self.assertEqual(current.status_code, 200)
        self.assertEqual(current.data, {"occupied": 1, "free": 23, "total": 24})
        self.assertEqual(current.data["occupied"] + current.data["free"], 24)
        history = self.client.get(reverse("occupancy-history"))
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.data), 7)
        self.assertTrue(all(entry["occupied"] + entry["free"] == 24 for entry in history.data))

        self.authorize(self.technician_token)
        self.assertEqual(self.client.get(reverse("occupancy-history")).status_code, 403)

    def test_database_constraints_reject_invalid_location_codes_and_history_totals(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WarehouseLocation.objects.create(code="F1", is_transfer_point=False)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WarehouseLocation.objects.create(code="A1", is_transfer_point=False)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OccupancyHistory.objects.create(
                    date=timezone.localdate() - timedelta(days=1),
                    occupied_count=3,
                    free_count=20,
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number="ZERO-QUANTITY",
                    barcode="ZERO-QUANTITY",
                    product_name="Invalid",
                    quantity=0,
                    location=WarehouseLocation.objects.get(code="B1"),
                )
        Pallet.objects.create(
            pallet_number="LOCATION-UNIQUE-1",
            barcode="LOCATION-UNIQUE-1",
            product_name="First",
            quantity=1,
            location=WarehouseLocation.objects.get(code="B1"),
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number="LOCATION-UNIQUE-2",
                    barcode="LOCATION-UNIQUE-2",
                    product_name="Second",
                    quantity=1,
                    location=WarehouseLocation.objects.get(code="B1"),
                )

    def test_health_reports_unavailable_when_required_tables_are_missing(self):
        with patch("warehouse.views.connection.introspection.table_names", return_value=[]):
            response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data, {"status": "unavailable"})


class SeedDemoCommandTests(APITestCase):
    def test_seed_is_idempotent_preserves_unrelated_data_and_revokes_reset_tokens(self):
        unrelated_user = User.objects.create_user(
            username="unrelated-user",
            password="Unrelated-Password!2026",
            role=User.Role.TECHNICIAN,
        )
        unrelated_pallet = Pallet.objects.create(
            pallet_number="UNRELATED-PALLET",
            barcode="UNRELATED-BARCODE",
            product_name="Keep Me",
            quantity=2,
            location=WarehouseLocation.objects.create(code="E5"),
        )
        old_history = OccupancyHistory.objects.create(
            date=timezone.localdate() - timedelta(days=30),
            occupied_count=4,
            free_count=20,
        )
        with patch.dict(os.environ, DEMO_ENV):
            call_command("seed_demo", stdout=StringIO())
            expected_history = list(
                OccupancyHistory.objects.order_by("date").values_list(
                    "date", "occupied_count", "free_count"
                )
            )
            admin = User.objects.get(username="seed-admin")
            token = Token.objects.create(user=admin)
            call_command("seed_demo", stdout=StringIO())

            self.assertEqual(User.objects.count(), 4)
            self.assertEqual(WarehouseLocation.objects.count(), 25)
            self.assertEqual(Pallet.objects.count(), 6)
            self.assertEqual(Shuttle.objects.count(), 1)
            self.assertEqual(OccupancyHistory.objects.count(), 8)
            self.assertEqual(
                list(
                    OccupancyHistory.objects.order_by("date").values_list(
                        "date", "occupied_count", "free_count"
                    )
                ),
                expected_history,
            )
            self.assertSetEqual(
                set(
                    Pallet.objects.filter(pallet_number__startswith="DEMO-PALLET-")
                    .values_list("pallet_number", flat=True)
                ),
                {f"DEMO-PALLET-{number:03d}" for number in range(1, 6)},
            )
            self.assertEqual(Pallet.objects.get(pk=unrelated_pallet.pk).product_name, "Keep Me")
            self.assertTrue(User.objects.filter(pk=unrelated_user.pk).exists())
            self.assertTrue(OccupancyHistory.objects.filter(pk=old_history.pk).exists())
            self.assertTrue(Token.objects.filter(pk=token.pk).exists())

            changed_password_env = dict(DEMO_ENV, EVAL_ADMIN_PASSWORD="Changed-Admin-Password!2026")
            with patch.dict(os.environ, changed_password_env):
                call_command("seed_demo", stdout=StringIO())
            admin.refresh_from_db()
            self.assertTrue(admin.check_password("Changed-Admin-Password!2026"))
            self.assertFalse(Token.objects.filter(user=admin).exists())

            self.assertEqual(User.objects.get(username="seed-admin").role, User.Role.ADMIN)
            self.assertEqual(User.objects.get(username="seed-auditor").role, User.Role.AUDITOR)
            self.assertEqual(User.objects.get(username="seed-technician").role, User.Role.TECHNICIAN)

    def test_seed_requires_all_demo_credentials(self):
        empty_environment = {key: "" for key in DEMO_ENV}
        with patch.dict(os.environ, empty_environment):
            with self.assertRaisesRegex(CommandError, "EVAL_ADMIN_USERNAME"):
                call_command("seed_demo", stdout=StringIO())


class ConcurrentLoadTests(TransactionTestCase):
    reset_sequences = True

    def test_competing_loads_cannot_occupy_one_location_twice(self):
        user = User.objects.create_user(
            username="concurrent-tech",
            password="StrongPassword!123",
            role=User.Role.TECHNICIAN,
        )
        location = WarehouseLocation.objects.create(code="B3")
        token = Token.objects.create(user=user)
        barrier = Barrier(2)
        original_create = Pallet.objects.create

        def synchronized_create(*args, **kwargs):
            barrier.wait(timeout=10)
            return original_create(*args, **kwargs)

        def load(pallet_number):
            close_old_connections()
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
            response = client.post(
                reverse("pallet-load"),
                {
                    "pallet_number": pallet_number,
                    "barcode": f"BARCODE-{pallet_number}",
                    "product_name": "Concurrent Test",
                    "quantity": 1,
                    "location_code": location.code,
                },
                format="json",
            )
            close_old_connections()
            return response.status_code

        with patch("warehouse.views.Pallet.objects.create", side_effect=synchronized_create):
            with ThreadPoolExecutor(max_workers=2) as executor:
                statuses = list(executor.map(load, ("RACE-ONE", "RACE-TWO")))

        self.assertTrue(all(code in {201, 409} for code in statuses), statuses)
        self.assertLessEqual(statuses.count(201), 1)
        self.assertLessEqual(Pallet.objects.filter(location=location).count(), 1)
