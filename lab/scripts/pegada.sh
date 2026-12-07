#!/bin/sh
# Pegada do core: o que ocupa, sem o correr. É a métrica que mede o que o CPU não mede — código
# adormecido, bibliotecas que se carregam sem se usar, funções que se instalam e não se executam.
#
# Uso: ./scripts/pegada.sh [imagem] > pegada.tsv
#      (por omissão core-simplified/open5gs:v2.8.0; não toca no lab que estiver a correr)
# SRC=<folder>: the sources the image was built from, for the line counts (default: the local clone,
# ../open5gs, which only matches an image built from its current tree)
#
# Por função de rede:
#   linhas     linhas de código em src/<nf>/ no clone local (o que foi compilado para a imagem)
#   binario    tamanho do executável, em bytes
#   libs       soma do tamanho das bibliotecas do Open5GS que o executável carrega (ldd)
#   libs_4g    parte dessas bibliotecas que é só do EPC/4G: Diameter, freeDiameter, S1AP.
#              (A biblioteca GTP não conta: tem também o GTP-U que o UPF usa na interface N3 do 5G.)
#   config     número de parâmetros no ficheiro de configuração do lab: linhas "chave: valor",
#              incluindo as que estão dentro de listas ("- chave: valor"). É uma contagem aproximada.
# No fim: tamanho da imagem e o que nela nunca é executado por um core 5G.
set -e
cd "$(dirname "$0")/.."
IMG=${1:-core-simplified/open5gs:v2.8.0}
SRC=${SRC:-../open5gs}
NFS5G="amf smf upf ausf udm udr pcf bsf nrf nssf scp sepp"
NFS4G="mme hss pcrf sgwc sgwu"

medir() {  # <nome> <binário> <linhas> <ficheiro de configuração>
    config=$(grep -cE '^\s*(- )?[A-Za-z_][A-Za-z0-9_]*:\s*[^ #]' "$4" 2>/dev/null || echo 0)
    docker run --rm --entrypoint sh "$IMG" -c "
        b=/opt/open5gs/bin/$2
        bin=\$(stat -c %s \$b)
        libs=0; libs4g=0
        for l in \$(ldd \$b | awk '/\/opt\/open5gs\/lib/ {print \$3}'); do
            t=\$(stat -L -c %s \$l); libs=\$((libs + t))
            case \$l in *diameter*|*libfd*|*s1ap*) libs4g=\$((libs4g + t));; esac
        done
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' $1 $3 \$bin \$libs \$libs4g $config"
}

printf 'nf\tlinhas\tbinario\tlibs\tlibs_4g\tconfig\n'
for nf in $NFS5G; do
    linhas=$(cat $SRC/src/$nf/*.c $SRC/src/$nf/*.h $SRC/src/$nf/*.cpp 2>/dev/null | wc -l)
    conf=lab/config/open5gs/$nf.yaml; [ -f "config/open5gs/$nf.yaml" ] && conf=config/open5gs/$nf.yaml
    medir "$nf" "open5gs-${nf}d" "$linhas" "$conf"
done

# The boxes, if the image has them. Lines: their NFs', box.c and box.h (in both binaries), and the box's own file
# (before the second box, src/box held only the first box's files)
if docker run --rm --entrypoint sh "$IMG" -c 'test -x /opt/open5gs/bin/open5gs-amfsmfd'; then
    proprio=$(ls $SRC/src/box/*.c $SRC/src/box/*.h | grep -v udm-ausf-udr)
    linhas=$(cat $SRC/src/amf/*.c $SRC/src/amf/*.h $SRC/src/smf/*.c $SRC/src/smf/*.h $proprio | wc -l)
    medir amfsmf open5gs-amfsmfd "$linhas" variantes/acesso-sessao/config/open5gs/amfsmf-ref.yaml
fi
if docker run --rm --entrypoint sh "$IMG" -c 'test -x /opt/open5gs/bin/open5gs-udmausfudrd'; then
    linhas=$(cat $SRC/src/udm/*.c $SRC/src/udm/*.h $SRC/src/ausf/*.c $SRC/src/ausf/*.h $SRC/src/udr/*.c \
                 $SRC/src/udr/*.h $SRC/src/box/box.c $SRC/src/box/box.h $SRC/src/box/udm-ausf-udr.c | wc -l)
    medir udmausfudr open5gs-udmausfudrd "$linhas" variantes/subscriber-security/config/open5gs/udmausfudr.yaml
fi

docker run --rm --entrypoint sh "$IMG" -c "
    t=0; for nf in $NFS4G; do t=\$((t + \$(stat -c %s /opt/open5gs/bin/open5gs-\${nf}d))); done
    echo \"# binários 4G na imagem (nunca executados num core 5G): \$t bytes\"
    echo \"# bibliotecas do Open5GS na imagem: \$(du -sb /opt/open5gs/lib | cut -f1) bytes\""
echo "# imagem $IMG: $(docker image inspect "$IMG" --format '{{.Size}}') bytes"
