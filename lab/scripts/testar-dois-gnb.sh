#!/bin/bash
# Fase 2 (mobilidade), teste de funcionamento da variante dois-gnb: 1 UE, dois gNBs na mesma TA.
#   paging     UE em idle, um ping da rede: quantos Paging e para que gNBs
#   idle       corta o gNB servidor (UDP 4997) com o UE em idle, depois um ping do UE: muda de célula?
#              entra pelo outro gNB com um Service Request?
#   ligado     corta o gNB servidor com o UE em CM-CONNECTED (ping contínuo): o UE cai para idle e volta
#              pelo outro gNB? o gNB antigo fica com o contexto?
# Cada passo fica no .eventos para o analisar-grupo1.py.
#
# Uso (a partir de lab/): [DUAS_TA=1] [VARIANTE=sem-scp] [BRACO=t2] ./scripts/testar-dois-gnb.sh <pasta>   (DUAS_TA: gNB 2 no TAC 2, variante duas-ta)
set -u
OUT=$(realpath -m "$1"); mkdir -p "$OUT"
cd "$(dirname "$0")/.."
VARIANTE=${VARIANTE:-baseline}
F=docker-compose.yml
[ "$VARIANTE" != baseline ] && F=$F:variantes/$VARIANTE/compose.yml${VARIANTE_EXTRA:+:$VARIANTE_EXTRA}
export COMPOSE_FILE=$F:variantes/idle/compose.yml:variantes/dois-gnb/compose.yml${DUAS_TA:+:variantes/duas-ta/compose.yml}
NOME=dois-gnb${DUAS_TA:+-duas-ta}
CORE=$(docker compose config --services | grep -xE 'nrf|scp|amf|smf|upf|ausf|udm|udr|pcf|nssf|bsf' | tr '\n' ' ')
agora() { date +%s.%N; }
marca() { echo "$1 $(agora) $2" >> "$OUT/$NOME.eventos"; }
ue() { docker compose exec -T ue "$@"; }
cli() { docker compose exec -T ue nr-cli imsi-999700000000001 -e "$1" 2>&1; }

COMPOSE_FILE=docker-compose.yml docker compose down --remove-orphans >/dev/null 2>&1
docker compose up --no-start >/dev/null 2>&1
: > "$OUT/$NOME.eventos"
dumpcap -q -i br-n2 -i br-sbi -i br-n4 -i br-n3 -w "$OUT/$NOME.pcapng" >/dev/null 2>&1 &
CAP=$!
sleep 2
docker compose up -d mongodb >/dev/null 2>&1; sleep 3
docker compose exec -T mongodb mongosh --quiet open5gs \
    --eval 'db.amf_contexts.drop(); db.smf_sessions.drop()' >/dev/null 2>&1 || true
docker compose up -d $CORE gnb gnb2 >/dev/null 2>&1
sleep 40
t0=$(agora)
N_UES=1 docker compose up -d ue >/dev/null 2>&1
until docker compose logs ue 2>/dev/null | grep -q "PDU Session establishment is successful"; do sleep 1; done
marca "$t0" registo
sleep 20                                  # o gNB liberta o UE ao fim de 10 s sem tráfego
IF_RAN=$(ue ip -4 -o addr show | awk '$4 ~ /^10\.100\.5\./ { print $2 }')
UE_IP=$(ue ip -4 -o addr show uesimtun0 | awk '{ split($4, a, "/"); print a[1] }')
UPF=$(docker compose ps -q upf)
{ echo "== registo"; cli coverage; cli status; } > "$OUT/$NOME.cli"

serv_ip() {  # IP do gNB servidor: id local da célula (status) -> NCI (coverage) -> gNB
    id=$(cli status | awk -F': ' '/current-cell/ { print $2 }')
    nci=$(cli coverage | awk -v id="[$id]:" '$1 == id { f = 1 } f && /nr-cell-id/ { print $2; exit }')
    case "$nci" in *10) echo 10.100.5.50 ;; *20) echo 10.100.5.51 ;; esac
}
corta() {  # <ip do gNB>: perde 100% do tráfego do UE para esse gNB
    ue tc qdisc add dev "$IF_RAN" root handle 1: prio
    ue tc qdisc add dev "$IF_RAN" parent 1:3 handle 30: netem loss 100%
    ue tc filter add dev "$IF_RAN" parent 1:0 protocol ip u32 match ip dst "$1"/32 flowid 1:3
}
repoe() { ue tc qdisc del dev "$IF_RAN" root 2>/dev/null || true; }

# --- paging ---
t0=$(agora)
docker run --rm --network "container:$UPF" core-simplified/ueransim:v3.3.0 \
    ping -c 1 -W 3 "$UE_IP" >> "$OUT/$NOME.ping" 2>&1 || true
sleep 8
marca "$t0" paging
sleep 15

# --- idle: corta o gNB servidor (o do registo é o que aparece no log), depois uplink ---
SERV=$(serv_ip)
{ echo "== antes do corte em idle: servidor $SERV"; cli status; } >> "$OUT/$NOME.cli"
t0=$(agora)
corta "$SERV"
sleep 10
marca "$t0" "corte-idle-$SERV"
{ echo "== depois do corte em idle ($SERV): servidor $(serv_ip)"; cli status; } >> "$OUT/$NOME.cli"
t0=$(agora)
ue ping -c 3 -W 2 -I uesimtun0 10.45.0.1 >> "$OUT/$NOME.ping" 2>&1 || true
sleep 3
marca "$t0" uplink-depois-do-corte
repoe
sleep 20

# --- ligado: ping contínuo e corta o gNB servidor a meio ---
SERV2=$(serv_ip)
ue sh -c "ping -i 0.5 -c 40 -I uesimtun0 10.45.0.1 > /tmp/ping-ligado 2>&1 &"
sleep 4
t0=$(agora)
corta "$SERV2"
sleep 16
marca "$t0" "corte-ligado-$SERV2"
ue cat /tmp/ping-ligado >> "$OUT/$NOME.ping" 2>&1 || true
{ echo "== depois do corte ligado ($SERV2): servidor $(serv_ip)"; cli status
  for g in gnb gnb2; do echo "-- $g"; docker compose exec -T $g sh -c 'nr-cli $(nr-cli --dump | head -1) -e ue-list' 2>&1; done
} >> "$OUT/$NOME.cli"
repoe
sleep 15
{ echo "== no fim"; for g in gnb gnb2; do echo "-- $g"; docker compose exec -T $g sh -c 'nr-cli $(nr-cli --dump | head -1) -e ue-list' 2>&1; done; } >> "$OUT/$NOME.cli"

kill $CAP; wait $CAP 2>/dev/null || true
mkdir -p "$OUT/$NOME-logs"
for s in amf smf gnb gnb2 ue; do docker compose logs --no-log-prefix --no-color "$s" > "$OUT/$NOME-logs/$s.log" 2>&1; done
COMPOSE_FILE=docker-compose.yml docker compose down --remove-orphans >/dev/null 2>&1
echo "feito: $OUT"
