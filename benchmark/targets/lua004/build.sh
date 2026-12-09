#!/usr/bin/env bash
# ==============================================================================
# Build script for Lua 5.4.0 (Magma LUA004 / CVE-2020-15945)
# Evaluated in Magma, PBFuzz
# ==============================================================================
set -euo pipefail

MODE="${1:-all}"  # "pass1", "distance", "pass2", or "all"
if [ "$MODE" = "all" ]; then
    case "${FUZZER_NAME:-}" in dafl|fishfuzz|windranger) MODE="pass2";; esac
fi
SRC_DIR="${SRC_DIR:-/src/lua004}"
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

# Apply LUA004 patch if not already applied
if ! grep -q 'MAGMA_LOG("LUA004"' ldebug.c 2>/dev/null; then
    echo "[*] Applying LUA004.patch..."
    patch -p1 < /tmp/recipe/lua004.patch || git apply /tmp/recipe/lua004.patch
fi

# Locate exact line of MAGMA_LOG in ldebug.c
TARGET_LINE=$(grep -n 'MAGMA_LOG("LUA004"' ldebug.c | head -n 1 | cut -d: -f1)
echo "ldebug.c:$TARGET_LINE" > "$WORK_DIR/BBtargets.txt"
echo "[*] Target line set to ldebug.c:$TARGET_LINE"

# Magma inline stubs via header include
MAGMA_CFLAGS="-include /tmp/recipe/magma_stub.h"

# Patch makefile to allow CC and CFLAGS overrides and use CFLAGS in linker
sed -i 's/^CC=/CC?=/g' makefile
sed -i 's/^CFLAGS=/CFLAGS+=/g' makefile
sed -i 's/-march=native//g' makefile
sed -i 's/^MYLDFLAGS=.*/MYLDFLAGS= \$(CFLAGS) -Wl,-E/g' makefile

if [ "$MODE" = "pass1" ] || [ "$MODE" = "all" ]; then
    echo "[*] Starting Pass 1: CFG / CallGraph Extraction for lua004..."
    make clean 2>/dev/null || true

    ADDITIONAL="-targets=$WORK_DIR/BBtargets.txt -outdir=$WORK_DIR -flto -fuse-ld=gold -Wl,-plugin-opt=save-temps"
    export CFLAGS="-O1 -g -fno-inline $MAGMA_CFLAGS $ADDITIONAL"

    make -j"$(nproc)" liblua.a
    make -j"$(nproc)" lua
    echo "[*] Pass 1 complete. Graphs generated in $WORK_DIR"
fi

if [ "$MODE" = "distance" ] || [ "$MODE" = "all" ]; then
    if [ -n "${AFLGO:-}" ] && [ -f "$AFLGO/distance/gen_distance_fast.py" ]; then
        echo "[*] Calculating distances using AFLGo ($AFLGO)..."
        if [ -f "$WORK_DIR/BBcalls.txt" ]; then
            awk -F',' 'NF==2 && $1!="" && $2!=""' "$WORK_DIR/BBcalls.txt" > "$WORK_DIR/BBcalls.txt.clean" && mv "$WORK_DIR/BBcalls.txt.clean" "$WORK_DIR/BBcalls.txt"
        fi
        python3 "$AFLGO/distance/gen_distance_fast.py" "$SRC_DIR" "$WORK_DIR" lua
        echo "[*] Distance calculation complete: $WORK_DIR/distance.cfg.txt"
        # --- AFLGo instrumentation guard ------------------------------------------
        # A silent loss of distance instrumentation turns AFLGo into plain AFL: that
        # is exactly what happened when Pass 2 could not match the distance keys
        if [[ "${FUZZER_NAME:-}" == aflgo_* ]]; then
            python3 - "$WORK_DIR" <<'AFLGO_CHECK'
import pathlib, sys
work = pathlib.Path(sys.argv[1])
names = {l.strip().rstrip(':') for l in open(work / 'BBnames.txt', errors='ignore') if l.strip()}
keys = {l.split(',')[0].strip().rstrip(':') for l in open(work / 'distance.cfg.txt', errors='ignore') if l.strip()}
hit = len(names & keys)
print("[+] AFLGo distance keys matched to BB names: %d (keys=%d, blocks=%d)" % (hit, len(keys), len(names)))
if not keys:
    sys.exit("[!] ERROR: distance.cfg.txt is empty -> directed instrumentation would be a no-op.")
if hit == 0:
    sys.exit("[!] ERROR: no distance key matches any BB name (trailing ':' mismatch?) -> directed instrumentation would be a no-op.")
AFLGO_CHECK
        fi
    fi
fi

if [ "$MODE" = "pass2" ] || [ "$MODE" = "all" ]; then
    echo "[*] Starting Pass 2: Binary Instrumentation for lua004..."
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
    export CFLAGS="-O1 -g -fno-inline -fsanitize=address $MAGMA_CFLAGS $DISTANCE_FLAG $FISHFUZZ_FLAGS"
    make -j"$(nproc)" liblua.a
    make -j"$(nproc)" lua

    cp "$SRC_DIR/lua" "$OUT_DIR/lua004"
    echo "[+] Successfully built instrumented binary: $OUT_DIR/lua004"
    # Binary-level verification: the pass can silently attach no distance even
    # when distance.cfg.txt is non-empty (name mismatch), so check the artifact.
    if [[ "${FUZZER_NAME:-}" == aflgo_* ]]; then
        DIST_WRITES=$(objdump -d "$OUT_DIR/lua004" 2>/dev/null | grep -cE '0x1000[048]\(' || true)
        if [ "${DIST_WRITES:-0}" -eq 0 ]; then
            echo "[!] ERROR: no AFLGo distance-map writes in $OUT_DIR/lua004; directed fuzzing would be a silent no-op." >&2
            exit 1
        fi
        echo "[+] AFLGo distance instrumentation verified in $OUT_DIR/lua004: ${DIST_WRITES} distance-map writes."
    fi
fi
