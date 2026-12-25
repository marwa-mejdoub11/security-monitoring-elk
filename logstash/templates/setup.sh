#!/bin/sh
# Installe le modèle d'index, puis ajoute le champ geoip à l'index s'il existe déjà
# (un modèle ne s'applique qu'aux nouveaux index).
set -e
ES=http://elasticsearch:9200

curl -sSf -X PUT "$ES/_index_template/security-logs-template" \
  -H "Content-Type: application/json" --data-binary @/templates/security-logs-template.json
echo

if curl -sf -o /dev/null -I "$ES/security-logs"; then
  curl -sSf -X PUT "$ES/security-logs/_mapping" -H "Content-Type: application/json" -d '{
    "properties": { "geoip": { "properties": {
      "location": { "type": "geo_point" },
      "country_name": { "type": "keyword" },
      "city_name": { "type": "keyword" }
    } } }
  }'
  echo
fi
