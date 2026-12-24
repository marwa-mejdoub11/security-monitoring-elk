import csv
import io
import ipaddress
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.utils.text import get_valid_filename
from drf_spectacular.utils import extend_schema
from pymongo import MongoClient
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from . import schema
from .auth import role_required

ALLOWED_EXTENSIONS = {".csv", ".json", ".txt"}
REQUIRED_COLUMNS = {"@timestamp", "source_ip", "status"}
# Ordre attendu par le pipeline CSV de Logstash (@timestamp y est lu comme "timestamp")
LOG_COLUMNS = ["@timestamp", "event_id", "event_type", "username", "source_ip",
               "status", "severity", "country", "message", "attack_type"]
# Format TXT : <date ISO 8601> <IP> <failed|success> <utilisateur> <message>
TXT_LINE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})? "
    r"(\S+) (failed|success) [a-zA-Z0-9._-]+ .+$"
)

db = MongoClient(settings.MONGO_URI)[settings.MONGO_DB]


def is_ip(value):
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def check_event(event):
    """Retourne un message d'erreur si l'événement est invalide, sinon None"""
    try:
        datetime.fromisoformat(str(event.get("@timestamp") or ""))
    except ValueError:
        return "date invalide dans @timestamp (format ISO 8601 attendu)"
    if not is_ip(str(event.get("source_ip") or "")):
        return "adresse IP invalide dans source_ip"
    if event.get("status") not in ("failed", "success"):
        return "status doit être failed ou success"
    return None


def parse_csv(text):
    """
    Vérifie chaque ligne et réécrit le CSV dans l'ordre des colonnes attendu par Logstash :
    les colonnes du fichier peuvent donc être dans n'importe quel ordre.
    """
    header_line = text.lstrip().split("\n", 1)[0]
    delimiter = ";" if header_line.count(";") > header_line.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = [column.strip() for column in next(reader)]
    missing, unknown = REQUIRED_COLUMNS - set(header), set(header) - set(LOG_COLUMNS)
    if missing:
        return [], f"Colonnes manquantes : {', '.join(sorted(missing))}"
    if unknown or len(set(header)) != len(header):
        return [], f"Colonnes inconnues ou en double : {', '.join(sorted(unknown)) or 'doublon'}. " \
                   f"Colonnes possibles : {', '.join(LOG_COLUMNS)}"

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(LOG_COLUMNS)
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(header):
            return [], f"Ligne {reader.line_num} : {len(row)} colonnes au lieu de {len(header)}."
        event = dict(zip(header, (" ".join(cell.split()) for cell in row)))
        error = check_event(event)
        if error:
            return [], f"Ligne {reader.line_num} : {error}."
        writer.writerow([event.get(column, "") for column in LOG_COLUMNS])
    return output.getvalue().splitlines(), None


def parse_json(text):
    """Un objet JSON par ligne, ou un tableau JSON (converti en une ligne par objet)"""
    if text.lstrip().startswith("["):
        try:
            events = json.loads(text)
        except ValueError as error:
            return [], f"Tableau JSON invalide (ligne {getattr(error, 'lineno', '?')})."
        numbered = [(f"Élément {i}", event, json.dumps(event, ensure_ascii=False))
                    for i, event in enumerate(events, 1)]
    else:
        numbered = []
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                numbered.append((f"Ligne {number}", json.loads(line), line.strip()))
            except ValueError:
                return [], f"Ligne {number} : JSON invalide (un objet JSON par ligne attendu)."
    for position, event, _ in numbered:
        if not isinstance(event, dict):
            return [], f"{position} : un objet JSON est attendu."
        missing = REQUIRED_COLUMNS - set(event)
        error = f"champs manquants : {', '.join(sorted(missing))}" if missing else check_event(event)
        if error:
            return [], f"{position} : {error}."
    return [line for _, _, line in numbered], None


def parse_txt(text):
    lines = [line for line in text.splitlines() if line.strip()]
    for number, line in enumerate(lines, 1):
        match = TXT_LINE.match(line)
        if not match or not is_ip(match.group(3)):
            return [], (f"Ligne {number} invalide. Format attendu : "
                        "date_ISO IP failed|success utilisateur message")
    return lines, None


def parse_content(ext, text):
    """
    Valide tout le fichier. Retourne (lignes à écrire pour Logstash, nombre d'événements, erreur).
    Les lignes identiques ne forment qu'un seul événement (même empreinte dans Logstash).
    """
    if not text.strip():
        return [], 0, "Le fichier est vide."
    try:
        lines, error = {".csv": parse_csv, ".json": parse_json, ".txt": parse_txt}[ext](text)
    except csv.Error:
        return [], 0, "Fichier CSV illisible."
    if error:
        return [], 0, error
    events = lines[1:] if ext == ".csv" else lines
    if not events:
        return [], 0, "Le fichier ne contient aucun événement."
    return lines, len(set(events)), None


@extend_schema(tags=["Fichiers"], summary="Importer un fichier (admin, analyste)",
               request=schema.UploadRequest,
               responses={201: schema.UploadResponse, 400: schema.Error, 401: schema.Error, 403: schema.Error})
@api_view(["POST"])
@parser_classes([MultiPartParser])
@permission_classes([role_required("admin", "analyste")])
def upload_file(request):
    f = request.FILES.get("file")
    if f is None:
        return Response({"error": "Aucun fichier envoyé (champ 'file')."},
                        status=status.HTTP_400_BAD_REQUEST)

    name = get_valid_filename(Path(f.name).name)
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return Response({"error": "Format non autorisé (CSV, JSON ou TXT)."},
                        status=status.HTTP_400_BAD_REQUEST)
    if f.size > settings.MAX_UPLOAD_SIZE:
        return Response({"error": "Fichier trop volumineux (100 Mo max)."},
                        status=status.HTTP_400_BAD_REQUEST)

    try:
        text = f.read().decode("utf-8-sig")  # tolère la marque BOM ajoutée par Excel
    except UnicodeDecodeError:
        return Response({"error": "Encodage invalide (UTF-8 attendu)."},
                        status=status.HTTP_400_BAD_REQUEST)

    lines, total, error = parse_content(ext, text)
    if error:
        return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)

    # Écriture dans le dossier surveillé par Logstash (fichier temporaire puis renommage)
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    final_name = f"{uuid.uuid4().hex[:8]}_{name}"
    tmp_path = upload_dir / (final_name + ".tmp")
    # Logstash n'envoie une ligne que si elle se termine par un retour à la ligne
    tmp_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp_path, upload_dir / final_name)

    doc = {
        "filename": final_name,
        "file_type": ext.lstrip(".").upper(),
        "file_size": f.size,
        "upload_date": datetime.now(timezone.utc),
        "uploaded_by": request.user.username,
        "status": "pending",
        "total_logs": total,
    }
    inserted = db.uploaded_files.insert_one(doc)

    return Response({
        "id": str(inserted.inserted_id),
        "filename": final_name,
        "total_logs": total,
        "status": "pending",
        "preview": lines[:10],
    }, status=status.HTTP_201_CREATED)