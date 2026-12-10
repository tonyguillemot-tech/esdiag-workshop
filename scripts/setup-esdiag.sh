#!/bin/bash
# Runs on kubernetes-vm. Usage: setup-esdiag.sh <en|fr>
# Installs the ESDiag binary, installs its assets in the sandbox Elasticsearch/Kibana (space "esdiag"),
# processes the 10 workshop bundles and prepares the participant's answer templates.
set -uo pipefail
LANG_CODE="${1:-en}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
source /opt/workshops/elastic-retry.sh
export $(cat /home/kubernetes-vm/env | xargs)

# ------------- INSTALL ESDIAG (latest GitHub release, linux x86_64)
VER=$(curl -fsSL https://api.github.com/repos/elastic/esdiag/releases/latest | jq -r .tag_name)
mkdir -p /usr/local/bin /tmp/esdiag-dl && cd /tmp/esdiag-dl
curl -fsSL -O "https://github.com/elastic/esdiag/releases/download/${VER}/esdiag-${VER}-x86_64-unknown-linux-gnu.tar.gz"
curl -fsSL -O "https://github.com/elastic/esdiag/releases/download/${VER}/esdiag-${VER}-checksums.txt"
grep "x86_64-unknown-linux-gnu.tar.gz" "esdiag-${VER}-checksums.txt" | sha256sum --check -
tar -xzf "esdiag-${VER}-x86_64-unknown-linux-gnu.tar.gz"
install -m 0755 "$(find . -type f -name esdiag | head -1)" /usr/local/bin/esdiag
esdiag --version

# ------------- POINT ESDIAG AT THE SANDBOX STACK (standalone env deployment)
cat > /root/.esdiag.env <<EOF
export ESDIAG_OUTPUT_URL=$ELASTICSEARCH_URL
export ESDIAG_OUTPUT_USERNAME=elastic
export ESDIAG_OUTPUT_PASSWORD=$ELASTICSEARCH_PASSWORD
export ESDIAG_KIBANA_URL=$KIBANA_URL/s/esdiag
EOF
chmod 600 /root/.esdiag.env
grep -q esdiag.env /root/.bashrc || echo 'source /root/.esdiag.env' >> /root/.bashrc
source /root/.esdiag.env

# ------------- INSTALL ESDIAG ASSETS (templates, pipelines, dashboards, Agent Builder)
retry_command_lin esdiag setup env --activate-trial

# ------------- PROCESS THE 10 BUNDLES
for z in "$HERE"/bundles/atelier-esdiag-*.zip; do
  echo "Processing $z"
  retry_command_lin esdiag process "$z"
done

# ------------- ANSWER TEMPLATES
mkdir -p /root/answers
for n in 01 02 03 04 05 06 07 08 09 10; do
  cp "$HERE/answer-templates/$LANG_CODE/diag-$n.md" /root/answers/diag-$n.md
done
echo "ESDiag workshop ready"
