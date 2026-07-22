#!/usr/bin/env bash
set -euo pipefail

base_url="${1:-http://localhost:8000}"
username="${2:-demo-owner}"
password="${3:-${DEMO_PASSWORD:-}}"
poll_interval="${POLL_INTERVAL_SECONDS:-2}"
timeout_seconds="${DEMO_TIMEOUT_SECONDS:-120}"

for dependency in curl jq; do
  command -v "$dependency" >/dev/null 2>&1 || {
    echo "Required dependency is missing: $dependency" >&2
    exit 1
  }
done

if [[ -z "$password" ]]; then
  echo "Password is required as argument 3 or DEMO_PASSWORD." >&2
  exit 1
fi

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repository_root="$(cd "$script_dir/.." && pwd)"
scan_path="$repository_root/examples/secflow-demo-scan.json"
[[ -f "$scan_path" ]] || {
  echo "Demo scan report was not found: $scan_path" >&2
  exit 1
}

base_url="${base_url%/}"
login_payload="$(jq -n --arg username "$username" --arg password "$password" \
  '{username: $username, password: $password}')"
login_response="$(curl --fail-with-body --silent --show-error \
  -H 'Content-Type: application/json' \
  --data "$login_payload" "$base_url/api/auth/token/")"
access_token="$(jq -er '.access' <<<"$login_response")"
unset password login_payload login_response
auth_header="Authorization: Bearer $access_token"
echo "Authentication succeeded; token is kept in memory."

organizations="$(curl --fail-with-body --silent --show-error \
  -H "$auth_header" "$base_url/api/organizations/")"
organization_id="$(jq -er '[.[] | select(.slug == "secflow-demo")][0].id // .[0].id' \
  <<<"$organizations")"

projects_uri="$base_url/api/organizations/$organization_id/projects/"
projects="$(curl --fail-with-body --silent --show-error \
  -H "$auth_header" "$projects_uri")"
project_id="$(jq -er '[.[] | select(.slug == "secflow-demo-project")][0].id // .[0].id' \
  <<<"$projects")"
echo "Using organization $organization_id and project $project_id."

if command -v sha256sum >/dev/null 2>&1; then
  report_hash="$(sha256sum "$scan_path" | awk '{print $1}')"
elif command -v shasum >/dev/null 2>&1; then
  report_hash="$(shasum -a 256 "$scan_path" | awk '{print $1}')"
else
  echo "sha256sum or shasum is required." >&2
  exit 1
fi

scans_uri="${projects_uri}${project_id}/scans/"
scans="$(curl --fail-with-body --silent --show-error -H "$auth_header" "$scans_uri")"
scan_id="$(jq -r --arg hash "$report_hash" \
  '[.[] | select(.file_sha256 == $hash)][0].id // empty' <<<"$scans")"

if [[ -z "$scan_id" ]]; then
  echo "Uploading examples/secflow-demo-scan.json..."
  scan="$(curl --fail-with-body --silent --show-error \
    -H "$auth_header" -F "file=@$scan_path;type=application/json" "$scans_uri")"
  scan_id="$(jq -er '.id' <<<"$scan")"
else
  echo "The same report already exists; reusing Scan $scan_id."
fi

scan_uri="${scans_uri}${scan_id}/"
started_at="$(date +%s)"
while true; do
  scan="$(curl --fail-with-body --silent --show-error -H "$auth_header" "$scan_uri")"
  status="$(jq -er '.status' <<<"$scan")"
  echo "Scan status: $status"
  case "$status" in
    COMPLETED|PARTIALLY_COMPLETED|FAILED) break ;;
  esac
  if (( $(date +%s) - started_at >= timeout_seconds )); then
    echo "Timed out while waiting for Scan $scan_id." >&2
    exit 1
  fi
  sleep "$poll_interval"
done

findings_uri="${projects_uri}${project_id}/findings/"
findings="$(curl --fail-with-body --silent --show-error -H "$auth_header" "$findings_uri")"
finding_count="$(jq 'length' <<<"$findings")"
echo "Project Findings: $finding_count"
echo "Scan counters: $(jq -r '"total=\(.total_findings), processed=\(.processed_findings), errors=\(.error_findings)"' <<<"$scan")"
unset access_token auth_header

if [[ "$status" == "FAILED" ]]; then
  echo "Scan processing finished with FAILED status." >&2
  exit 1
fi
echo "Demo read/upload flow completed with status $status."
