#!/bin/bash
# L3 scenario: a PCF reply that reaches the SMF after its transaction is gone (revisao-codigo item 23).
#
# The SBI client wait is 10 s and the connection deadline 11 s (open5gs lib/app/ogs-config.c:366-369), so a reply
# delayed by 10.4 s lands in between. Only PCF -> SMF traffic is delayed, and only after the UE's first session, so that
# the connection already exists. Then the UE asks for a second session, which UERANSIM sends about 16 s later.
# Adapted from notes/experiencias/2026-11-05-resposta-tardia/medir.sh.
#
# Use (from lab/, with COMPOSE_FILE set for the arm): late-reply.sh <output folder> <SMF's SBI address> <SMF service>
# Writes <output folder>/result (key=value) and the logs. Leaves the lab down.
set -u
OUT=$1 SMF_SBI=$2 SMF_SERVICE=$3
IMAGE=core-simplified/open5gs:box
IMSI=imsi-999700000000001
mkdir -p "$OUT"

clean() { sed -E 's/\x1b\[[0-9;]*m//g'; }
tc_pcf() { docker run --rm --net "container:$(docker compose ps -q pcf)" --cap-add NET_ADMIN --entrypoint tc "$IMAGE" "$@"; }

COMPOSE_FILE=docker-compose.yml docker compose down --remove-orphans >/dev/null 2>&1
docker compose up -d >/dev/null 2>&1
sleep 12
START=$(date -u +%Y-%m-%dT%H:%M:%SZ)
./scripts/add-subscriber.sh >/dev/null 2>&1

waited=0
until docker compose logs --no-log-prefix --since "$START" ue 2>/dev/null | grep -q 'PDU Session establishment is successful'; do
    waited=$((waited + 1))
    [ "$waited" -gt 60 ] && break
    sleep 1
done
sleep 5

tc_pcf qdisc add dev eth0 root handle 1: prio
tc_pcf qdisc add dev eth0 parent 1:3 handle 30: netem delay 10400ms
tc_pcf filter add dev eth0 protocol ip parent 1:0 prio 1 u32 match ip dst "$SMF_SBI/32" flowid 1:3

T0=$(date -u +%Y-%m-%dT%H:%M:%SZ)
docker compose exec -T ue nr-cli "$IMSI" -e "ps-establish IPv4 --sst 1 --dnn internet" > "$OUT/cli.txt" 2>&1
for _ in $(seq 1 45); do
    [ "$(docker compose ps -a --format '{{.State}}' "$SMF_SERVICE")" != running ] && break
    docker compose logs --no-log-prefix --since "$T0" "$SMF_SERVICE" 2>/dev/null | grep -q 'already been removed' && break
    sleep 1
done
sleep 3

tc_pcf -s qdisc show dev eth0 > "$OUT/tc.txt" 2>&1
docker compose logs --no-log-prefix "$SMF_SERVICE" 2>/dev/null | clean > "$OUT/$SMF_SERVICE.log"
docker compose logs --no-log-prefix --since "$T0" "$SMF_SERVICE" 2>/dev/null | clean > "$OUT/$SMF_SERVICE-after.log"
{
    echo "first_session_waited=$waited"
    echo "state=$(docker compose ps -a --format '{{.State}}' "$SMF_SERVICE")"
    echo "starts=$(grep -c 'initialize...done' "$OUT/$SMF_SERVICE.log")"
    echo "delayed_packets=$(grep -A1 netem "$OUT/tc.txt" | grep -o 'Sent [0-9]* bytes [0-9]* pkt' | grep -o '[0-9]* pkt' | grep -o '[0-9]*')"
    echo "dropped_late_replies=$(grep -c 'already been removed' "$OUT/$SMF_SERVICE-after.log")"
    echo "fatal_lines=$(grep -c -E 'FATAL|should not be reached' "$OUT/$SMF_SERVICE-after.log")"
} > "$OUT/result"

COMPOSE_FILE=docker-compose.yml docker compose down --remove-orphans >/dev/null 2>&1
