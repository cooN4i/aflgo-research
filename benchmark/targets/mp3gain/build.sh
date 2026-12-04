#!/usr/bin/env bash
# ==============================================================================
# Build script for mp3gain (CVE-2018-10777)
# Evaluated in UniBench, DAFL, DeepGo
# ==============================================================================
set -euo pipefail

MODE="${1:-all}"  # "pass1", "distance", "pass2", or "all"
if [ "$MODE" = "all" ]; then
    case "${FUZZER_NAME:-}" in dafl|fishfuzz|windranger) MODE="pass2";; esac
fi
SRC_DIR="${SRC_DIR:-/src/mp3gain}"
OUT_DIR="${OUT_DIR:-/out}"
WORK_DIR="${WORK_DIR:-/work}"

export PATH="/usr/lib/llvm-11/bin:${PATH}"
if [ ! -f /usr/bin/opt ] && [ -f /usr/lib/llvm-11/bin/opt ]; then
    ln -sf /usr/lib/llvm-11/bin/opt /usr/bin/opt 2>/dev/null || true
fi

chmod +x /fuzzer/aflgo-mod/distance/distance_calculator/distance.py 2>/dev/null || true
chmod +x /fuzzer/aflgo-orig/distance/distance_calculator/distance.py 2>/dev/null || true

if [ -z "${AFL_PATH:-}" ]; then
    if [ -d "/fuzzer/aflgo-mod/instrument" ]; then export AFL_PATH="/fuzzer/aflgo-mod/instrument"; fi
    if [ -d "/fuzzer/aflgo-orig/instrument" ]; then export AFL_PATH="/fuzzer/aflgo-orig/instrument"; fi
fi

if [ -z "${AFLGO:-}" ]; then
    if [ -d "/fuzzer/aflgo-mod" ]; then export AFLGO="/fuzzer/aflgo-mod"; fi
    if [ -d "/fuzzer/aflgo-orig" ]; then export AFLGO="/fuzzer/aflgo-orig"; fi
fi

export CC="afl-clang-fast"
export CXX="afl-clang-fast++"

mkdir -p "$OUT_DIR" "$WORK_DIR"
cd "$SRC_DIR"

# Allow environment CC and CFLAGS overrides in Makefile, and ensure linking uses CFLAGS
sed -i 's/^CC=/CC?=/g' Makefile
sed -i 's/^CFLAGS=/CFLAGS+=/g' Makefile
sed -i 's/\$(CC) -o mp3gain/\$(CC) \$(CFLAGS) -o mp3gain/g' Makefile

# Target lines for CVE-2018-10777 in apetag.c
cat << 'EOF' > "$WORK_DIR/BBtargets.txt"
apetag.c:341
apetag.c:266
apetag.c:277
EOF

if [ "$MODE" = "pass1" ] || [ "$MODE" = "all" ]; then
    echo "[*] Starting Pass 1: CFG / CallGraph Extraction for mp3gain..."
    make clean 2>/dev/null || true

    ADDITIONAL="-targets=$WORK_DIR/BBtargets.txt -outdir=$WORK_DIR -flto -fuse-ld=gold -Wl,-plugin-opt=save-temps"
    export CFLAGS="-O1 -g -fno-inline -DHAVE_MEMCPY -Wno-error $ADDITIONAL"

    make -j"$(nproc)" mp3gain
    echo "[*] Pass 1 complete. Graphs generated in $WORK_DIR"
fi

if [ "$MODE" = "distance" ] || [ "$MODE" = "all" ]; then
    if [ -n "${AFLGO:-}" ] && [ -f "$AFLGO/distance/gen_distance_fast.py" ]; then
        echo "[*] Calculating distances using AFLGo ($AFLGO)..."
        if [ -f "$WORK_DIR/BBcalls.txt" ]; then
            awk -F',' 'NF==2 && $1!="" && $2!=""' "$WORK_DIR/BBcalls.txt" > "$WORK_DIR/BBcalls.txt.clean" && mv "$WORK_DIR/BBcalls.txt.clean" "$WORK_DIR/BBcalls.txt"
        fi
        python3 "$AFLGO/distance/gen_distance_fast.py" "$SRC_DIR" "$WORK_DIR" mp3gain
        echo "[*] Distance calculation complete: $WORK_DIR/distance.cfg.txt"
    fi
fi

if [ "$MODE" = "pass2" ] || [ "$MODE" = "all" ]; then
    echo "[*] Starting Pass 2: Binary Instrumentation for mp3gain..."
    make clean 2>/dev/null || true

    DISTANCE_FILE="$WORK_DIR/distance.cfg.txt"
    if [ ! -f "$DISTANCE_FILE" ]; then
        echo "[!] Warning: $DISTANCE_FILE not found. Creating empty distance file."
        touch "$DISTANCE_FILE"
    fi

    DISTANCE_FLAG=""
    if [[ "${FUZZER_NAME:-}" == aflgo_* ]]; then DISTANCE_FLAG="-distance=$DISTANCE_FILE"; fi
    FISHFUZZ_FLAGS=""
    if [ "${FUZZER_NAME:-}" = "fishfuzz" ]; then FISHFUZZ_FLAGS="-pmode=conly -outdir=$WORK_DIR"; fi
    export CFLAGS="-O1 -g -fno-inline -fsanitize=address -DHAVE_MEMCPY -Wno-error $DISTANCE_FLAG $FISHFUZZ_FLAGS"
    make -j"$(nproc)" mp3gain

    cp "$SRC_DIR/mp3gain" "$OUT_DIR/mp3gain"
    echo "[+] Successfully built instrumented binary: $OUT_DIR/mp3gain"
fi
