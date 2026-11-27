#!/bin/bash
# Fase 2 (mobilidade), M4: custo do handover no core, com o PacketRusher (variante packetrusher).
# 1 UE com sessão, dois gNBs na mesma TA; N handovers Xn e depois N handovers N2, cada um para o outro gNB.
# Um ping de 10 em 10 ms do UE para o UPF (10.45.0.1) corre durante tudo, com a hora de cada resposta (-D),
# para medir a interrupção de cada handover. Cada handover fica no .eventos (para o analisar-grupo1.py).
#
# Uso (a partir de lab/): [N=10] [VARIANTE=sem-scp] [BRACO=t2] ./scripts/medir-handover.sh <pasta>
# Saídas: handover.pcapng, .eventos, .ping (respostas com hora), .controlo (JSON de cada ação), handover-logs/
set -u
OUT=$(realpath -m "$1"); mkdir -p "$OUT"
cd "$(dirname "$0")/.."
N=${N:-10}
VARIANTE=${VARIANTE:-baseline}
F=docker-compose.yml
[ "$VARIANTE" != baseline ] && F=$F:variantes/$VARIANTE/compose.yml${VARIANTE_EXTRA:+:$VARIANTE_EXTRA}
export COMPOSE_FILE=$F:variantes/idle/compose.yml:variantes/packetrusher/compose.yml
NOME=handover
CORE=$(docker compose config --services | grep -xE 'nrf|scp|amf|smf|upf|ausf|udm|udr|pcf|nssf|bsf' | tr '\n' ' ')
GNB=(000101 000102)
agora() { date +%s.%N; }
pr() { docker compose exec -T pr /packetrusher/packetrusher control --socket /tmp/pr.sock "$@" 2>&1; }

COMPOSE_FILE=docker-compose.yml docker compose down --remove-orphans >/dev/null 2>&1
docker compose down --remove-orphans >/dev/null 2>&1
docker compose up --no-start $CORE mongodb pr >/dev/null 2>&1
: > "$OUT/$NOME.eventos"; : > "$OUT/$NOME.controlo"
dumpcap -q -i br-n2 -i br-sbi -i br-n4 -i br-n3 -w "$OUT/$NOME.pcapng" >/dev/null 2>&1 &
CAP=$!
sleep 2
docker compose up -d mongodb >/dev/null 2>&1; sleep 3
docker compose exec -T mongodb mongosh --quiet open5gs \
    --eval 'db.amf_contexts.drop(); db.smf_sessions.drop()' >/dev/null 2>&1 || true
docker compose up -d $CORE >/dev/null 2>&1
sleep 40
t0=$(agora)
docker compose up -d pr >/dev/null 2>&1
sleep 5
pr --ue 1 --action wait --timeout 60s >> "$OUT/$NOME.controlo"
echo "$t0 $(agora) registo" >> "$OUT/$NOME.eventos"
UE_IP=$(docker compose exec -T pr ip -4 -o addr show | awk '$2 ~ /^val/ { split($4, a, "/"); print a[1] }')
echo "UE $UE_IP" >> "$OUT/$NOME.controlo"
sleep 3

docker compose exec -T pr sh -c "ping -D -i 0.01 -W 1 -I $UE_IP 10.45.0.1 > /tmp/ping 2>&1 &"
sleep 3
alvo=1
for tipo in xn ng; do
    for i in $(seq 1 "$N"); do
        t0=$(agora)
        pr --ue 1 --action "$tipo-handover" --target "${GNB[$alvo]}" >> "$OUT/$NOME.controlo"
        sleep 2
        echo "$t0 $(agora) $tipo-$i-${GNB[$alvo]}" >> "$OUT/$NOME.eventos"
        alvo=$((1 - alvo))
        sleep 1
    done
done
sleep 2
docker compose exec -T pr sh -c 'pkill -INT ping; sleep 1; cat /tmp/ping' > "$OUT/$NOME.ping" 2>&1

kill $CAP; wait $CAP 2>/dev/null || true
mkdir -p "$OUT/$NOME-logs"
for s in amf smf upf pr; do docker compose logs --no-log-prefix --no-color "$s" > "$OUT/$NOME-logs/$s.log" 2>&1; done
docker compose down --remove-orphans >/dev/null 2>&1

# Interrupção por handover: respostas em falta (seq) dentro da janela de cada acontecimento
python3 - "$OUT/$NOME" <<'EOF'
import re, sys
base = sys.argv[1]
ev = [l.split() for l in open(base + '.eventos') if l.strip()]
resp = []   # (hora, seq)
for l in open(base + '.ping'):
    m = re.match(r'\[(\d+\.\d+)\].*icmp_seq=(\d+)', l)
    if m:
        resp.append((float(m.group(1)), int(m.group(2))))
resp.sort(key=lambda r: r[1])
print('acontecimento          perdidos  maior lacuna (ms)')
for a, b, nome in ev:
    a, b = float(a), float(b)
    dentro = [r for r in resp if a - 0.5 <= r[0] <= b + 0.5]
    perd, lac = 0, 0.0
    for (t1, s1), (t2, s2) in zip(dentro, dentro[1:]):
        if s2 > s1 + 1:
            perd += s2 - s1 - 1
            lac = max(lac, (t2 - t1) * 1000)
    print(f'{nome:22s} {perd:8d}  {lac:10.1f}')
print(f'respostas: {len(resp)}')
EOF
echo "feito: $OUT"
