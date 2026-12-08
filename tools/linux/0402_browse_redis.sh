#!/usr/bin/env bash
# RiverGuard - temporary web UI for watching Redis pub/sub activity.
if ! docker ps --filter "name=redis" --filter "status=running" --format "{{.Names}}" | grep -q "redis"; then
    echo "[redis-ui] No Redis is running - start one first (./0400_start_redis.sh, or ./0001_start_compose.sh)."
    exit 1
fi

docker rm -f redis-insight >/dev/null 2>&1 || true
trap 'docker rm -f redis-insight >/dev/null 2>&1 || true' EXIT

echo "[redis-ui] Starting temporary Redis Insight container..."
docker run -d --name redis-insight \
    --network riverguard-docker-network \
    -p 5540:5540 \
    redis/redisinsight:latest >/dev/null || { echo "[redis-ui] Failed to start the container."; exit 1; }

echo "[redis-ui] Waiting for the UI to be ready..."
READY=0
for i in $(seq 1 30); do
    sleep 2
    if curl -fsS -o /dev/null http://localhost:5540 2>/dev/null; then
        READY=1
        break
    fi
done

if [[ "$READY" -ne 1 ]]; then
    echo "[redis-ui] UI did not become ready - showing logs:"
    docker logs redis-insight
    exit 1
fi

if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "http://localhost:5540" >/dev/null 2>&1 &
fi

echo ""
echo "[redis-ui] UI ready at http://localhost:5540"
echo "[redis-ui] First time: 'Add Redis Database' - Host: riverguard-redis  Port: 6379"
echo "[redis-ui] Press Enter HERE when done - the UI container will be removed."
echo ""
read -r

echo "[redis-ui] Cleaning up..."
docker rm -f redis-insight >/dev/null 2>&1 || true
trap - EXIT
echo "[redis-ui] Done - UI removed. Redis server still running."
