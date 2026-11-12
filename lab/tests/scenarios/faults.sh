#!/bin/bash
# L3 scenarios: one fault while UEs register and open sessions, or while a UE asks for a new session.
#
#   pause-udm    the UDM is paused for 6 s as the UEs start: registration waits, under the 10 s client wait
#   pause-pcf    the PCF is paused for 12 s as the UEs start: the SMF's request times out, the UEs retry
#   loss-n4      every third IP packet the UPF sends on N4 is lost while the UEs start: PFCP retransmits. Not netem's
#                random loss: with 5 to 8 packets per run, 30% at random loses none in 6% to 17% of the arms
#   restart-pcf  the PCF restarts with a new identity; then a UE asks for a second session
#   nrf-down     the NRF stops; then a UE asks for a second session
#
# Use (from lab/, with COMPOSE_FILE and BRACO set for the arm, and N_UES):
#   faults.sh <output folder> <fault> <service that runs the SMF: smf or amf>
# Writes <output folder>/result (key=value) and the core's logs. Leaves the lab down.
set -u
OUT=$1 FAULT=$2 SMF_SERVICE=$3
N=${N_UES:-3}
IMAGE=core-simplified/open5gs:box
IMSI=imsi-999700000000001
mkdir -p "$OUT"

sessions() { docker compose logs --no-log-prefix ue 2>/dev/null | grep -c 'PDU Session establishment is successful'; }
wait_sessions() {  # <count> <seconds>
    for _ in $(seq 1 "$2"); do
        [ "$(sessions)" -ge "$1" ] && return 0
        sleep 1
    done
    return 1
}
in_netns() {  # <service> <command...>
    local s=$1; shift
    docker run --rm --net "container:$(docker compose ps -q "$s")" --cap-add NET_ADMIN --entrypoint "$1" "$IMAGE" "${@:2}"
}

COMPOSE_FILE=docker-compose.yml docker compose down --remove-orphans >/dev/null 2>&1
CORE=$(docker compose config --services | grep -vx ue | tr '\n' ' ')
docker compose up -d $CORE >/dev/null 2>&1
sleep 20

expected=$N
stopped=""
case "$FAULT" in
pause-udm)
    docker compose pause udm >/dev/null
    docker compose up -d ue >/dev/null 2>&1
    sleep 6
    docker compose unpause udm >/dev/null
    wait_sessions "$expected" 90 ;;
pause-pcf)
    docker compose pause pcf >/dev/null
    docker compose up -d ue >/dev/null 2>&1
    sleep 12
    docker compose unpause pcf >/dev/null
    wait_sessions "$expected" 120 ;;
loss-n4)
    dev=$(in_netns upf ip -o -4 addr show | awk '/10\.100\.4\./ {print $2}')
    in_netns upf tc qdisc add dev "$dev" clsact
    in_netns upf tc filter add dev "$dev" egress protocol ip matchall action gact ok random determ drop 3
    docker compose up -d ue >/dev/null 2>&1
    wait_sessions "$expected" 120
    in_netns upf tc -s filter show dev "$dev" egress > "$OUT/tc.txt" 2>&1 ;;
restart-pcf)
    docker compose up -d ue >/dev/null 2>&1
    wait_sessions "$N" 90
    docker compose restart pcf >/dev/null 2>&1
    sleep 15
    expected=$((N + 1))
    docker compose exec -T ue nr-cli "$IMSI" -e "ps-establish IPv4 --sst 1 --dnn internet" > "$OUT/cli.txt" 2>&1
    wait_sessions "$expected" 60 ;;
nrf-down)
    docker compose up -d ue >/dev/null 2>&1
    wait_sessions "$N" 90
    docker compose stop nrf >/dev/null 2>&1
    stopped=nrf
    sleep 5
    expected=$((N + 1))
    docker compose exec -T ue nr-cli "$IMSI" -e "ps-establish IPv4 --sst 1 --dnn internet" > "$OUT/cli.txt" 2>&1
    wait_sessions "$expected" 60 ;;
*)
    echo "unknown fault $FAULT" >&2; exit 2 ;;
esac
sleep 3

for s in $CORE ue; do
    docker compose logs --no-log-prefix "$s" 2>/dev/null | sed -E 's/\x1b\[[0-9;]*m//g' > "$OUT/$s.log"
done
not_running=$(docker compose ps -a --format '{{.Service}} {{.State}}' | awk -v s="$stopped" '$2 != "running" && $1 != s {print $1}' | tr '\n' ' ')
{
    echo "expected_sessions=$expected"
    echo "sessions=$(sessions)"
    echo "smf_starts=$(grep -c 'initialize...done' "$OUT/$SMF_SERVICE.log")"
    echo "not_running=$not_running"
} > "$OUT/result"
mv "$OUT/ue.log" "$OUT/ue.txt"   # the UE's log is not checked for fatal lines

COMPOSE_FILE=docker-compose.yml docker compose down --remove-orphans >/dev/null 2>&1
