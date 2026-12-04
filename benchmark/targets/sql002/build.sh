#!/usr/bin/env bash
# ==============================================================================
# Build script for SQLite sqlite3_fuzz (Magma SQL002 / CVE-2019-20218)
# ==============================================================================
set -euo pipefail

MODE="${1:-all}"  # "pass1", "distance", "pass2", or "all"
if [ "$MODE" = "all" ]; then
    case "${FUZZER_NAME:-}" in dafl|fishfuzz|windranger) MODE="pass2";; esac
fi
SRC_DIR="${SRC_DIR:-/src/sql002}"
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

# 1. Apply bug patch to SQLite src/ before generating amalgamation
if ! grep -q 'MAGMA_LOG("SQL002"' src/select.c 2>/dev/null; then
    echo "[*] Applying SQL002.patch..."
    patch -p1 < /tmp/recipe/sql002.patch || git apply /tmp/recipe/sql002.patch
fi

# 2. Configure SQLite if Makefile does not exist
if [ ! -f Makefile ]; then
    echo "[*] Configuring SQLite 3.30.1..."
    CC=clang CXX=clang++ ./configure --disable-shared --enable-rtree
fi

# 3. Generate amalgamation sqlite3.c containing the patch
if [ ! -f sqlite3.c ] || [ ! -f sqlite3.h ]; then
    echo "[*] Generating sqlite3.c amalgamation..."
    make clean 2>/dev/null || true
    CC=gcc CXX=g++ make sqlite3.c
fi

# 4. Locate target line inside sqlite3.c
TARGET_LINE=$(grep -n 'MAGMA_LOG("SQL002"' sqlite3.c | head -n 1 | cut -d: -f1)
echo "sqlite3.c:$TARGET_LINE" > "$WORK_DIR/BBtargets.txt"
echo "[*] Target line set to sqlite3.c:$TARGET_LINE"

# Magma inline stubs via header include
MAGMA_CFLAGS="-include /tmp/recipe/magma_stub.h"
SQLITE_OPTS="-DSQLITE_MAX_LENGTH=128000000 -DSQLITE_MAX_SQL_LENGTH=128000000 -DSQLITE_MAX_MEMORY=25000000 -DSQLITE_PRINTF_PRECISION_LIMIT=1048576 -DSQLITE_DEBUG=1 -DSQLITE_MAX_PAGE_COUNT=16384 -DSQLITE_ENABLE_RTREE"

if [ "$MODE" = "pass1" ] || [ "$MODE" = "all" ]; then
    echo "[*] Starting Pass 1: CFG / CallGraph Extraction for sql002..."
    rm -f "$SRC_DIR/sqlite3_fuzz" "$SRC_DIR/sqlite3_fuzz.0.0.preopt.bc"

    ADDITIONAL="-targets=$WORK_DIR/BBtargets.txt -outdir=$WORK_DIR -flto -fuse-ld=gold -Wl,-plugin-opt=save-temps"
    export CFLAGS="-O1 -g -fno-inline $SQLITE_OPTS $MAGMA_CFLAGS $ADDITIONAL"
    export CXXFLAGS="-O1 -g -fno-inline $SQLITE_OPTS $MAGMA_CFLAGS $ADDITIONAL"

    $CXX $CXXFLAGS -I. \
        -x c test/ossfuzz.c -x c sqlite3.c -x c++ /tmp/recipe/afl_driver.cpp \
        -o "$SRC_DIR/sqlite3_fuzz" \
        -pthread -ldl -lm

    echo "[*] Pass 1 complete. Graphs generated in $WORK_DIR"
fi

if [ "$MODE" = "distance" ] || [ "$MODE" = "all" ]; then
    if [ -n "${AFLGO:-}" ] && [ -f "$AFLGO/distance/gen_distance_fast.py" ]; then
        echo "[*] Calculating distances using AFLGo ($AFLGO)..."
        if [ -f "$WORK_DIR/BBcalls.txt" ]; then
            awk -F',' 'NF==2 && $1!="" && $2!=""' "$WORK_DIR/BBcalls.txt" > "$WORK_DIR/BBcalls.txt.clean" && mv "$WORK_DIR/BBcalls.txt.clean" "$WORK_DIR/BBcalls.txt"
        fi
        python3 "$AFLGO/distance/gen_distance_fast.py" "$SRC_DIR" "$WORK_DIR" sqlite3_fuzz
        echo "[*] Distance calculation complete: $WORK_DIR/distance.cfg.txt"
    fi
fi

if [ "$MODE" = "pass2" ] || [ "$MODE" = "all" ]; then
    echo "[*] Starting Pass 2: Binary Instrumentation for sql002..."
    rm -f "$SRC_DIR/sqlite3_fuzz"

    DISTANCE_FILE="$WORK_DIR/distance.cfg.txt"
    if [ ! -f "$DISTANCE_FILE" ]; then
        echo "[!] Warning: $DISTANCE_FILE not found. Creating empty distance file."
        touch "$DISTANCE_FILE"
    fi

    DISTANCE_FLAG=""
    if [[ "${FUZZER_NAME:-}" == aflgo_* ]]; then DISTANCE_FLAG="-distance=$DISTANCE_FILE"; fi
    FISHFUZZ_FLAGS=""
    if [ "${FUZZER_NAME:-}" = "fishfuzz" ]; then FISHFUZZ_FLAGS="-pmode=conly -outdir=$WORK_DIR"; fi
    export CFLAGS="-O1 -g -fno-inline -fsanitize=address $SQLITE_OPTS $MAGMA_CFLAGS $DISTANCE_FLAG $FISHFUZZ_FLAGS"
    export CXXFLAGS="-O1 -g -fno-inline -fsanitize=address $SQLITE_OPTS $MAGMA_CFLAGS $DISTANCE_FLAG $FISHFUZZ_FLAGS"

    $CXX $CXXFLAGS -I. \
        -x c test/ossfuzz.c -x c sqlite3.c -x c++ /tmp/recipe/afl_driver.cpp \
        -o "$OUT_DIR/sql002" \
        -pthread -ldl -lm

    echo "[+] Successfully built instrumented binary: $OUT_DIR/sql002"
fi
