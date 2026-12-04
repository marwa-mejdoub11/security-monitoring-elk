from django.test import SimpleTestCase
from rest_framework.test import APIClient

from logs.api import build_query
from logs.auth import role_required
from logs.authentication import SessionUser


class RoleRequiredTests(SimpleTestCase):
    def test_permission_accepts_authorized_role(self):
        permission = role_required("admin", "analyste")()
        request = type("Request", (), {
            "user": SessionUser("admin", "admin"),
        })()

        self.assertTrue(permission.has_permission(request, None))

    def test_permission_rejects_unauthorized_role(self):
        permission = role_required("admin")()
        request = type("Request", (), {
            "user": SessionUser("lecteur", "lecteur"),
        })()

        self.assertFalse(permission.has_permission(request, None))


class QueryTests(SimpleTestCase):
    def test_build_query_accepts_filters_and_pagination_params(self):
        params = {
            "q": "login",
            "status": "failed",
            "ip": "192.168.1.0/24",
            "date_from": "2026-12-01T00:00:00Z",
        }

        query, filters, error = build_query(params)

        self.assertIsNone(error)
        self.assertIn("bool", query)
        self.assertEqual(filters["status"], "failed")
        self.assertEqual(filters["ip"], "192.168.1.0/24")

    def test_build_query_rejects_invalid_ip(self):
        _, _, error = build_query({"ip": "not-an-ip"})

        self.assertEqual(error, "Adresse IP invalide.")


class EndpointProtectionTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_upload_requires_admin_or_analyste_role(self):
        self.client.force_authenticate(user=SessionUser("lecteur", "lecteur"))

        response = self.client.post("/upload", {}, format="multipart")

        self.assertEqual(response.status_code, 403)

    def test_upload_accepts_analyste_role_before_validation(self):
        self.client.force_authenticate(user=SessionUser("analyste", "analyste"))

        response = self.client.post("/upload", {}, format="multipart")

        self.assertEqual(response.status_code, 400)
