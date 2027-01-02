#!/usr/bin/env bash
# RiverGuard - start the compose stack on the latest code.
#
#   1. Builds the images FIRST, while the old stack is still running.
#   2. Build worked           -> stops the old stack, starts the new one.
#      Build failed, running  -> the running stack is left alone (still the previous build).
#      Build failed, stopped  -> asks whether to start the PREVIOUS build instead.
#
#   ./0001_start_compose.sh old    skip the build, start the previous images
#
# Exits by itself when everything worked; a non-zero exit code means something went wrong.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

# A zip download drops the executable bit and may carry Windows line endings.
sed -i 's/\r$//' "$SCRIPT_DIR"/*.sh 2>/dev/null || true
chmod +x "$SCRIPT_DIR"/*.sh 2>/dev/null || true

cd "$REPO_ROOT" || exit 1

# Docker must be installed and running. Use sudo only if this user cannot talk to Docker directly.
# "systemctl start" returns once the service is ready.
command -v docker >/dev/null 2>&1 || { echo "[start] Docker is not installed."; exit 1; }
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then
    DOCKER="sudo docker"
    echo "[start] Administrator (sudo) access is needed for Docker - you may be asked for your password."
    sudo -v || exit 1
    if ! $DOCKER info >/dev/null 2>&1; then
        echo "[start] Docker is not running - starting it..."
        sudo systemctl start docker
        $DOCKER info >/dev/null 2>&1 || { echo "[start] Cannot reach Docker."; exit 1; }
    fi
fi

bring_up_old() {
    bash "$SCRIPT_DIR/0002_stop_compose.sh"
    if ! $DOCKER compose up -d --no-build; then
        echo "[start] Could not start the previous build - probably no previous images exist."
        echo "[start] Nothing is running. Fix the build error, then run this script again."
        exit 1
    fi
    echo "[start] stack running on the PREVIOUS build."
    exit 0
}

[[ "${1:-}" == "old" ]] && bring_up_old

echo "[start] Building images - the running stack is not touched yet..."
if ! $DOCKER compose build; then
    echo
    echo "[start] BUILD FAILED - see the error above."
    echo "[start] Usual causes: no internet while a package or base image changed, or a"
    echo "[start] problem in the latest code or requirements."
    if $DOCKER ps --filter "name=^riverguard-api$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-api"; then
        echo "[start] The running stack was NOT touched and keeps using the previous build."
        exit 1
    fi
    echo "[start] The stack is not running."
    ans="n"
    if [[ -t 0 ]]; then
        read -r -p "Start it with the PREVIOUS build instead? [y/N]: " ans
    fi
    if [[ "${ans,,}" == y* ]]; then
        bring_up_old
    fi
    echo "[start] Nothing started."
    exit 1
fi

bash "$SCRIPT_DIR/0002_stop_compose.sh"
if ! $DOCKER compose up -d; then
    echo "[start] docker compose up failed - see above."
    exit 1
fi
echo "[start] stack running on the new build."
