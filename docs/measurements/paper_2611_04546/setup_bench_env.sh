#!/usr/bin/env bash
# Rebuild the released-benchmark environment in a scratch directory (Windows Git Bash).
#
#   bash setup_bench_env.sh <target-dir>
#
# Produces <target-dir>/repo (the benchmark at the pinned commit, with its uv-synced
# .venv plus boto3), <target-dir>/ca-bundle.pem and <target-dir>/benv.sh to source.
# Machine note: Avast re-signs TLS here, so uv runs with the OS trust store and Python
# HTTPS clients get a bundle of certifi plus the Avast root. Verification stays on.
set -euo pipefail
T="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
PIN=033e98fdfb6befc0be442c2d26f9851882d9cd80
AVAST="/c/ProgramData/Avast Software/Avast/wscert.pem"
mkdir -p "$T"
unset SSLKEYLOGFILE
export UV_CACHE_DIR="$T/uvcache" UV_PYTHON_INSTALL_DIR="$T/uvpython" UV_NATIVE_TLS=1

[ -d "$T/repo/.git" ] || git clone --quiet https://github.com/regenold-GmbH/eu-ai-act-benchmark-2026 "$T/repo"
git -C "$T/repo" checkout --quiet "$PIN"
[ -x "$T/uvtool/Scripts/uv.exe" ] || { python -m venv "$T/uvtool" && "$T/uvtool/Scripts/python.exe" -m pip install --quiet uv==0.9.5; }
(cd "$T/repo" && "$T/uvtool/Scripts/uv.exe" sync --frozen --extra rag --quiet)
BPY="$T/repo/.venv/Scripts/python.exe"
"$T/uvtool/Scripts/uv.exe" pip install --quiet --python "$BPY" boto3

CERTIFI="$("$BPY" -c 'import certifi; print(certifi.where())')"
if [ -f "$AVAST" ]; then cat "$CERTIFI" "$AVAST" > "$T/ca-bundle.pem"; else cp "$CERTIFI" "$T/ca-bundle.pem"; fi

cat > "$T/benv.sh" <<EOF
# Source me. Local TLS workarounds; verification stays ON.
unset SSLKEYLOGFILE
export SSL_CERT_FILE="$T/ca-bundle.pem" REQUESTS_CA_BUNDLE="$T/ca-bundle.pem" AWS_CA_BUNDLE="$T/ca-bundle.pem"
export BPY="$BPY" BREPO="$T/repo" LITELLM_LOCAL_MODEL_COST_MAP=True NO_PROXY="127.0.0.1,localhost"
EOF
. "$T/benv.sh"
echo "benchmark at $(git -C "$T/repo" rev-parse --short HEAD), $("$BPY" --version)"
(cd "$T/repo" && "$BPY" -m pytest -q -p no:cacheprovider 2>&1 | tail -1)
