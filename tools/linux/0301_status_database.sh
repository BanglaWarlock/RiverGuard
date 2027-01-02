#!/usr/bin/env bash
# RiverGuard - MongoDB container status.
# Use sudo only if this user cannot talk to Docker directly.
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then DOCKER="sudo docker"; sudo -v || exit 1; fi

$DOCKER ps -a --filter "name=^riverguard-mongo$" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
echo ""
$DOCKER network ls --filter "name=^riverguard-docker-network$" --format "network: {{.Name}}"
echo ""
echo "Not listed = not created. 'Exited' = created but stopped."
