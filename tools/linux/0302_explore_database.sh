#!/usr/bin/env bash
# RiverGuard - temporary web UI for the database (mongo-express).
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

if ! $DOCKER ps --filter "name=^riverguard-mongo$" --filter "status=running" --format "{{.Names}}" | grep -qx "riverguard-mongo"; then
    echo "[mongo-ui] riverguard-mongo is not running - start it first."
    exit 1
fi

$DOCKER rm -f mongo-ui >/dev/null 2>&1 || true
trap '$DOCKER rm -f mongo-ui >/dev/null 2>&1 || true' EXIT

echo "[mongo-ui] Starting temporary mongo-express container..."
$DOCKER run -d --name mongo-ui \
    --network riverguard-docker-network \
    -p 8081:8081 \
    --add-host "mongo:host-gateway" \
    -e ME_CONFIG_MONGODB_SERVER=riverguard-mongo \
    -e ME_CONFIG_BASICAUTH_USERNAME=admin \
    -e ME_CONFIG_BASICAUTH_PASSWORD=pass \
    mongo-express >/dev/null || { echo "[mongo-ui] Failed to start the container."; exit 1; }

echo "[mongo-ui] Waiting for the UI to be ready..."
READY=0
for i in $(seq 1 45); do
    sleep 2
    if $DOCKER logs mongo-ui 2>&1 | grep -q "listening at"; then
        READY=1
        break
    fi
done

if [[ "$READY" -ne 1 ]]; then
    echo "[mongo-ui] UI did not become ready - showing logs:"
    $DOCKER logs mongo-ui
    exit 1
fi

if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "http://localhost:8081" >/dev/null 2>&1 &
fi

echo ""
echo "[mongo-ui] UI ready at http://localhost:8081"
echo "[mongo-ui] Login: admin / pass"
echo "[mongo-ui] Browse the database, then press Enter HERE when done -"
echo "[mongo-ui] the UI container will be removed."
echo ""
read -r

echo "[mongo-ui] Cleaning up..."
$DOCKER rm -f mongo-ui >/dev/null 2>&1 || true
trap - EXIT
echo "[mongo-ui] Done - UI removed. Database still running."
