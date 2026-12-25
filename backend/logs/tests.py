import json
from datetime import datetime, timedelta, timezone
from unittest import addModuleCleanup
from unittest.mock import MagicMock, patch

from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.test import SimpleTestCase, override_settings
from elastic_transport import ApiResponseMeta, HttpHeaders, NodeConfig
from elasticsearch import BadRequestError, NotFoundError
from rest_framework.test import APIClient

from logs import alert_worker, anomaly, detection, notifications, reports, security, streaming_worker
from logs.api import LOCAL_TZ, activity_bounds, build_query, build_sort, csv_cell
from logs.auth import role_required
from logs.authentication import SessionUser
from logs.consumers import LiveLogsConsumer
from logs.views import LOG_COLUMNS, parse_content


def setUpModule():
    # Le middleware interroge Redis à chaque requête : aucune IP bloquée par défaut
    patcher = patch("logs.middleware.is_blocked", return_value=False)
    patcher.start()
    addModuleCleanup(patcher.stop)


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

        response = self.client.post("/api/upload", {}, format="multipart")

        self.assertEqual(response.status_code, 403)

    def test_upload_accepts_analyste_role_before_validation(self):
        self.client.force_authenticate(user=SessionUser("analyste", "analyste"))

        response = self.client.post("/api/upload", {}, format="multipart")

        self.assertEqual(response.status_code, 400)


class TxtValidationTests(SimpleTestCase):
    def test_accepts_valid_line(self):
        _, _, error = parse_content(".txt", "2026-12-04T10:00:00Z 185.220.101.4 failed admin Echec de connexion")

        self.assertIsNone(error)

    def test_rejects_free_text_and_bad_ip(self):
        for text in ("bonjour", "2026-12-04T10:00:00Z 999.1.1.1 failed admin Echec"):
            _, _, error = parse_content(".txt", text)

            self.assertIsNotNone(error)


class CsvValidationTests(SimpleTestCase):
    ROW = "2026-12-04T10:00:00Z,203.0.113.4,failed"

    def parse(self, *rows, header="@timestamp,source_ip,status"):
        return parse_content(".csv", "\n".join([header, *rows]) + "\n")

    def test_ignores_blank_and_repeated_lines(self):
        _, total, error = self.parse(self.ROW, self.ROW, "", self.ROW.replace("failed", "success"))
        self.assertEqual((total, error), (2, None))

    def test_columns_are_reordered_for_logstash(self):
        for delimiter in (",", ";"):
            lines, _, error = self.parse(delimiter.join(["203.0.113.4", "failed", "2026-12-04T10:00:00Z"]),
                                         header=delimiter.join(["source_ip", "status", "@timestamp"]))
            self.assertIsNone(error)
            self.assertEqual(lines[0], ",".join(LOG_COLUMNS))
            self.assertEqual(lines[1], "2026-12-04T10:00:00Z,,,,203.0.113.4,failed,,,,")

    def test_error_gives_line_number(self):
        for bad in ("hier,203.0.113.4,failed", "2026-12-04T10:00:00Z,999.1.1.1,failed",
                    "2026-12-04T10:00:00Z,203.0.113.4,peut-etre", "2026-12-04T10:00:00Z,203.0.113.4"):
            self.assertIn("Ligne 3", self.parse(self.ROW, bad)[2])

    def test_rejects_missing_and_unknown_columns(self):
        self.assertIn("status", self.parse("x,y", header="@timestamp,source_ip")[2])
        self.assertIn("service", self.parse(self.ROW + ",x", header="@timestamp,source_ip,status,service")[2])


class JsonValidationTests(SimpleTestCase):
    EVENT = {"@timestamp": "2026-12-04T10:00:00Z", "source_ip": "203.0.113.4", "status": "failed"}

    def test_accepts_lines_and_array(self):
        line = json.dumps(self.EVENT)
        for text in (line + "\n" + line.replace("failed", "success"),
                     json.dumps([self.EVENT, {**self.EVENT, "status": "success"}], indent=2)):
            lines, total, error = parse_content(".json", text)
            self.assertEqual((len(lines), total, error), (2, 2, None))

    def test_checks_every_line(self):
        self.assertIn("Ligne 2", parse_content(".json", json.dumps(self.EVENT) + "\n{casse")[2])
        self.assertIn("Ligne 2", parse_content(".json", json.dumps(self.EVENT) + '\n{"status": "failed"}')[2])


class SortAndExportTests(SimpleTestCase):
    def test_sort(self):
        self.assertEqual(build_sort({}), ([{"@timestamp": "desc"}], None))
        self.assertIn("_script", build_sort({"sort": "severity", "order": "asc"})[0][0])
        self.assertIsNotNone(build_sort({"sort": "password"})[1])

    def test_formula_is_neutralised(self):
        self.assertEqual(csv_cell("=1+1"), "'=1+1")
        self.assertEqual(csv_cell("admin"), "admin")

    def test_export_can_be_imported_again(self):
        client = APIClient()
        client.force_authenticate(user=SessionUser("lecteur", "lecteur"))
        source = {**JsonValidationTests.EVENT, "username": "zoé", "message": "Échec; mot de passe"}
        with patch("logs.api.es.search", return_value={"hits": {"hits": [{"_source": source}]}}):
            response = client.get("/api/logs/export")
        lines, total, error = parse_content(".csv", response.content.decode("utf-8-sig"))
        self.assertEqual((total, error), (1, None))
        self.assertIn("Échec; mot de passe", lines[1])


class MissingIndexTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=SessionUser("admin", "admin"))

    def error(self, cls, code):
        meta = ApiResponseMeta(code, "1.1", HttpHeaders(), 0.0, NodeConfig("http", "localhost", 9200))
        return cls("erreur", meta, {})

    def test_stats_returns_zero_when_index_is_missing(self):
        with patch("logs.api.es.search", side_effect=self.error(NotFoundError, 404)), patch("logs.api.db") as db:
            db.uploaded_files.count_documents.return_value = 0
            response = self.client.get("/api/stats")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_logs"], 0)

    def test_stats_returns_503_when_query_is_rejected(self):
        with patch("logs.api.es.search", side_effect=self.error(BadRequestError, 400)):
            response = self.client.get("/api/stats")

        self.assertEqual(response.status_code, 503)


class SwaggerTests(SimpleTestCase):
    def test_docs_are_public(self):
        self.assertEqual(APIClient().get("/api/docs").status_code, 200)

    def test_schema_lists_all_endpoints(self):
        response = APIClient().get("/api/schema?format=json")

        self.assertEqual(response.status_code, 200)
        expected = {"/api/login", "/api/logout", "/api/upload", "/api/logs", "/api/logs/export", "/api/logs/{log_id}", "/api/search/history", "/api/files", "/api/stats", "/api/users", "/api/users/{username}",
                    "/api/alerts/rules", "/api/alerts/triggered", "/api/metrics/live", "/api/security/blocked", "/api/security/policy", "/api/reports/monthly", "/api/reports/monthly/pdf", "/api/ml/detection", "/api/ml/settings"}
        self.assertLessEqual(expected, set(response.json()["paths"]))


class AlertCooldownTests(SimpleTestCase):
    """Régression : la règle ne se déclenchait plus après la première alerte"""

    def rule(self, minutes_ago):
        return {"_id": "r1", "name": "Force brute", "severity": "high", "query": {"match_all": {}},
                "condition": {"type": "threshold", "operator": ">", "value": 5},
                "notifications": [], "cooldown_minutes": 15,
                "last_triggered": datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)}

    def evaluate(self, minutes_ago):
        es = MagicMock()
        es.count.return_value = {"count": 10}
        es.search.return_value = {"hits": {"hits": []}}
        with patch("logs.alert_worker.es", es), patch("logs.alert_worker.db", MagicMock()):
            return alert_worker.evaluate_rule(self.rule(minutes_ago))

    def test_waits_during_cooldown(self):
        self.assertFalse(self.evaluate(5))

    def test_triggers_again_after_cooldown(self):
        self.assertTrue(self.evaluate(20))

    def test_mongodb_dates_are_timezone_aware(self):
        self.assertTrue(alert_worker.db.codec_options.tz_aware)


class EmailTests(SimpleTestCase):
    @override_settings(EMAIL_HOST="smtp.test", EMAIL_PORT=2525, EMAIL_USE_TLS=True, EMAIL_HOST_USER="u",
                       EMAIL_HOST_PASSWORD="p", EMAIL_FROM="soc@test")
    def test_uses_smtp_settings(self):
        with patch("logs.notifications.smtplib.SMTP") as smtp:
            result = notifications.test_notification("email", {"to_emails": ["a@test"]})
        self.assertTrue(result["success"])
        smtp.assert_called_once_with("smtp.test", 2525, timeout=10)
        smtp.return_value.__enter__.return_value.login.assert_called_once_with("u", "p")


@override_settings(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
class LiveLogsTests(SimpleTestCase):
    def setUp(self):
        for target, value in (("is_blocked", False), ("r.expire", True)):
            patcher = patch(f"logs.consumers.{target}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def session(self, role):
        return patch("logs.consumers.r.get", return_value=json.dumps({"username": role, "role": role}))

    async def open(self, token="t"):
        ws = WebsocketCommunicator(LiveLogsConsumer.as_asgi(), "/ws/live-logs/")
        await ws.connect()
        await ws.send_json_to({"action": "auth", "token": token})
        return ws

    async def test_rejects_invalid_token_and_reader_role(self):
        for mock in (patch("logs.consumers.r.get", return_value=None), self.session("lecteur")):
            with mock:
                ws = await self.open()
                self.assertEqual((await ws.receive_output())["code"], 4401)

    async def test_new_logs_are_pushed_and_filtered(self):
        with self.session("admin"):
            ws = await self.open()
            self.assertEqual((await ws.receive_json_from())["type"], "connection")
            await ws.send_json_to({"action": "set_filters", "filters": {"status": "failed"}})
            await ws.receive_json_from()
            await get_channel_layer().group_send("live_logs", {
                "type": "new_logs", "logs": [{"id": "1", "status": "failed"}, {"id": "2", "status": "success"}]})
            message = await ws.receive_json_from()
            self.assertEqual([log["id"] for log in message["logs"]], ["1"])
            await ws.disconnect()

    async def test_stream_closes_when_account_is_removed(self):
        with self.session("analyste"):
            ws = await self.open()
            await ws.receive_json_from()
            with patch("logs.consumers.r.expire", return_value=False):
                await get_channel_layer().group_send("live_logs", {"type": "new_logs", "logs": [{"id": "1"}]})
                self.assertEqual((await ws.receive_output())["code"], 4401)

    def test_worker_broadcasts_every_new_document(self):
        hits = [{"_id": str(i), "_source": {"status": "failed"}, "sort": [i]} for i in range(250)]
        es = MagicMock()
        es.search.side_effect = [{"hits": {"hits": hits[:200]}}, {"hits": {"hits": hits[200:]}}]
        with patch("logs.streaming_worker.es_client", es), patch("logs.streaming_worker.broadcast") as send:
            self.assertEqual(streaming_worker.push_new_logs(-1), 249)
        self.assertEqual(sum(len(call.args[1]["logs"]) for call in send.call_args_list), 250)


class BruteForceTests(SimpleTestCase):
    MINUTE = 60_000

    def test_counts_failures_in_sliding_window(self):
        close = [(i * self.MINUTE, f"e{i}") for i in range(5)]
        spread = [(i * 10 * self.MINUTE, f"e{i}") for i in range(5)]
        self.assertEqual(security.max_failures_in_window(close, 15), 5)
        self.assertEqual(security.max_failures_in_window(spread, 15), 2)

    def test_event_imported_twice_counts_once(self):
        events = [(i, f"e{i}") for i in range(3)]
        self.assertEqual(security.max_failures_in_window(events * 2, 15), 3)

    def run_check(self, ip, failures):
        logs = [{"source_ip": ip, "status": "failed"}]
        with patch("logs.security.is_blocked", return_value=False), \
             patch("logs.security.failures_of", return_value=[(i, f"e{i}") for i in range(failures)]), \
             patch("logs.security.raise_alert") as alert, patch("logs.security.block_ip") as block:
            security.check_brute_force(logs, security.DEFAULT_POLICY)
        return block.called, alert.called

    def test_blocks_at_five_failures_not_four(self):
        self.assertEqual(self.run_check("203.0.113.9", 4), (False, False))
        self.assertEqual(self.run_check("203.0.113.9", 5), (True, True))

    def test_docker_address_is_never_blocked(self):
        self.assertEqual(self.run_check("172.18.0.5", 50), (False, True))


class CountryTests(SimpleTestCase):
    def severities(self, *logs):
        with patch("logs.security.raise_alert") as alert:
            security.check_countries([{"country": c, "status": s} for c, s in logs], security.DEFAULT_POLICY)
        return {call.args[0]: call.args[2] for call in alert.call_args_list}

    def test_only_unauthorized_countries_raise_alerts(self):
        result = self.severities(("Tunisia", "success"), ("france", "failed"), ("Russia", "success"),
                                 ("Singapore", "failed"), ("", "success"))
        self.assertEqual(result, {"country:russia": "critical", "country:singapore": "medium"})


class BlockedIPMiddlewareTests(SimpleTestCase):
    def test_blocked_ip_gets_403(self):
        with patch("logs.middleware.is_blocked", side_effect=lambda ip: ip.strip() == "203.0.113.9"):
            blocked = APIClient().get("/api/docs", HTTP_X_FORWARDED_FOR="203.0.113.9")
            allowed = APIClient().get("/api/docs")
        self.assertEqual((blocked.status_code, allowed.status_code), (403, 200))

    def test_reader_cannot_unblock(self):
        client = APIClient()
        client.force_authenticate(user=SessionUser("lecteur", "lecteur"))
        self.assertEqual(client.delete("/api/security/blocked/203.0.113.9").status_code, 403)
        self.assertEqual(client.put("/api/security/policy", {}, format="json").status_code, 403)


class MonthlyReportTests(SimpleTestCase):
    def build(self, alerts=(), foreign_success=0):
        counts = lambda ok, ko: {"success": {"doc_count": ok}, "failed": {"doc_count": ko}}
        es, db = MagicMock(), MagicMock()
        es.search.return_value = {"aggregations": {
            **counts(6, 2), "ips": {"value": 3},
            "countries": {"buckets": [{"key": "Tunisia", **counts(6 - foreign_success, 0)},
                                      {"key": "Russia", **counts(foreign_success, 2)}]},
            "attacks": {"ips": {"buckets": [{"key": "203.0.113.9", "doc_count": 2}]},
                        "users": {"buckets": [{"key": "<b>admin", "doc_count": 2}]}}}}
        db.triggered_alerts.find.return_value = list(alerts)
        blocks = [{"ip": "203.0.113.9", "reason": "6 échecs", "blocked_by": "système",
                   "blocked_at": datetime(2026, 11, 5, tzinfo=timezone.utc)}]
        with patch("logs.security.es", es), patch("logs.security.db", db), \
             patch("logs.security.get_policy", return_value=security.DEFAULT_POLICY), \
             patch("logs.security.blocks_between", return_value=blocks):
            return reports.build_report("2026-11")

    def alert(self, severity, resolved_after=None):
        start = datetime(2026, 11, 5, tzinfo=timezone.utc)
        return {"severity": severity, "status": "resolved" if resolved_after else "active", "triggered_at": start,
                "resolved_at": start + timedelta(minutes=resolved_after) if resolved_after else None}

    def test_month_bounds(self):
        start, end = reports.month_bounds("2025-12")
        self.assertEqual((start.isoformat()[:10], end.isoformat()[:10]), ("2025-12-01", "2026-01-01"))
        for invalid in ("2026-13", "2026-1", "abc", "", None, "2099-01"):
            self.assertIsNone(reports.month_bounds(invalid))

    def test_figures_and_controls(self):
        report = self.build([self.alert("critical", 30), self.alert("high", 90), self.alert("low")])
        self.assertEqual(report["connections"]["failure_rate"], 25.0)
        self.assertEqual(report["connections"]["unauthorized_countries"],
                         [{"country": "Russia", "success": 0, "failed": 2}])
        self.assertEqual(report["alerts"]["mean_resolution_minutes"], 60)
        self.assertEqual([control["ok"] for control in report["controls"]], [True, True, True])

    def test_controls_fail(self):
        report = self.build([self.alert("critical")], foreign_success=1)
        self.assertEqual([control["ok"] for control in report["controls"]], [True, False, False])

    def test_pdf_and_invalid_month(self):
        client = APIClient()
        client.force_authenticate(user=SessionUser("lecteur", "lecteur"))
        with patch("logs.reports.build_report", return_value=self.build()):
            pdf = client.get("/api/reports/monthly/pdf?month=2026-11")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertEqual(client.get("/api/reports/monthly?month=2099-01").status_code, 400)
        self.assertEqual(APIClient().get("/api/reports/monthly").status_code, 401)


class DashboardTests(SimpleTestCase):
    def test_activity_bounds_use_local_time(self):
        now = datetime(2026, 12, 25, 0, 30, tzinfo=LOCAL_TZ)
        first, last = activity_bounds("7d", now)
        self.assertEqual((first.isoformat()[:10], last.isoformat()[:10]), ("2026-12-19", "2026-12-25"))
        first, last = activity_bounds("24h", now)
        self.assertEqual((first.isoformat()[:13], last.isoformat()[:13]), ("2026-12-24T01", "2026-12-25T00"))

    def test_rejects_unknown_period(self):
        client = APIClient()
        client.force_authenticate(user=SessionUser("lecteur", "lecteur"))
        self.assertEqual(client.get("/api/stats?period=1y").status_code, 400)


class ProductionSettingsTests(SimpleTestCase):
    def test_swagger_files_are_served_without_debug(self):
        response = APIClient().get("/static/drf_spectacular_sidecar/swagger-ui-dist/swagger-ui.css")
        self.assertEqual(response.status_code, 200)


class RolePermissionTests(SimpleTestCase):
    """L'admin fixe les règles et gère les comptes, l'analyste travaille avec"""

    def status(self, role, method, path):
        client = APIClient()
        client.force_authenticate(user=SessionUser(role, role))
        return getattr(client, method)(path, {}, format="json").status_code

    def test_admin_only_actions(self):
        for role in ("analyste", "lecteur"):
            for method, path in (("get", "/api/users"), ("post", "/api/users"), ("patch", "/api/users/admin"),
                                 ("delete", "/api/users/admin"), ("post", "/api/alerts/rules"),
                                 ("put", "/api/alerts/rules/x/update"), ("delete", "/api/alerts/rules/x/delete"),
                                 ("put", "/api/security/policy"), ("put", "/api/ml/settings")):
                self.assertEqual(self.status(role, method, path), 403, f"{role} {method} {path}")

    def test_analyst_can_handle_alerts_and_block(self):
        # 400 : la requête est autorisée, mais les données envoyées sont vides
        self.assertEqual(self.status("analyste", "post", "/api/alerts/triggered/x/resolve"), 400)
        self.assertEqual(self.status("analyste", "post", "/api/security/blocked"), 400)


class UsersTests(SimpleTestCase):
    def setUp(self):
        for target in ("logs.users_api.db", "logs.users_api.close_sessions"):
            patcher = patch(target)
            mock = patcher.start()
            self.addCleanup(patcher.stop)
            if target.endswith("db"):
                self.db = mock
            else:
                self.close_sessions = mock
        self.client = APIClient()
        self.client.force_authenticate(user=SessionUser("admin", "admin"))

    def create(self, **data):
        self.db.users.find_one.return_value = None
        return self.client.post("/api/users", {"username": "sami", "role": "analyste",
                                               "password": "Soleil-Vert-42", **data}, format="json")

    def test_create(self):
        self.assertEqual(self.create().status_code, 201)
        self.assertNotIn("Soleil", self.db.users.insert_one.call_args.args[0]["password"])

    def test_rejects_bad_data(self):
        for data in ({"username": "a"}, {"username": "sami/x"}, {"role": "root"}, {"password": "1234"},
                     {"password": "12345678901"}, {"password": "sami-2026-x"}, {"password": None}):
            self.assertEqual(self.create(**data).status_code, 400, data)

    def test_admin_cannot_remove_himself(self):
        self.assertEqual(self.client.delete("/api/users/admin").status_code, 400)
        self.assertEqual(self.client.patch("/api/users/admin", {"role": "lecteur"}, format="json").status_code, 400)

    def test_role_change_closes_sessions(self):
        response = self.client.patch("/api/users/sami", {"role": "lecteur"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.close_sessions.assert_called_once_with("sami", except_token=None)


class AnomalyMeasureTests(SimpleTestCase):
    START = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)

    def event(self, minutes, username="ines", success=False, country="Tunisia"):
        return {"ts": self.START + timedelta(minutes=minutes), "ip": "198.18.0.1", "username": username,
                "success": success, "country": country}

    def test_slow_attack_is_invisible_to_the_rule_but_measured(self):
        measures = anomaly.measure([self.event(20 * i) for i in range(12)], {"ines": {"Tunisia"}})
        self.assertEqual((measures["failures_15min"], measures["attempts"]), (1, 12))
        self.assertGreater(measures["regularity"], 0.95)

    def test_habits(self):
        known = anomaly.habits([self.event(i, success=True) for i in range(2)] + [self.event(3, "karim", True)])
        self.assertEqual(dict(known), {"ines": {"Tunisia"}})
        measures = anomaly.measure([self.event(0, country="Brazil"), self.event(1, "root")], known)
        self.assertEqual((measures["new_country"], measures["unknown_accounts"]), (1.0, 0.5))

    def test_no_history_means_no_unknown_account(self):
        self.assertEqual(anomaly.measure([self.event(0)], {})["unknown_accounts"], 0)


class AnomalyModelTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.detector, cls.results = anomaly.train_and_evaluate(test_seeds=(501,))

    def test_finds_more_attacks_than_the_rule_with_few_false_alarms(self):
        model, rule = self.results["model"], self.results["rule"]
        self.assertGreater(model["recall"], rule["recall"] + 20)
        self.assertLess(model["false_alarms"] / model["normal"], 0.03)

    def test_explains_password_spraying(self):
        spraying = {"attempts": 15, "failure_rate": 1, "failures_15min": 2, "accounts": 15, "unknown_accounts": 0.1,
                    "new_country": 1, "night": 0, "regularity": 0.7}
        usual = {"attempts": 2, "failure_rate": 0, "failures_15min": 0, "accounts": 1, "unknown_accounts": 0,
                 "new_country": 0, "night": 0, "regularity": 0}
        high, low = self.detector.scores([anomaly.vector(spraying), anomaly.vector(usual)])
        self.assertGreater(high, self.results["threshold"])
        self.assertLess(low, 30)
        self.assertTrue(any(reason.startswith("comptes visés : 15") for reason in self.detector.explain(spraying)))


class DetectionAlertTests(SimpleTestCase):
    def alerts(self, blocked=False, already=None):
        result = {"ip": "198.18.0.1", "score": 90, "reasons": ["comptes visés : 15 (habituel : 1)"],
                  "last_seen": datetime.now(timezone.utc)}
        db = MagicMock()
        db.triggered_alerts.find_one.return_value = already
        with patch("logs.security.db", db), patch("logs.security.is_blocked", return_value=blocked), \
             patch("logs.security.raise_alert") as raise_alert, patch("logs.security.block_ip") as block:
            detection.raise_alerts([result], 60, datetime.now(timezone.utc))
        block.assert_not_called()  # le modèle alerte, il ne bloque jamais
        return raise_alert.call_count

    def test_one_alert_per_ip(self):
        self.assertEqual((self.alerts(), self.alerts(blocked=True), self.alerts(already={"_id": 1})), (1, 0, 0))
