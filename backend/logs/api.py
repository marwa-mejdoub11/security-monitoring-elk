import csv
import difflib
import hashlib
import ipaddress
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from elasticsearch import ApiError, Elasticsearch, NotFoundError, TransportError
from pymongo import MongoClient
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from logs import schema
from logs.authentication import r
from logs.auth import role_required
from logs.views import LOG_COLUMNS

es = Elasticsearch(settings.ES_URL)
db = MongoClient(settings.MONGO_URI)[settings.MONGO_DB]

MAX_SIZE = 100
MAX_EXPORT = 10_000
SORT_FIELDS = ["@timestamp", "status", "severity", "username", "source_ip", "country"]
SEVERITY_LEVELS = ["low", "medium", "high", "critical"]
FILE_SORT_FIELDS = ["upload_date", "filename", "file_type", "file_size", "total_logs", "status"]
EXACT_FILTERS = ["status", "severity", "country", "username", "event_type", "attack_type"]


def es_error():
    return Response({"error": "Elasticsearch est indisponible ou a rejeté la requête."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE)


def match_values(value, known):
    needle = value.lower()
    by_lower = {k.lower(): k for k in known}
    found = {orig for low, orig in by_lower.items() if needle in low}
    if not found:
        close = difflib.get_close_matches(needle, list(by_lower), n=3, cutoff=0.6)
        found = {by_lower[c] for c in close}
    return sorted(found)


def distinct_values(params):
    wanted = [f for f in EXACT_FILTERS if params.get(f, "").strip()]
    if not wanted:
        return {}
    try:
        res = es.search(index=settings.ES_INDEX, size=0, aggs={
            f: {"terms": {"field": f, "size": 500}} for f in wanted})
    except (NotFoundError, ApiError, TransportError):
        return {}
    return {f: [b["key"] for b in res["aggregations"][f]["buckets"]] for f in wanted}


def build_query(params, known=None):
    """Construit la requête Elasticsearch. Retourne (query, filtres, erreur)."""
    must, filters = [], {}

    q = params.get("q", "").strip()
    if q:
        must.append({"multi_match": {
            "query": q,
            "fields": ["message", "username", "event_type", "attack_type"],  # REMOVED "country" from here
            "lenient": True,
            "operator": "or",
            "fuzziness": "AUTO",  # Fuzzy matching avec auto-détection
            "prefix_length": 0,  # Tolérance aux fautes de frappe
        }})
        filters["q"] = q

    ip = params.get("ip", "").strip()
    if ip:
        try:
            ipaddress.ip_network(ip, strict=False)  # accepte une IP ou un CIDR
        except ValueError:
            return None, None, "Adresse IP invalide."
        must.append({"term": {"source_ip": ip}})
        filters["ip"] = ip

    for field in EXACT_FILTERS:
        value = params.get(field, "").strip()
        if value:
            candidates = match_values(value, known[field]) if known and field in known else []
            if candidates:
                # Pour le champ "country", faire un filtre EXACT (terms) - sans conversion uppercase
                must.append({"terms": {field: candidates}})
            else:
                # Si pas de match exact, chercher avec fuzzy match
                must.append({"match": {
                    field: {
                        "query": value,
                        "fuzziness": "AUTO",
                        "operator": "or"
                    }
                }})
            filters[field] = value

    date_range = {}
    for key, op in (("date_from", "gte"), ("date_to", "lte")):
        value = params.get(key, "").strip()
        if value:
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None, None, f"Date invalide pour {key} (format ISO 8601)."
            date_range[op] = value
            filters[key] = value
    if date_range:
        must.append({"range": {"@timestamp": date_range}})

    query = {"bool": {"must": must}} if must else {"match_all": {}}
    return query, filters, None


def build_sort(params):
    """Tri demandé (?sort=...&order=asc|desc). Retourne (tri, erreur)."""
    field, order = params.get("sort", "@timestamp"), params.get("order", "desc")
    if field not in SORT_FIELDS or order not in ("asc", "desc"):
        return None, "Tri invalide."
    if field == "@timestamp":
        return [{"@timestamp": order}], None
    if field == "severity":
        # Ordre de gravité (low < medium < high < critical) et non ordre alphabétique
        main = {"_script": {"type": "number", "order": order, "script": {
            "source": "doc['severity'].size() == 0 ? -1 : params.levels.indexOf(doc['severity'].value)",
            "params": {"levels": SEVERITY_LEVELS}}}}
    else:
        main = {field: {"order": order, "missing": "_last"}}
    return [main, {"@timestamp": "desc"}], None


@extend_schema(tags=["Logs"], summary="Rechercher des logs", parameters=schema.SEARCH_PARAMETERS,
               responses={200: schema.SearchResponse, 400: schema.Error, 401: schema.Error, 503: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def search_logs(request):
    try:
        page = max(int(request.GET.get("page", 1)), 1)
        size = min(max(int(request.GET.get("size", 50)), 1), MAX_SIZE)
    except ValueError:
        return Response({"error": "page et size doivent être des entiers."},
                        status=status.HTTP_400_BAD_REQUEST)
    if page * size > 10000:
        return Response({"error": "Pagination limitée aux 10 000 premiers résultats."},
                        status=status.HTTP_400_BAD_REQUEST)

    sort, sort_error = build_sort(request.GET)
    query, filters, error = build_query(request.GET, distinct_values(request.GET))
    if error or sort_error:
        return Response({"error": error or sort_error}, status=status.HTTP_400_BAD_REQUEST)

    params = sorted((key, values) for key, values in request.GET.lists())
    params_hash = hashlib.sha256(
        json.dumps(params, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    cache_key = f"cache:logs:{params_hash}"
    cached_response = r.get(cache_key)

    if cached_response is not None:
        response_data = json.loads(cached_response)
        response_data["cached"] = True
    else:
        try:
            res = es.search(index=settings.ES_INDEX, query=query,
                            sort=sort,
                            from_=(page - 1) * size, size=size,
                            track_total_hits=True)
        except NotFoundError:  # index pas encore créé : aucun log
            res = {"hits": {"total": {"value": 0}, "hits": []}}
        except (ApiError, TransportError):
            return es_error()

        total = res["hits"]["total"]["value"]
        results = [{"id": h["_id"], **h["_source"]} for h in res["hits"]["hits"]]
        response_data = {
            "total": total,
            "page": page,
            "size": size,
            "pages": (total + size - 1) // size,
            "message": None if total else "Aucun résultat.",
            "results": results,
            "cached": False,
        }

    # Historique des recherches (RM8) : changer de page ou de tri n'est pas une nouvelle recherche
    if filters and page == 1 and "sort" not in request.GET:
        # La même recherche relancée dans les 5 secondes n'est enregistrée qu'une fois
        now = datetime.now(timezone.utc)
        db.search_history.update_one(
            {"username": request.user.username, "filters": filters,
             "search_date": {"$gte": now - timedelta(seconds=5)}},
            {"$set": {"search_date": now, "results_count": response_data["total"]}},
            upsert=True)

    if cached_response is None:
        r.set(cache_key, json.dumps(response_data), ex=60)

    return Response(response_data)


def csv_cell(value):
    """Un tableur exécute une cellule qui commence par = + - @ : on la neutralise"""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@extend_schema(tags=["Logs"], summary="Exporter une recherche en CSV (10 000 lignes maximum)",
               parameters=schema.SEARCH_PARAMETERS,
               responses={(200, "text/csv"): OpenApiTypes.STR, 400: schema.Error, 503: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def export_logs(request):
    sort, sort_error = build_sort(request.GET)
    query, _, error = build_query(request.GET, distinct_values(request.GET))
    if error or sort_error:
        return Response({"error": error or sort_error}, status=status.HTTP_400_BAD_REQUEST)
    try:
        hits = es.search(index=settings.ES_INDEX, query=query, sort=sort, size=MAX_EXPORT)["hits"]["hits"]
    except NotFoundError:
        hits = []
    except (ApiError, TransportError):
        return es_error()

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="logs.csv"'
    response.write("\ufeff")  # accents corrects dans Excel
    writer = csv.writer(response, delimiter=";")
    writer.writerow(LOG_COLUMNS)
    for hit in hits:
        writer.writerow([csv_cell(hit["_source"].get(column)) for column in LOG_COLUMNS])
    return response


@extend_schema(tags=["Logs"], summary="Détail d'un log", operation_id="log_detail",
               responses={200: OpenApiTypes.OBJECT, 404: schema.Error, 503: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def log_detail(request, log_id):
    try:
        doc = es.get(index=settings.ES_INDEX, id=log_id)
    except NotFoundError:
        return Response({"error": "Log introuvable."}, status=status.HTTP_404_NOT_FOUND)
    except (ApiError, TransportError):
        return es_error()
    return Response({"id": doc["_id"], **doc["_source"]})


@extend_schema(tags=["Logs"], summary="Lire ou effacer son historique de recherche",
               responses=OpenApiTypes.OBJECT)
@api_view(["GET", "DELETE"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def search_history(request):
    own = {"username": request.user.username}
    if request.method == "DELETE":
        deleted = db.search_history.delete_many(own).deleted_count
        return Response({"message": f"{deleted} recherche(s) effacée(s)."})
    docs = db.search_history.find({**own, "filters": {"$ne": {}}}).sort("search_date", -1).limit(50)
    return Response({"history": [{
        "id": str(doc["_id"]), "filters": doc["filters"],
        "search_date": doc["search_date"].isoformat() + "Z", "results_count": doc["results_count"],
    } for doc in docs]})


def indexed_counts(filenames):
    """Nombre de logs indexés par fichier"""
    if not filenames:
        return {}
    try:
        res = es.search(index=settings.ES_INDEX, size=0, query={"terms": {"source_file": filenames}},
                        aggs={"files": {"terms": {"field": "source_file", "size": len(filenames)}}})
    except NotFoundError:
        return {}
    return {b["key"]: b["doc_count"] for b in res["aggregations"]["files"]["buckets"]}


def refresh_status(docs):
    """Met à jour le statut d'indexation des fichiers et retourne le nombre de logs indexés"""
    counts = {}
    for i in range(0, len(docs), 500):
        counts.update(indexed_counts([doc["filename"] for doc in docs[i:i + 500]]))
    for doc in docs:
        new_status = "indexed" if counts.get(doc["filename"], 0) >= doc["total_logs"] else "pending"
        if new_status != doc["status"]:
            doc["status"] = new_status
            db.uploaded_files.update_one({"_id": doc["_id"]}, {"$set": {"status": new_status}})
    return counts


def parse_day(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@extend_schema(tags=["Fichiers"], summary="Lister les fichiers importés", parameters=schema.FILE_PARAMETERS,
               responses={200: schema.FileList, 400: schema.Error, 401: schema.Error, 503: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def list_files(request):
    params = request.GET
    try:
        page = max(int(params.get("page", 1)), 1)
        size = min(max(int(params.get("size", 10)), 1), MAX_SIZE)
    except ValueError:
        return Response({"error": "page et size doivent être des entiers."}, status=status.HTTP_400_BAD_REQUEST)
    sort, order = params.get("sort", "upload_date"), params.get("order", "desc")
    if sort not in FILE_SORT_FIELDS or order not in ("asc", "desc"):
        return Response({"error": "Tri invalide."}, status=status.HTTP_400_BAD_REQUEST)

    query = {}
    if params.get("status"):
        if params["status"] not in ("pending", "indexed"):
            return Response({"error": "Statut invalide."}, status=status.HTTP_400_BAD_REQUEST)
        query["status"] = params["status"]
    for key, operator in (("date_from", "$gte"), ("date_to", "$lte")):
        if params.get(key):
            day = parse_day(params[key])
            if day is None:
                return Response({"error": f"Date invalide pour {key}."}, status=status.HTTP_400_BAD_REQUEST)
            query.setdefault("upload_date", {})[operator] = day

    try:
        # Les statuts "en attente" sont actualisés avant de filtrer dessus
        refresh_status(list(db.uploaded_files.find({"status": "pending"})))
        total = db.uploaded_files.count_documents(query)
        docs = list(db.uploaded_files.find(query)
                    .sort([(sort, 1 if order == "asc" else -1), ("_id", -1)])
                    .skip((page - 1) * size).limit(size))
        counts = refresh_status(docs)
    except (ApiError, TransportError):
        return es_error()

    return Response({"total": total, "page": page, "pages": (total + size - 1) // size, "files": [{
        "id": str(doc["_id"]),
        "filename": doc["filename"],
        "file_type": doc["file_type"],
        "file_size": doc["file_size"],
        "upload_date": doc["upload_date"].isoformat() + "Z",
        "uploaded_by": doc.get("uploaded_by"),
        "status": doc["status"],
        "total_logs": doc["total_logs"],
        "indexed_logs": counts.get(doc["filename"], 0),
    } for doc in docs]})


LOCAL_TZ = ZoneInfo(settings.LOCAL_TIME_ZONE)
# période -> (nombre d'intervalles, intervalle Elasticsearch)
PERIODS = {"24h": (24, "hour"), "7d": (7, "day"), "30d": (30, "day")}


def activity_bounds(period, now):
    """Début du premier et du dernier intervalle du graphique, en heure locale"""
    count, unit = PERIODS[period]
    if unit == "hour":
        last = now.replace(minute=0, second=0, microsecond=0)
        return last - timedelta(hours=count - 1), last
    last = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return last - timedelta(days=count - 1), last


@extend_schema(tags=["Statistiques"], summary="Statistiques globales et activité sur une période",
               parameters=[OpenApiParameter("period", str, enum=list(PERIODS), description="7d par défaut")],
               responses={200: schema.StatsResponse, 400: schema.Error, 401: schema.Error, 503: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def stats(request):
    period = request.GET.get("period", "7d")
    if period not in PERIODS:
        return Response({"error": "Période invalide (24h, 7d ou 30d)."}, status=status.HTTP_400_BAD_REQUEST)
    now = datetime.now(LOCAL_TZ)
    first, last = activity_bounds(period, now)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    millis = lambda date: int(date.timestamp() * 1000)
    failed_filter = {"filter": {"term": {"status": "failed"}}}

    try:
        res = es.search(
            index=settings.ES_INDEX,
            size=0,
            track_total_hits=True,
            aggs={
                "by_status": {"terms": {"field": "status"}},
                "by_severity": {"terms": {"field": "severity"}},
                "by_country": {"terms": {"field": "country", "size": 10}},
                "today": {"filter": {"range": {"@timestamp": {
                    "gte": midnight.isoformat(), "lt": (midnight + timedelta(days=1)).isoformat()}}}},
                "top_failed_ips": {
                    **failed_filter,
                    "aggs": {"ips": {"terms": {"field": "source_ip", "size": 10}}},
                },
                "activity": {
                    "filter": {"range": {"@timestamp": {"gte": first.isoformat(), "lte": now.isoformat()}}},
                    "aggs": {"buckets": {
                        "date_histogram": {
                            "field": "@timestamp",
                            "calendar_interval": PERIODS[period][1],
                            "time_zone": settings.LOCAL_TIME_ZONE,
                            "min_doc_count": 0,  # les intervalles vides restent visibles
                            "extended_bounds": {"min": millis(first), "max": millis(last)},
                        },
                        "aggs": {"failed": failed_filter, "success": {"filter": {"term": {"status": "success"}}}},
                    }},
                },
            },
        )
    except NotFoundError:
        res = None
    except (ApiError, TransportError):
        return es_error()

    data = {"total_logs": 0, "logs_today": 0, "failed": 0, "success": 0, "success_rate": 0,
            "files_count": db.uploaded_files.count_documents({}),
            "by_severity": {}, "by_country": {}, "top_failed_ips": [], "activity": []}
    if res is None:  # index pas encore créé
        return Response(data)

    aggs = res["aggregations"]
    by_status = {b["key"]: b["doc_count"] for b in aggs["by_status"]["buckets"]}
    failed, success = by_status.get("failed", 0), by_status.get("success", 0)
    return Response({
        **data,
        "total_logs": res["hits"]["total"]["value"],
        "logs_today": aggs["today"]["doc_count"],
        "failed": failed,
        "success": success,
        "success_rate": round(success / (failed + success) * 100, 1) if failed + success else 0,
        "by_severity": {b["key"]: b["doc_count"] for b in aggs["by_severity"]["buckets"]},
        "by_country": {b["key"]: b["doc_count"] for b in aggs["by_country"]["buckets"]},
        "top_failed_ips": [{"ip": b["key"], "failures": b["doc_count"]}
                           for b in aggs["top_failed_ips"]["ips"]["buckets"]],
        "activity": [{"date": b["key_as_string"], "failed": b["failed"]["doc_count"],
                      "success": b["success"]["doc_count"]}
                     for b in aggs["activity"]["buckets"]["buckets"]],
    })
