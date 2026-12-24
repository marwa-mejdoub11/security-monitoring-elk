"""
Rapport de conformité mensuel (scénario C) : calcul des chiffres, API JSON et export PDF.
Les dates du rapport sont en UTC, comme dans Elasticsearch et MongoDB.
"""
import re
from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from logs import security
from logs.auth import role_required

MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
          "août", "septembre", "octobre", "novembre", "décembre"]
SEVERITIES = ["critical", "high", "medium", "low"]


# --- Calcul du rapport ---------------------------------------------------------

def month_bounds(month):
    """'2026-12' -> (1er décembre, 1er janvier). None si le mois est invalide ou futur."""
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month or ""):
        return None
    year, number = map(int, month.split("-"))
    start = datetime(year, number, 1, tzinfo=timezone.utc)
    if start > datetime.now(timezone.utc):
        return None
    end = datetime(year + number // 12, number % 12 + 1, 1, tzinfo=timezone.utc)
    return start, end


def percent(part, total):
    return round(100 * part / total, 1) if total else 0


def connection_stats(start, end, allowed_countries):
    by_status = {"failed": {"filter": {"term": {"status": "failed"}}},
                 "success": {"filter": {"term": {"status": "success"}}}}
    result = security.es.search(
        index=settings.ES_INDEX, size=0, ignore_unavailable=True,
        query={"range": {"@timestamp": {"gte": start.isoformat(), "lt": end.isoformat()}}},
        aggs={
            **by_status,
            "ips": {"cardinality": {"field": "source_ip"}},
            "countries": {"terms": {"field": "country", "size": 250}, "aggs": by_status},
            "attacks": {"filter": {"term": {"status": "failed"}}, "aggs": {
                "ips": {"terms": {"field": "source_ip", "size": 5}},
                "users": {"terms": {"field": "username", "size": 5}}}},
        })
    aggs = result.get("aggregations")
    if not aggs:  # index absent
        return {"total": 0, "success": 0, "failed": 0, "failure_rate": 0, "unique_ips": 0,
                "top_failed_ips": [], "top_targeted_users": [], "unauthorized_countries": []}

    success, failed = aggs["success"]["doc_count"], aggs["failed"]["doc_count"]
    allowed = {country.lower() for country in allowed_countries}
    return {
        "total": success + failed, "success": success, "failed": failed,
        "failure_rate": percent(failed, success + failed),
        "unique_ips": aggs["ips"]["value"],
        "top_failed_ips": [{"name": b["key"], "failures": b["doc_count"]}
                           for b in aggs["attacks"]["ips"]["buckets"]],
        "top_targeted_users": [{"name": b["key"], "failures": b["doc_count"]}
                               for b in aggs["attacks"]["users"]["buckets"]],
        "unauthorized_countries": [
            {"country": b["key"], "success": b["success"]["doc_count"], "failed": b["failed"]["doc_count"]}
            for b in aggs["countries"]["buckets"]
            if b["key"].lower() not in allowed and b["success"]["doc_count"] + b["failed"]["doc_count"]],
    }


def alert_stats(start, end):
    alerts = list(security.db.triggered_alerts.find(
        {"triggered_at": {"$gte": start, "$lt": end}},
        {"severity": 1, "status": 1, "triggered_at": 1, "acknowledged_at": 1, "resolved_at": 1}))
    durations = [(a["resolved_at"] - a["triggered_at"]).total_seconds() / 60
                 for a in alerts if a["status"] == "resolved" and a.get("resolved_at")]
    handled = [a for a in alerts if a.get("acknowledged_at") or a.get("resolved_at")]
    urgent = [a for a in alerts if a["severity"] in ("critical", "high")]
    return {
        "total": len(alerts),
        "by_severity": {s: sum(a["severity"] == s for a in alerts) for s in SEVERITIES},
        "handled": len(handled), "resolved": len(durations),
        "urgent_pending": sum(a not in handled for a in urgent),
        "mean_resolution_minutes": round(sum(durations) / len(durations)) if durations else None,
    }


def build_report(month):
    start, end = month_bounds(month)
    policy = security.get_policy()
    connections = connection_stats(start, end, policy["allowed_countries"])
    alerts = alert_stats(start, end)
    blocks = [{
        "ip": doc["ip"], "reason": doc["reason"], "blocked_by": doc["blocked_by"],
        "blocked_at": doc["blocked_at"].isoformat(),
        "unblocked_by": doc.get("unblocked_by"),
    } for doc in security.blocks_between(start, end)]
    foreign_success = sum(c["success"] for c in connections["unauthorized_countries"])
    now = datetime.now(timezone.utc)
    return {
        "month": month, "label": f"{MONTHS[start.month - 1]} {start.year}",
        "complete": end <= now, "generated_at": now.isoformat(),
        "connections": connections, "alerts": alerts, "blocks": blocks,
        "policy": {k: policy[k] for k in ("max_failures", "window_minutes", "block_minutes", "allowed_countries")},
        "controls": [
            {"name": "Des connexions ont été enregistrées pendant le mois", "ok": connections["total"] > 0,
             "detail": f"{connections['total']} tentative(s)"},
            {"name": "Aucune connexion réussie depuis un pays non autorisé", "ok": foreign_success == 0,
             "detail": f"{foreign_success} connexion(s) réussie(s)"},
            {"name": "Toutes les alertes critiques et élevées sont prises en charge",
             "ok": alerts["urgent_pending"] == 0, "detail": f"{alerts['urgent_pending']} alerte(s) en attente"},
        ],
    }


# --- Export PDF ----------------------------------------------------------------

def pdf_text(value):
    """Texte sûr pour le PDF : balises échappées, caractères hors police remplacés"""
    return escape(str(value).encode("cp1252", "replace").decode("cp1252"))


def pdf_date(value):
    return datetime.fromisoformat(value).strftime("%d/%m/%Y %H:%M")


def render_pdf(report, username):
    styles = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=styles["Title"], alignment=0, fontSize=20, leading=25,
                           spaceAfter=2, textColor=colors.HexColor("#17233c"))
    heading = ParagraphStyle("h", parent=styles["Heading2"], fontSize=13, spaceBefore=12, spaceAfter=6,
                             textColor=colors.HexColor("#17233c"))
    body = ParagraphStyle("b", parent=styles["BodyText"], fontSize=10, leading=14)
    cell = ParagraphStyle("c", parent=body, fontSize=9, leading=12)
    head = ParagraphStyle("ch", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    width = A4[0] - 4 * cm

    def table(headers, rows, ratios):
        data = [[Paragraph(pdf_text(h), head) for h in headers]]
        data += [[Paragraph(pdf_text(v), cell) for v in row] for row in rows]
        result = Table(data, colWidths=[width * ratio for ratio in ratios], repeatRows=1)
        result.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17233c")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f6fa")]),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9dfe9")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        return result

    def section(name, headers, rows, ratios, empty):
        content = table(headers, rows, ratios) if rows else Paragraph(pdf_text(empty), body)
        block = [Paragraph(pdf_text(name), heading), content]
        # Les tableaux courts restent entiers, les longs continuent sur la page suivante
        return [KeepTogether(block)] if len(rows) <= 12 else block

    connections, alerts, policy = report["connections"], report["alerts"], report["policy"]
    mean = alerts["mean_resolution_minutes"]
    story = [
        Paragraph(pdf_text(f"Rapport de conformité - {report['label']}"), title),
        Paragraph(pdf_text(f"Sentinel Security Monitoring. Généré le {pdf_date(report['generated_at'])} UTC "
                           f"par {username}."), body),
    ]
    if not report["complete"]:
        story.append(Paragraph("<b>Mois en cours : chiffres provisoires.</b>", body))
    story += section("Contrôles", ["Contrôle", "Résultat", "Détail"],
                     [[c["name"], "Conforme" if c["ok"] else "Non conforme", c["detail"]] for c in report["controls"]],
                     [0.52, 0.2, 0.28], "")
    story += section("Connexions", ["Indicateur", "Valeur"], [
        ["Tentatives de connexion", connections["total"]], ["Réussies", connections["success"]],
        ["Échouées", connections["failed"]], ["Taux d'échec", f"{connections['failure_rate']} %"],
        ["Adresses IP différentes", connections["unique_ips"]]], [0.6, 0.4], "")
    story += section("Pays non autorisés", ["Pays", "Réussies", "Échouées"],
                     [[c["country"], c["success"], c["failed"]] for c in connections["unauthorized_countries"]],
                     [0.5, 0.25, 0.25], "Aucune connexion depuis un pays non autorisé.")
    story += section("IP avec le plus d'échecs", ["Adresse IP", "Échecs"],
                     [[i["name"], i["failures"]] for i in connections["top_failed_ips"]],
                     [0.6, 0.4], "Aucun échec de connexion.")
    story += section("Comptes les plus visés", ["Utilisateur", "Échecs"],
                     [[u["name"], u["failures"]] for u in connections["top_targeted_users"]],
                     [0.6, 0.4], "Aucun échec de connexion.")
    story += section("Alertes de sécurité", ["Indicateur", "Valeur"], [
        ["Alertes déclenchées", alerts["total"]],
        *[[f"Dont {name}", alerts["by_severity"][key]] for key, name in
          zip(SEVERITIES, ["critiques", "élevées", "moyennes", "faibles"])],
        ["Prises en charge", alerts["handled"]], ["Résolues", alerts["resolved"]],
        ["Délai moyen de résolution", f"{mean} min" if mean is not None else "Aucune alerte résolue"],
    ], [0.6, 0.4], "")
    story += section(f"IP bloquées ({len(report['blocks'])})", ["Adresse IP", "Raison", "Bloquée le", "Par", "Débloquée par"],
                     [[b["ip"], b["reason"], pdf_date(b["blocked_at"]), b["blocked_by"], b["unblocked_by"] or "-"]
                      for b in report["blocks"]], [0.2, 0.33, 0.19, 0.13, 0.15], "Aucune IP bloquée ce mois-ci.")
    story += [Spacer(1, 10), Paragraph(pdf_text(
        f"Politique appliquée au moment du rapport : blocage de {policy['block_minutes']} minutes après "
        f"{policy['max_failures']} échecs en {policy['window_minutes']} minutes. Pays autorisés : "
        f"{', '.join(policy['allowed_countries'])}."), body)]

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#66738a"))
        canvas.drawString(2 * cm, 1.2 * cm, f"Rapport de conformité - {report['label']}")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {doc.page}")

    output = BytesIO()
    SimpleDocTemplate(output, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                      bottomMargin=2 * cm, title=f"Rapport de conformité - {report['label']}",
                      author="Sentinel Security Monitoring").build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


# --- API -----------------------------------------------------------------------

def requested_month(request):
    month = request.GET.get("month") or datetime.now(timezone.utc).strftime("%Y-%m")
    return month if month_bounds(month) else None


INVALID_MONTH = {"error": "Mois invalide ou futur. Format attendu : AAAA-MM."}
MONTH_PARAMETER = OpenApiParameter("month", str, description="Mois au format AAAA-MM (mois en cours par défaut)")


@extend_schema(tags=["Rapports"], summary="Rapport de conformité mensuel", parameters=[MONTH_PARAMETER],
               responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def monthly_report(request):
    month = requested_month(request)
    return Response(build_report(month)) if month else Response(INVALID_MONTH, status=400)


@extend_schema(tags=["Rapports"], summary="Rapport de conformité mensuel en PDF", parameters=[MONTH_PARAMETER],
               responses={(200, "application/pdf"): OpenApiTypes.BINARY})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def monthly_report_pdf(request):
    month = requested_month(request)
    if not month:
        return Response(INVALID_MONTH, status=400)
    response = HttpResponse(render_pdf(build_report(month), request.user.username), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="rapport-conformite-{month}.pdf"'
    return response
