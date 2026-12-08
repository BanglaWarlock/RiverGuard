#!/usr/bin/env bash
# RiverGuard - MQTT broker container status.
docker ps -a --filter "name=^riverguard-eclipse$" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
echo ""
docker network ls --filter "name=^riverguard-docker-network$" --format "network: {{.Name}}"
echo ""
echo "Not listed = not created. 'Exited' = created but stopped."
