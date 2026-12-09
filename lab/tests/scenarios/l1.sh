#!/bin/bash
# L1 (notes/adr/0005, 0006): Open5GS's own tests on two builds of the fork's working tree.
#   default  meson setup build-default: separate NFs, the test configs as shipped
#   box      meson setup build-box -Dbox=true: the 5GC suites start the boxes, configs without SCP (and mostly without
#            NRF), T2 on
# Each suite runs on its own, and NF processes still running after it are killed and counted: a suite that aborts
# leaves its NFs running, holding the ports of the next one.
#
# The tests need root (an ogstun device) and a MongoDB at localhost, so they run in the build image, in the network
# namespace of a throwaway MongoDB container.
#
# Output, under <out>:
#   version                    git describe of the fork
#   <build>/results            "<suite> <exit status> <NF processes left>" per line
#   <build>/<suite>.txt        meson test output, with the error logs
#   <build>/<suite>.testlog    meson's test log
#   <build>/<suite>.nfs        the NF binaries seen running during the suite (sampled every 0.2 s), one per line: the
#                              NFs log only errors in the tests, so this is the evidence of which boxes ran
#   <build>/configs/           the generated test configs
# The source copy and the builds are deleted at the end, unless KEEP_BUILD=1.
#
# BOX_NO_UDM_REGISTRATION=1 runs the box build's suites with box.no_udm_registration (notes/adr/0010; the fork's
# configs/box-test-config.py).
#
# Use: [BUILDS="default box"] [KEEP_BUILD=1] [BOX_NO_UDM_REGISTRATION=1] l1.sh <out>
set -u
cd "$(dirname "$0")/../.."
OUT=$(realpath -m "$1"); mkdir -p "$OUT"
O=$(cd ../open5gs && pwd)
BUILDS=${BUILDS:-default box}
IMAGEM=bruno/ubuntu-jammy-open5gs-build:latest
MONGO=panic-l1-mongo

docker run --rm -v "$OUT:/out" "$IMAGEM" rm -rf /out/src
mkdir -p "$OUT/src"
(cd "$O" && tar --exclude=./.git --exclude='./build*' -cf - .) | tar -x -C "$OUT/src"
git -C "$O" describe --tags --dirty > "$OUT/version"

docker rm -f -v "$MONGO" >/dev/null 2>&1
docker run -d --name "$MONGO" mongo:8.0 >/dev/null
sleep 5

timeout 3600 docker run --rm --network "container:$MONGO" --cap-add NET_ADMIN --device /dev/net/tun \
    -e BUILDS="$BUILDS" -e OWNER="$(id -u):$(id -g)" -e BOX_NO_UDM_REGISTRATION="${BOX_NO_UDM_REGISTRATION:-}" \
    -v "$OUT:/out" -w /out/src "$IMAGEM" bash -c '
    ip tuntap add name ogstun mode tun
    ip addr add 10.45.0.1/16 dev ogstun
    ip addr add 2001:db8:cafe::1/48 dev ogstun
    ip link set ogstun up
    for b in $BUILDS; do
        mkdir -p /out/$b
        opts=; [ $b = box ] && opts=-Dbox=true
        meson setup build-$b $opts > /out/$b/setup.log 2>&1 || { echo "$b: meson setup failed"; tail -20 /out/$b/setup.log; exit 3; }
        ninja -C build-$b > /out/$b/ninja.log 2>&1 || { echo "$b: build failed"; tail -30 /out/$b/ninja.log; exit 4; }
        mkdir -p /out/$b/configs && cp build-$b/configs/*.yaml /out/$b/configs/
        : > /out/$b/results
        for t in $(meson test -C build-$b --no-rebuild --list 2>/dev/null | sed "s/.* \/ //"); do
            ( while :; do
                  for p in /proc/[0-9]*; do
                      c=$(tr "\0" " " < $p/cmdline 2>/dev/null)
                      case "$c" in /out/src/build-*/src/*) echo "${c%% *}";; esac
                  done
                  sleep 0.2
              done ) > /tmp/nfs.raw &
            watcher=$!
            meson test -C build-$b --no-rebuild --print-errorlogs "$t" > /out/$b/$t.txt 2>&1
            rc=$?
            kill $watcher; wait $watcher 2>/dev/null
            sed "s|.*/||" /tmp/nfs.raw | sort -u > /out/$b/$t.nfs
            cp build-$b/meson-logs/testlog.txt /out/$b/$t.testlog
            n=0
            for p in /proc/[0-9]*; do
                case "$(tr "\0" " " < $p/cmdline 2>/dev/null)" in /out/src/build-*) kill -9 ${p#/proc/} && n=$((n + 1));; esac
            done
            echo "$t $rc $n" >> /out/$b/results
            echo "$b $t exit $rc, left $n"
            sleep 1
        done
    done
    chown -R $OWNER /out' 2>&1 | tee "$OUT/run.log"
rc=${PIPESTATUS[0]}

docker rm -f -v "$MONGO" >/dev/null 2>&1
[ -n "${KEEP_BUILD:-}" ] || docker run --rm -v "$OUT:/out" "$IMAGEM" rm -rf /out/src
exit $rc
