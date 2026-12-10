from unittest.mock import patch

from django.test import SimpleTestCase
from elastic_transport import ApiResponseMeta, HttpHeaders, NodeConfig
from elasticsearch import BadRequestError, NotFoundError
from rest_framework.test import APIClient

from logs.api import build_query
from logs.auth import role_required
from logs.authentication import SessionUser
from logs.views import count_events, validate_content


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


class TxtValidationTests(SimpleTestCase):
    def test_accepts_valid_line(self):
        _, error = validate_content(".txt", "2026-12-04T10:00:00Z 185.220.101.4 failed admin Echec de connexion")

        self.assertIsNone(error)

    def test_rejects_free_text_and_bad_ip(self):
        for text in ("bonjour", "2026-12-04T10:00:00Z 999.1.1.1 failed admin Echec"):
            _, error = validate_content(".txt", text)

            self.assertIsNotNone(error)


class CountEventsTests(SimpleTestCase):
    def test_ignores_header_blank_and_repeated_lines(self):
        self.assertEqual(count_events(".csv", "a,b\n1,2\n1,2\n\n3,4\n"), 2)


class MissingIndexTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=SessionUser("admin", "admin"))

    def error(self, cls, code):
        meta = ApiResponseMeta(code, "1.1", HttpHeaders(), 0.0, NodeConfig("http", "localhost", 9200))
        return cls("erreur", meta, {})

    def test_stats_returns_zero_when_index_is_missing(self):
        with patch("logs.api.es.search", side_effect=self.error(NotFoundError, 404)):
            response = self.client.get("/stats")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_logs"], 0)

    def test_stats_returns_503_when_query_is_rejected(self):
        with patch("logs.api.es.search", side_effect=self.error(BadRequestError, 400)):
            response = self.client.get("/stats")

        self.assertEqual(response.status_code, 503)


class SwaggerTests(SimpleTestCase):
    def test_docs_are_public(self):
        self.assertEqual(APIClient().get("/docs").status_code, 200)

    def test_schema_lists_all_endpoints(self):
        response = APIClient().get("/schema?format=json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()["paths"]),
                         {"/login", "/logout", "/upload", "/logs", "/files", "/stats"})

