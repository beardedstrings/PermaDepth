#!/usr/bin/env bash
# Create a local virtualenv and install PermaDepth's dependencies.
#
# Usage:   ./setup.sh           # runtime deps only
#          ./setup.sh --dev     # also install pytest & dev tools

set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

if ! command -v "$PY" >/dev/null 2>&1; then
    echo "error: $PY not found on PATH" >&2
    exit 1
fi

# Ubuntu/Debian ships venv as a separate package; check for it up front.
if ! "$PY" -c 'import ensurepip' >/dev/null 2>&1; then
    echo "error: '$PY' is missing the venv module."
    echo "On Debian/Ubuntu/WSL, install it with:"
    echo "    sudo apt install python3-venv"
    exit 1
fi

if [ ! -d .venv ]; then
    echo "Creating .venv with $($PY --version) ..."
    "$PY" -m venv .venv
fi

echo "Upgrading pip ..."
.venv/bin/pip install --upgrade pip --quiet

if [ "${1:-}" = "--dev" ]; then
    echo "Installing dev dependencies ..."
    .venv/bin/pip install -r requirements-dev.txt
else
    echo "Installing runtime dependencies ..."
    .venv/bin/pip install -r requirements.txt
fi

echo
echo "Setup complete."
echo "  Run the game:        ./run.sh"
echo "  Or activate venv:    source .venv/bin/activate"
