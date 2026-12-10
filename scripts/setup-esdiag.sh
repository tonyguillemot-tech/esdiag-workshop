#!/bin/bash
# Runs on kubernetes-vm. Usage: setup-esdiag.sh <en|fr>
# Installs the ESDiag binary, installs its assets in the sandbox Elasticsearch/Kibana (space "esdiag"),
# processes the 10 workshop bundles and prepares the participant's answer templates.
set -uo pipefail
rm -f /tmp/esdiag-ready /tmp/esdiag-failed
trap 'rc=$?; [ $rc -ne 0 ] && touch /tmp/esdiag-failed && chmod 644 /tmp/esdiag-failed' EXIT
LANG_CODE="${1:-en}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
source /opt/workshops/elastic-retry.sh
export $(cat /home/kubernetes-vm/env | xargs)

# The participant's terminal runs as user "elastic" (no sudo); this script may run as root or as that user.
PUSER=elastic
PHOME=$(getent passwd "$PUSER" | cut -d: -f6); PHOME=${PHOME:-/home/$PUSER}
if [ "$(id -u)" -eq 0 ]; then BIN=/usr/local/bin; else BIN="$PHOME/.local/bin"; fi
mkdir -p "$BIN" "$PHOME"

# Bounded retry (elastic-retry.sh's retry_command_lin loops forever): 5 attempts, 5 s apart.
retry() { local i; for i in 1 2 3 4 5; do "$@" && return 0; echo "Attempt $i/5 failed: $*"; sleep 5; done; return 1; }

# ------------- INSTALL ESDIAG (latest GitHub release, linux x86_64)
VER=$(curl -fsSL https://api.github.com/repos/elastic/esdiag/releases/latest | jq -r .tag_name)
mkdir -p /tmp/esdiag-dl && cd /tmp/esdiag-dl
curl -fsSL -O "https://github.com/elastic/esdiag/releases/download/${VER}/esdiag-${VER}-x86_64-unknown-linux-gnu.tar.gz"
curl -fsSL -O "https://github.com/elastic/esdiag/releases/download/${VER}/esdiag-${VER}-checksums.txt"
grep "x86_64-unknown-linux-gnu.tar.gz" "esdiag-${VER}-checksums.txt" | sha256sum --check -
tar -xzf "esdiag-${VER}-x86_64-unknown-linux-gnu.tar.gz"
install -m 0755 "$(find . -type f -name esdiag | head -1)" "$BIN/esdiag"
export PATH="$BIN:$PATH"
esdiag --version || exit 1

# ------------- POINT ESDIAG AT THE SANDBOX STACK (standalone env deployment)
cat > "$PHOME/.esdiag.env" <<EOF
export ESDIAG_OUTPUT_URL=$ELASTICSEARCH_URL
export ESDIAG_OUTPUT_USERNAME=${ELASTICSEARCH_USER:-elastic}
export ESDIAG_OUTPUT_PASSWORD=$ELASTICSEARCH_PASSWORD
export ESDIAG_KIBANA_URL=$KIBANA_URL/s/esdiag
EOF
chmod 600 "$PHOME/.esdiag.env"
grep -q esdiag.env "$PHOME/.bashrc" 2>/dev/null || echo 'source ~/.esdiag.env; export PATH="$HOME/.local/bin:$PATH"' >> "$PHOME/.bashrc"
source "$PHOME/.esdiag.env"

# ------------- INSTALL ESDIAG ASSETS (templates, pipelines, dashboards, Agent Builder)
# Agent Builder needs a trial/Enterprise license (ESDiag 0.17.x has no --activate-trial flag): start a trial via the API (harmless if one exists).
curl -s -o /dev/null -X POST -H "Authorization: Basic $ELASTICSEARCH_AUTH_BASE64" "$ELASTICSEARCH_URL/_license/start_trial?acknowledge=true"
# ESDiag 0.17.x: `esdiag setup` reads ESDIAG_OUTPUT_* and ESDIAG_KIBANA_URL when no saved host is given.
retry esdiag setup || exit 1

# ------------- PROCESS THE 10 BUNDLES
for z in "$HERE"/bundles/atelier-esdiag-*.zip; do
  echo "Processing $z"
  retry esdiag process "$z" || exit 1
done

# ------------- REMOVE PRELOADED FLEET INTEGRATIONS
# The sandbox Kibana preinstalls Fleet packages (system, endpoint, ...) whose dashboards/visualizations clutter Kibana.
# ESDiag does not use Fleet: uninstall them (force: they may be referenced by a default agent policy).
curl -s -H "Authorization: Basic $ELASTICSEARCH_AUTH_BASE64" -H "kbn-xsrf: true" \
  "$KIBANA_URL/api/fleet/epm/packages/installed?perPage=500" \
| jq -r '.items[]? | "\(.name) \(.version)"' \
| while read -r name ver; do
    echo "Uninstalling Fleet package $name $ver"
    curl -s -o /dev/null -X DELETE -H "Authorization: Basic $ELASTICSEARCH_AUTH_BASE64" -H "kbn-xsrf: true" \
      -H "Content-Type: application/json" -d '{"force":true}' \
      "$KIBANA_URL/api/fleet/epm/packages/$name/$ver"
  done

# ------------- SAFETY NET: KEEP ONLY ESDIAG DASHBOARDS
# Fleet integrations preinstalled in the sandbox add dashboards titled "[Package Dataset] ...".
# ESDiag dashboards ("Diagnostic List", "Nodes Summary", ...) never start with "[": remove the others, in every space.
for space in default esdiag; do
  if [ "$space" = default ]; then base="$KIBANA_URL"; else base="$KIBANA_URL/s/$space"; fi
  curl -s -H "Authorization: Basic $ELASTICSEARCH_AUTH_BASE64" -H "kbn-xsrf: true" \
    "$base/api/saved_objects/_find?type=dashboard&per_page=10000&fields=title" \
  | jq -r '.saved_objects[] | select(.attributes.title | startswith("[")) | .id' \
  | while read -r id; do
      curl -s -o /dev/null -X DELETE -H "Authorization: Basic $ELASTICSEARCH_AUTH_BASE64" -H "kbn-xsrf: true" \
        "$base/api/saved_objects/dashboard/$id?force=true"
    done
done

# ------------- SHORT LINKS diag-01..10 -> "Elasticsearch Cluster Report", last 10 years, diagnostic.id filter PINNED
# The diagnostic.id is generated when a bundle is processed, so the Instruqt tabs cannot hardcode it:
# they open /s/esdiag/app/r/s/diag-NN, a Kibana short URL created here once the ids are known.
AUTH=(-H "Authorization: Basic $ELASTICSEARCH_AUTH_BASE64")
KB="$KIBANA_URL/s/esdiag"
IDS='{}'
for n in 01 02 03 04 05 06 07 08 09 10; do
  cluster="atelier-esdiag-$n"
  did=$(curl -s "${AUTH[@]}" -H 'Content-Type: application/json' "$ELASTICSEARCH_URL/*-esdiag/_search" -d "{
    \"size\":1,\"_source\":[\"diagnostic.id\"],
    \"query\":{\"bool\":{\"filter\":[{\"exists\":{\"field\":\"diagnostic.id\"}}],
      \"should\":[{\"match_phrase\":{\"cluster.name\":\"$cluster\"}},{\"match_phrase\":{\"diagnostic.origin.name\":\"$cluster\"}}],
      \"minimum_should_match\":1}}}" | jq -r '.hits.hits[0]._source.diagnostic.id // empty')
  if [ -n "$did" ]; then
    IDS=$(jq -c --arg n "$n" --arg id "$did" '. + {($n): $id}' <<<"$IDS")
    body=$(jq -n --arg id "$did" --arg slug "diag-$n" '{
      locatorId:"DASHBOARD_APP_LOCATOR", slug:$slug,
      params:{dashboardId:"elasticsearch-cluster-report", timeRange:{from:"now-10y",to:"now"}, preserveSavedFilters:true,
        filters:[{meta:{alias:null,disabled:false,negate:false,key:"diagnostic.id",type:"phrase",params:{query:$id}},
                  query:{match_phrase:{"diagnostic.id":$id}}, "$state":{store:"globalState"}}]}}')
  else
    echo "WARNING: diagnostic.id not found for $cluster, falling back to Diagnostic List"
    body=$(jq -n --arg c "$cluster" --arg slug "diag-$n" '{
      locatorId:"DASHBOARD_APP_LOCATOR", slug:$slug,
      params:{dashboardId:"diagnostic-list", timeRange:{from:"now-10y",to:"now"},
        query:{language:"kuery",query:("cluster.name:\"" + $c + "\" or diagnostic.origin.name:\"" + $c + "\"")}}}')
  fi
  curl -s -o /dev/null -w "short link diag-$n -> HTTP %{http_code}\n" -X POST "${AUTH[@]}" -H "kbn-xsrf: true" -H 'Content-Type: application/json' "$KB/api/short_url" -d "$body"
done

# ------------- RUNTIME CONFIG FOR THE GUIDE WEBSITE (read by site/server.py on each request)
jq -n --arg k "${KIBANA_URL_UI:-$KIBANA_URL}" --argjson ids "$IDS" '{kibana_url:$k, space:"esdiag", diag_ids:$ids}' > "$HERE/site/runtime-config.json"
chmod 644 "$HERE/site/runtime-config.json"

echo "ESDiag workshop ready"

# hand everything to the participant user
[ "$(id -u)" -eq 0 ] && chown -R "$PUSER":"$PUSER" "$PHOME/.esdiag.env" "$PHOME/.bashrc" 2>/dev/null
touch /tmp/esdiag-ready && chmod 644 /tmp/esdiag-ready
exit 0
