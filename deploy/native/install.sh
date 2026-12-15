#!/usr/bin/env bash
set -euo pipefail

usage() {
    echo 'Usage: sudo bash deploy/native/install.sh --branch BRANCH [--bundle /path/to/source.bundle]'
}

branch=
bundle=
while (( $# )); do
    case "$1" in
        --branch) branch="${2:?Missing branch}"; shift 2 ;;
        --bundle) bundle="${2:?Missing bundle path}"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

if (( EUID != 0 )); then
    echo 'Run this installer as root inside the Debian LXC.' >&2
    exit 1
fi

. /etc/os-release
if [[ "$ID" != debian || "$VERSION_ID" != 13 ]]; then
    echo 'This installer targets Debian 13 (trixie).' >&2
    exit 1
fi

if [[ -z "$branch" || "$branch" == -* ]]; then
    usage >&2
    exit 2
fi
if [[ -n "$bundle" ]]; then
    bundle=$(realpath -e -- "$bundle")
    [[ -f "$bundle" ]] || { echo 'The source bundle must be a regular file.' >&2; exit 2; }
fi

apt-get update
apt-get install -y --no-install-recommends \
    ca-certificates git python3 python3-venv nodejs npm libglib2.0-0t64 \
    tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng tesseract-ocr-ita tesseract-ocr-fra
git check-ref-format "refs/heads/$branch"
if [[ -f /etc/musheetflow/branch && $(cat /etc/musheetflow/branch) != "$branch" ]]; then
    echo 'This installation already tracks a different branch in /etc/musheetflow/branch.' >&2
    exit 1
fi

if ! id musheetflow >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/lib/musheetflow --shell /usr/sbin/nologin musheetflow
fi
if ! id musheetflow-build >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/cache/musheetflow-build --shell /usr/sbin/nologin musheetflow-build
fi

install -d -m 0750 -o musheetflow -g musheetflow /var/lib/musheetflow
install -d -m 0750 -o musheetflow-build -g musheetflow-build /var/cache/musheetflow-build
install -d -m 0755 /opt/musheetflow/releases /etc/musheetflow
printf '%s\n' "$branch" > /etc/musheetflow/branch

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
install -m 0755 "$script_dir/update.sh" /usr/local/sbin/musheetflow-update
install -m 0644 "$script_dir/musheetflow.service" /etc/systemd/system/musheetflow.service
systemctl daemon-reload

if [[ -n "$bundle" ]]; then
    /usr/local/sbin/musheetflow-update --bundle "$bundle"
else
    /usr/local/sbin/musheetflow-update
fi
systemctl enable --now musheetflow.service
