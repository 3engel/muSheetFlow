#!/usr/bin/env bash
set -euo pipefail

app_dir=/opt/musheetflow
service=musheetflow.service
repository=https://github.com/Karstack-overflow/muSheetFlow.git
bundle=

case "${1:-}" in
    -h|--help) echo 'Usage: sudo musheetflow-update [--bundle /path/to/source.bundle]'; exit 0 ;;
    --bundle) [[ $# == 2 ]] || exit 2; bundle=$(realpath -e -- "$2") ;;
    '') ;;
    *) echo 'Unknown option. See musheetflow-update --help.' >&2; exit 2 ;;
esac
if (( EUID != 0 )); then
    echo 'Run the updater as root.' >&2
    exit 1
fi

exec 9>/run/lock/musheetflow-update.lock
flock -n 9 || { echo 'A muSheetFlow update is already running.' >&2; exit 1; }
cd "$app_dir"
branch=$(cat /etc/musheetflow/branch)
git check-ref-format "refs/heads/$branch"
[[ "$branch" != -* ]] || exit 2

as_builder() {
    runuser -u musheetflow-build -- env GIT_TERMINAL_PROMPT=0 "$@" 9>&-
}

release=$(mktemp -d "$app_dir/releases/release.XXXXXXXX")
switch_dir=$(mktemp -d "$app_dir/.switch.XXXXXXXX")
previous=$(readlink "$app_dir/current" || true)
keep_release=no
cleanup() {
    rm -rf -- "$switch_dir"
    if [[ "$keep_release" != yes ]]; then
        rm -rf -- "$release"
    fi
}
trap cleanup EXIT
chown musheetflow-build:musheetflow-build "$release"

if [[ -n "$bundle" ]]; then
    [[ -f "$bundle" ]] || { echo 'The source bundle must be a regular file.' >&2; exit 2; }
    # The bundle need not be readable by the build account at its original path.
    install -m 0444 -- "$bundle" "$release/input.bundle"
    as_builder git clone --single-branch --branch "$branch" -- "$release/input.bundle" "$release/source"
    rm -- "$release/input.bundle"
else
    as_builder git clone --depth 1 --single-branch --branch "$branch" -- "$repository" "$release/source"
fi

revision=$(as_builder git -C "$release/source" rev-parse HEAD)
if [[ -f "$app_dir/current/REVISION" && $(cat "$app_dir/current/REVISION") == "$revision" ]]; then
    echo "muSheetFlow is already on $revision."
    exit 0
fi

as_builder /usr/bin/python3 -m venv "$release/venv"
as_builder "$release/venv/bin/python" -m pip install --disable-pip-version-check \
    -r "$release/source/backend/requirements.txt"
as_builder /usr/bin/npm --prefix "$release/source/frontend" ci --include=dev
as_builder /usr/bin/npm --prefix "$release/source/frontend" run build
test -s "$release/source/frontend/dist/index.html"
as_builder "$release/venv/bin/python" -m pip check
as_builder env PYTHONDONTWRITEBYTECODE=1 DATA_DIR="$release/smoke-data" \
    STATIC_DIR="$release/source/frontend/dist" PYTHONPATH="$release/source/backend" \
    "$release/venv/bin/python" -c 'from main import app; assert app.title == "muSheetFlow"'
as_builder rm -rf -- "$release/source/frontend/node_modules" "$release/smoke-data"

# The published tree is readable by the service account and owned by root.
chown -hR root:root "$release"
chmod -R u+rwX,go+rX,go-w "$release"
printf '%s\n' "$revision" > "$release/REVISION"
echo "Activating muSheetFlow $revision."

switch_to() {
    ln -s -- "$1" "$switch_dir/current"
    mv -Tf -- "$switch_dir/current" "$app_dir/current"
}

wait_for_app() {
    local attempt
    for attempt in {1..30}; do
        if systemctl is-active --quiet "$service" &&
            /usr/bin/python3 -c '
import json
from urllib.request import build_opener, ProxyHandler

opener = build_opener(ProxyHandler({}))
with opener.open("http://127.0.0.1:3000/api/openapi.json", timeout=1) as response:
    assert json.load(response)["info"]["title"] == "muSheetFlow API"
with opener.open("http://127.0.0.1:3000/", timeout=1) as response:
    assert response.headers.get_content_type() == "text/html"
' >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    return 1
}

# Retain the release if the shell is interrupted after the current link changes.
keep_release=yes
switch_to "$release"
if systemctl restart "$service" 9>&- && wait_for_app; then
    echo "muSheetFlow $revision is running at http://127.0.0.1:3000/."
    exit 0
fi

echo 'The new release did not start. See journalctl -u musheetflow.service.' >&2
if [[ -n "$previous" ]]; then
    switch_to "$previous"
    if systemctl restart "$service" 9>&- && wait_for_app; then
        echo 'The previous release is running again.' >&2
    else
        echo 'The previous release could not be restarted.' >&2
    fi
else
    systemctl stop "$service" || true
    rm -f -- "$app_dir/current"
fi
exit 1
