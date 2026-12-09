#!/usr/bin/env bash
# ==============================================================================
# Build script for Poppler pdf_fuzzer (Magma PDF002 / CVE-2019-9959)
# Evaluated in Magma, Halo, PBFuzz
# ==============================================================================
set -euo pipefail

MODE="${1:-all}"  # "pass1", "distance", "pass2", or "all"
if [ "$MODE" = "all" ]; then
    case "${FUZZER_NAME:-}" in dafl|fishfuzz|windranger) MODE="pass2";; esac
fi
SRC_DIR="${SRC_DIR:-/src/pdf002}"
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

# Apply PDF002 bug patch if not already applied
if ! grep -q 'MAGMA_LOG("PDF002"' poppler/JPEG2000Stream.cc 2>/dev/null; then
    echo "[*] Applying PDF002.patch..."
    patch -p1 < /tmp/recipe/pdf002.patch || git apply /tmp/recipe/pdf002.patch
fi

# Locate exact line of MAGMA_LOG in JPEG2000Stream.cc
TARGET_LINE=$(grep -n 'MAGMA_LOG("PDF002"' poppler/JPEG2000Stream.cc | head -n 1 | cut -d: -f1)
echo "JPEG2000Stream.cc:$TARGET_LINE" > "$WORK_DIR/BBtargets.txt"
echo "poppler/JPEG2000Stream.cc:$TARGET_LINE" >> "$WORK_DIR/BBtargets.txt"
echo "[*] Target line set to JPEG2000Stream.cc:$TARGET_LINE"

# Magma inline stubs via header include
MAGMA_CFLAGS="-include /tmp/recipe/magma_stub.h"

if [ "$MODE" = "pass1" ] || [ "$MODE" = "all" ]; then
    echo "[*] Starting Pass 1: CFG / CallGraph Extraction for pdf002..."
    rm -rf build_pass1
    mkdir -p build_pass1
    cd build_pass1

    ADDITIONAL="-targets=$WORK_DIR/BBtargets.txt -outdir=$WORK_DIR -flto -fuse-ld=gold -Wl,-plugin-opt=save-temps"
    export CFLAGS="-O1 -g -fno-inline $MAGMA_CFLAGS $ADDITIONAL"
    export CXXFLAGS="-O1 -g -fno-inline $MAGMA_CFLAGS $ADDITIONAL"

    cmake .. -G "Unix Makefiles" \
        -DCMAKE_C_COMPILER="$CC" -DCMAKE_CXX_COMPILER="$CXX" \
        -DCMAKE_C_FLAGS="$CFLAGS" -DCMAKE_CXX_FLAGS="$CXXFLAGS" \
        -DFREETYPE_LIBRARY=/usr/lib/x86_64-linux-gnu/libfreetype.so \
        -DJPEG_LIBRARY=/usr/lib/x86_64-linux-gnu/libjpeg.so -DJPEG_INCLUDE_DIR=/usr/include \
        -DZLIB_LIBRARY=/usr/lib/x86_64-linux-gnu/libz.so -DZLIB_INCLUDE_DIR=/usr/include \
        -DPNG_LIBRARY=/usr/lib/x86_64-linux-gnu/libpng.so -DPNG_PNG_INCLUDE_DIR=/usr/include \
        -DTIFF_LIBRARY=/usr/lib/x86_64-linux-gnu/libtiff.so -DTIFF_INCLUDE_DIR=/usr/include/x86_64-linux-gnu \
        -DOpenJPEG_DIR=/usr/lib/x86_64-linux-gnu/openjpeg-2.4 \
        -DICONV_LIBRARIES=/usr/lib/x86_64-linux-gnu/libc.so \
        -DBUILD_SHARED_LIBS=OFF \
        -DENABLE_LIBPNG=ON -DENABLE_LIBTIFF=ON -DENABLE_LIBJPEG=ON -DENABLE_SPLASH=ON \
        -DENABLE_UTILS=OFF -DWITH_Cairo=OFF -DENABLE_CMS=none -DENABLE_LIBCURL=OFF \
        -DENABLE_GLIB=OFF -DENABLE_QT5=OFF -DFONT_CONFIGURATION=generic
    make -j"$(nproc)" poppler poppler-cpp

    echo "[*] Compiling pdf_fuzzer harness with driver for Pass 1..."
    $CXX $CXXFLAGS -std=c++11 \
        -I"$SRC_DIR/cpp" -I"$SRC_DIR/build_pass1/cpp" -I"$SRC_DIR" \
        /tmp/recipe/pdf_fuzzer.cc /tmp/recipe/afl_driver.cpp \
        -o "$SRC_DIR/build_pass1/pdf_fuzzer" \
        cpp/libpoppler-cpp.a libpoppler.a \
        -ljpeg -lopenjp2 -lpng -ltiff -lfreetype -lpthread -lm -lz
    cp "$SRC_DIR/build_pass1/pdf_fuzzer"* "$SRC_DIR/" 2>/dev/null || true

    echo "[*] Pass 1 complete. Graphs generated in $WORK_DIR"
fi

if [ "$MODE" = "distance" ] || [ "$MODE" = "all" ]; then
    cd "$SRC_DIR"
    if [ -n "${AFLGO:-}" ] && [ -f "$AFLGO/distance/gen_distance_fast.py" ]; then
        echo "[*] Calculating distances using AFLGo ($AFLGO)..."
        if [ -f "$WORK_DIR/BBcalls.txt" ]; then
            awk -F',' 'NF==2 && $1!="" && $2!=""' "$WORK_DIR/BBcalls.txt" > "$WORK_DIR/BBcalls.txt.clean" && mv "$WORK_DIR/BBcalls.txt.clean" "$WORK_DIR/BBcalls.txt"
        fi
        if [ -f "$SRC_DIR/build_pass1/pdf_fuzzer.0.0.preopt.bc" ]; then
            python3 "$AFLGO/distance/gen_distance_fast.py" "$SRC_DIR/build_pass1" "$WORK_DIR" pdf_fuzzer
        else
            python3 "$AFLGO/distance/gen_distance_fast.py" "$SRC_DIR" "$WORK_DIR" pdf_fuzzer
        fi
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
    echo "[*] Starting Pass 2: Binary Instrumentation for pdf002..."
    rm -rf "$SRC_DIR/build_pass2"
    mkdir -p "$SRC_DIR/build_pass2"
    cd "$SRC_DIR/build_pass2"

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
    export CXXFLAGS="-O1 -g -fno-inline -fsanitize=address $MAGMA_CFLAGS $DISTANCE_FLAG $FISHFUZZ_FLAGS"

    CMAKE_PLATFORM_FLAGS=()
    if [ "${FUZZER_NAME:-}" = "fishfuzz" ]; then
        CMAKE_PLATFORM_FLAGS=(-DHAVE_DIRENT_H=1 -DHAVE_STRTOK_R=1
            -DHAVE_STDLIB_H=1 -DHAVE_UNISTD_H=1 -DHAVE_FCNTL_H=1
            -DHAVE_SYS_STAT_H=1 -DHAVE_SYS_MMAN_H=1 -DHAVE_DLFCN_H=1
            -DCMAKE_HAVE_LIBC_PTHREAD=1)
    fi

    cmake .. -G "Unix Makefiles" \
        -DCMAKE_C_COMPILER="$CC" -DCMAKE_CXX_COMPILER="$CXX" \
        -DCMAKE_C_FLAGS="$CFLAGS" -DCMAKE_CXX_FLAGS="$CXXFLAGS" \
        -DFREETYPE_LIBRARY=/usr/lib/x86_64-linux-gnu/libfreetype.so \
        -DJPEG_LIBRARY=/usr/lib/x86_64-linux-gnu/libjpeg.so -DJPEG_INCLUDE_DIR=/usr/include \
        -DZLIB_LIBRARY=/usr/lib/x86_64-linux-gnu/libz.so -DZLIB_INCLUDE_DIR=/usr/include \
        -DPNG_LIBRARY=/usr/lib/x86_64-linux-gnu/libpng.so -DPNG_PNG_INCLUDE_DIR=/usr/include \
        -DTIFF_LIBRARY=/usr/lib/x86_64-linux-gnu/libtiff.so -DTIFF_INCLUDE_DIR=/usr/include/x86_64-linux-gnu \
        -DOpenJPEG_DIR=/usr/lib/x86_64-linux-gnu/openjpeg-2.4 \
        -DICONV_LIBRARIES=/usr/lib/x86_64-linux-gnu/libc.so \
        "${CMAKE_PLATFORM_FLAGS[@]}" \
        -DBUILD_SHARED_LIBS=OFF \
        -DENABLE_LIBPNG=ON -DENABLE_LIBTIFF=ON -DENABLE_LIBJPEG=ON -DENABLE_SPLASH=ON \
        -DENABLE_UTILS=OFF -DWITH_Cairo=OFF -DENABLE_CMS=none -DENABLE_LIBCURL=OFF \
        -DENABLE_GLIB=OFF -DENABLE_QT5=OFF -DFONT_CONFIGURATION=generic
    make -j"$(nproc)" poppler poppler-cpp

    echo "[*] Compiling final instrumented binary pdf002..."
    $CXX $CXXFLAGS -std=c++11 \
        -I"$SRC_DIR/cpp" -I"$SRC_DIR/build_pass2/cpp" -I"$SRC_DIR" \
        /tmp/recipe/pdf_fuzzer.cc /tmp/recipe/afl_driver.cpp \
        -o "$OUT_DIR/pdf002" \
        cpp/libpoppler-cpp.a libpoppler.a \
        -ljpeg -lopenjp2 -lpng -ltiff -lfreetype -lpthread -lm -lz

    echo "[+] Successfully built instrumented binary: $OUT_DIR/pdf002"
    # Binary-level verification: the pass can silently attach no distance even
    # when distance.cfg.txt is non-empty (name mismatch), so check the artifact.
    if [[ "${FUZZER_NAME:-}" == aflgo_* ]]; then
        DIST_WRITES=$(objdump -d "$OUT_DIR/pdf002" 2>/dev/null | grep -cE '0x1000[048]\(' || true)
        if [ "${DIST_WRITES:-0}" -eq 0 ]; then
            echo "[!] ERROR: no AFLGo distance-map writes in $OUT_DIR/pdf002; directed fuzzing would be a silent no-op." >&2
            exit 1
        fi
        echo "[+] AFLGo distance instrumentation verified in $OUT_DIR/pdf002: ${DIST_WRITES} distance-map writes."
    fi
fi
