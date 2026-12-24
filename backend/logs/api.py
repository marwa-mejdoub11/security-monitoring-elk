import difflib
import hashlib
import ipaddress
import json
from datetime import datetime, timezone

from django.conf import settings
from drf_spectacular.utils import extend_schema
from elasticsearch import ApiError, Elasticsearch, NotFoundError, TransportError
from pymongo import MongoClient
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from logs import schema
from logs.authentication import r
from logs.auth import role_required

es = Elasticsearch(settings.ES_URL)
db = MongoClient(settings.MONGO_URI)[settings.MONGO_DB]

MAX_SIZE = 100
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

    query, filters, error = build_query(request.GET, distinct_values(request.GET))
    if error:
        return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)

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
                            sort=[{"@timestamp": "desc"}],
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

    # Historique des recherches (RM8)
    db.search_history.insert_one({
        "username": request.user.username,
        "filters": filters,
        "search_date": datetime.now(timezone.utc),
        "results_count": response_data["total"],
    })

    if cached_response is None:
        r.set(cache_key, json.dumps(response_data), ex=60)

    return Response(response_data)


@extend_schema(tags=["Fichiers"], summary="Lister les fichiers importés",
               responses={200: schema.FileList, 401: schema.Error, 503: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def list_files(request):
    files = []
    for doc in db.uploaded_files.find().sort("upload_date", -1):
        try:
            indexed = es.count(
                index=settings.ES_INDEX,
                query={"term": {"source_file": doc["filename"]}},
            )["count"]
        except NotFoundError:
            indexed = 0
        except (ApiError, TransportError):
            return es_error()
        new_status = "indexed" if indexed >= doc["total_logs"] else "pending"
        if new_status != doc["status"]:
            db.uploaded_files.update_one({"_id": doc["_id"]},
                                         {"$set": {"status": new_status}})
        files.append({
            "id": str(doc["_id"]),
            "filename": doc["filename"],
            "file_type": doc["file_type"],
            "file_size": doc["file_size"],
            "upload_date": doc["upload_date"].isoformat() + "Z",
            "status": new_status,
            "total_logs": doc["total_logs"],
            "indexed_logs": indexed,
        })
    return Response({"total": len(files), "files": files})

@extend_schema(tags=["Statistiques"], summary="Statistiques globales",
               responses={200: schema.StatsResponse, 401: schema.Error, 503: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def stats(request):
    try:
        res = es.search(
            index=settings.ES_INDEX,
            size=0,
            track_total_hits=True,
            aggs={
                "by_status": {"terms": {"field": "status"}},
                "by_severity": {"terms": {"field": "severity"}},
                "by_country": {"terms": {"field": "country", "size": 10}},
                "top_failed_ips": {
                    "filter": {"term": {"status": "failed"}},
                    "aggs": {"ips": {"terms": {"field": "source_ip", "size": 10}}},
                },
                "per_hour": {
                    "date_histogram": {
                        "field": "@timestamp",
                        "fixed_interval": "1h",
                        "min_doc_count": 0,
                    },
                    "aggs": {"by_status": {"terms": {"field": "status"}}},
                },
            },
        )
    except NotFoundError:
        return Response({"total_logs": 0, "failed": 0, "success": 0, "success_rate": 0,
                         "by_severity": {}, "by_country": {},
                         "top_failed_ips": [], "per_hour": []})
    except (ApiError, TransportError):
        return es_error()

    aggs = res["aggregations"]
    total = res["hits"]["total"]["value"]
    by_status = {b["key"]: b["doc_count"] for b in aggs["by_status"]["buckets"]}
    failed = by_status.get("failed", 0)
    success = by_status.get("success", 0)
    auth_total = failed + success

    return Response({
        "total_logs": total,
        "failed": failed,
        "success": success,
        "success_rate": round(success / auth_total * 100, 1) if auth_total else 0,
        "by_severity": {b["key"]: b["doc_count"] for b in aggs["by_severity"]["buckets"]},
        "by_country": {b["key"]: b["doc_count"] for b in aggs["by_country"]["buckets"]},
        "top_failed_ips": [
            {"ip": b["key"], "failures": b["doc_count"]}
            for b in aggs["top_failed_ips"]["ips"]["buckets"]
        ],
        "per_hour": [
            {
                "hour": b["key_as_string"],
                "total": b["doc_count"],
                "failed": next((s["doc_count"] for s in b["by_status"]["buckets"]
                                if s["key"] == "failed"), 0),
            }
            for b in aggs["per_hour"]["buckets"]
        ],
    })