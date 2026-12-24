#!/usr/bin/env python3
"""Synthetic 2-path + mandatory-guard verification & ablation harness."""
import shutil
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = Path(r"d:\НИР\scratch\synth_hybrid")
SRC_C = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

__attribute__((noinline)) void bug_sink(const char *tag) {
    volatile char *p = (volatile char *)malloc(8);
    if (p) {
        free((void *)p);
        p[0] = tag[0];
    }
    abort();
}

__attribute__((noinline)) void easy_s3(const unsigned char *buf, size_t n) {
    if (n < 10) return;
    if (buf[4] == 'E' && buf[5] == 'Z') {
        bug_sink("EASY");
    }
}

__attribute__((noinline)) void easy_s2(const unsigned char *buf, size_t n) {
    if (n < 8) return;
    if (buf[3] >= 'a' && buf[3] <= 'z') {
        easy_s3(buf, n);
    }
}

__attribute__((noinline)) void easy_s1(const unsigned char *buf, size_t n) {
    if (n < 6) return;
    if (buf[1] != 0 && buf[2] > 10) {
        easy_s2(buf, n);
    }
}

__attribute__((noinline)) void hard_s3(const unsigned char *buf, size_t n) {
    if (n < 32) return;
    uint32_t k = 0;
    memcpy(&k, buf + 20, 4);
    if (k == 0xCAFEBABEu && strcmp((const char *)(buf + 24), "UNLOCK") == 0) {
        bug_sink("HARD");
    }
}

__attribute__((noinline)) void hard_s2(const unsigned char *buf, size_t n) {
    if (n < 24) return;
    uint32_t k = 0;
    memcpy(&k, buf + 16, 4);
    if (k == 0xDEADBEEFu) {
        hard_s3(buf, n);
    }
}

__attribute__((noinline)) void hard_s1(const unsigned char *buf, size_t n) {
    if (n < 16) return;
    if (memcmp(buf + 1, "MAGIC_HDR_V2", 12) == 0) {
        hard_s2(buf, n);
    }
}

__attribute__((noinline)) void run_branching(const unsigned char *buf, size_t n) {
    if (n < 1) return;
    if (buf[0] == 'A') {
        easy_s1(buf, n);
    } else if (buf[0] == 'B') {
        hard_s1(buf, n);
    } else if (buf[0] == 'C') {
        if (n >= 16 && memcmp(buf + 1, "ZZZZZZZZZZZZ", 12) == 0) {
            volatile int x = 1;
            (void)x;
        }
    }
}

__attribute__((noinline)) void run_mandatory(const unsigned char *buf, size_t n) {
    if (n < 8) return;
    uint32_t magic = 0;
    memcpy(&magic, buf + 1, 4);
    if (magic == 0x5A3C9E17u) {
        if (buf[5] == '!' && buf[6] == '!') {
            bug_sink("MANDATORY");
        }
    }
}

int main(int argc, char **argv) {
    if (argc < 2) return 0;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 0;
    unsigned char buf[128] = {0};
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
#ifdef MANDATORY_ONLY
    run_mandatory(buf, n);
#else
    run_branching(buf, n);
#endif
    return 0;
}
"""


def run(cmd, check=True):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=check)


def build_variant(name, image, extra_env=None, mandatory=False, py_flag=False):
    vdir = BASE / name
    if vdir.exists():
        shutil.rmtree(vdir)
    (vdir / "work").mkdir(parents=True)
    (vdir / "out").mkdir(parents=True)
    (vdir / "src").mkdir(parents=True)
    (vdir / "src" / "bench.c").write_text(SRC_C, encoding="utf-8")

    lines = SRC_C.splitlines()
    tline = next(i for i, l in enumerate(lines, 1) if "abort();" in l)
    (vdir / "work" / "BBtargets.txt").write_text(f"bench.c:{tline}\n", encoding="utf-8")

    mflag = "-DMANDATORY_ONLY" if mandatory else ""
    pflag = "-p" if py_flag else ""
    env_args = []
    for k, v in (extra_env or {}).items():
        env_args += ["-e", f"{k}={v}"]

    build_sh = f"""
set -euo pipefail
export PATH="/usr/lib/llvm-11/bin:$PATH"
ln -sf /usr/lib/llvm-11/bin/opt /usr/bin/opt 2>/dev/null || true
chmod +x "$AFLGO/distance/distance_calculator/distance.py" 2>/dev/null || true
cd /src
afl-clang-fast -O1 -g -fno-inline {mflag} -targets=/work/BBtargets.txt -outdir=/work -flto -fuse-ld=gold -Wl,-plugin-opt=save-temps bench.c -o /out/pass1_bin
python3 "$AFLGO/distance/gen_distance_fast.py" {pflag} /out /work pass1_bin
afl-clang-fast -O1 -g -fno-inline {mflag} -fsanitize=address -distance=/work/distance.cfg.txt bench.c -o /out/target
echo "target=bench.c:{tline}"
"""
    cmd = [
        "docker", "run", "--rm", *env_args,
        "-v", f"{vdir / 'src'}:/src",
        "-v", f"{vdir / 'work'}:/work",
        "-v", f"{vdir / 'out'}:/out",
        image, "bash", "-c", build_sh,
    ]
    r = run(cmd, check=False)
    (vdir / "build.log").write_text(r.stdout + "\n" + r.stderr, encoding="utf-8")
    if r.returncode != 0:
        print(f"[FAIL] {name}:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
        raise SystemExit(1)
    print(f"[OK] Built {name}")
    for l in (r.stdout + r.stderr).splitlines():
        if any(k in l for k in ("Loaded complexities", "Call-graph dominator", "match stats", "Weighting stats", "distance attached", "Sample unmatched", "Mode=")):
            print("  ", l)
    return vdir


def test_strict_fail():
    vdir = BASE / "mod_hybrid"
    work_copy = BASE / "strict_test_work"
    shutil.copytree(vdir / "work", work_copy)
    (work_copy / "BBcomplexities.txt").unlink()
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{vdir / 'out'}:/out:ro",
        "-v", f"{work_copy}:/work",
        "dgf-fuzzer-aflgo_mod:latest",
        "bash", "-c", 'export PATH="/usr/lib/llvm-11/bin:$PATH"; python3 "$AFLGO/distance/gen_distance_fast.py" /out /work pass1_bin',
    ]
    r = run(cmd, check=False)
    print(f"\n=== STRICT FAIL-FAST TEST (no BBcomplexities.txt) === rc={r.returncode}")
    print("  stderr:", (r.stderr.strip().splitlines() or [""])[-1])


def load_dist(path):
    d = {}
    for l in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "," not in l:
            continue
        k, v = l.rsplit(",", 1)
        k = k.strip().rstrip(":")
        val = float(v.strip())
        if k not in d or val < d[k]:
            d[k] = val
    return d


def compare_maps(label, orig_dir, mod_dir):
    o = load_dist(orig_dir / "work" / "distance.cfg.txt")
    m = load_dist(mod_dir / "work" / "distance.cfg.txt")
    common = sorted(set(o) & set(m))
    gt = sum(1 for k in common if m[k] > o[k] + 1e-6)
    lt = sum(1 for k in common if m[k] < o[k] - 1e-6)
    eq = len(common) - gt - lt
    print(f"\n=== MAP DIFF: {label} (orig={len(o)}, mod={len(m)}, common={len(common)}): mod>orig={gt}, mod<orig={lt}, eq={eq} ===")
    for region, lo, hi in [
        ("bug_sink", 6, 15),
        ("easy_s3", 16, 22),
        ("easy_s2", 23, 29),
        ("easy_s1", 30, 36),
        ("hard_s3", 37, 45),
        ("hard_s2", 46, 54),
        ("hard_s1", 55, 61),
        ("run_branching", 62, 74),
        ("run_mandatory", 75, 86),
    ]:
        keys = [k for k in common if k.startswith("bench.c:") and lo <= int(k.split(":")[1]) <= hi]
        if keys:
            avg_o = statistics.mean(o[k] for k in keys)
            avg_m = statistics.mean(m[k] for k in keys)
            print(f"  {region:14s}: n={len(keys):2d} | orig_avg={avg_o:6.3f} | mod_avg={avg_m:6.3f} | delta={avg_m - avg_o:+6.3f}")


def fuzz_once(variant_dir, image, seed_dir, trial_idx, timeout_s=45):
    out_dir = variant_dir / f"fuzz_t{trial_idx}"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    cname = f"synth_{variant_dir.name}_t{trial_idx}_{int(time.time()*1000)%100000}"
    afl_cmd = (
        f"timeout {timeout_s} afl-fuzz -d -m none -t 1000+ -z exp -c 1m "
        f"-i /in -o /out -- /target/target @@ >/dev/null 2>&1 || true"
    )
    cmd = [
        "docker", "run", "--rm", "--name", cname,
        "-m=1g",
        "-e", "AFL_NO_UI=1",
        "-e", "AFL_SKIP_CPUFREQ=1",
        "-e", "AFL_NO_AFFINITY=1",
        "-e", "AFL_I_DONT_CARE_ABOUT_MISSING_CRASHES=1",
        "-e", "AFLGO_DIST_LOG=/out/dist_log.csv",
        "-e", "ASAN_OPTIONS=abort_on_error=1:symbolize=0:detect_leaks=0:use_sigaltstack=0",
        "-v", f"{variant_dir / 'out'}:/target:ro",
        "-v", f"{seed_dir}:/in:ro",
        "-v", f"{out_dir}:/out",
        image, "bash", "-c", afl_cmd,
    ]
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    crash_t = None
    while p.poll() is None:
        crashes = list((out_dir / "crashes").glob("id:*")) if (out_dir / "crashes").exists() else []
        if crashes and crash_t is None:
            crash_t = round(time.time() - t0, 2)
            run(["docker", "stop", cname], check=False)
            break
        time.sleep(0.5)
    p.wait()
    stats = {}
    sf = out_dir / "fuzzer_stats"
    if sf.exists():
        for l in sf.read_text(errors="ignore").splitlines():
            if ":" in l:
                k, v = l.split(":", 1)
                stats[k.strip()] = v.strip()
    dl = out_dir / "dist_log.csv"
    dl_rows = dl.read_text().splitlines()[1:] if dl.exists() else []
    easy_pf, hard_pf = [], []
    for row in dl_rows:
        ps = row.split(",")
        if len(ps) >= 7:
            if "orig:s_a" in ps[1]:
                easy_pf.append((float(ps[2]), float(ps[6])))
            elif "orig:s_b" in ps[1]:
                hard_pf.append((float(ps[2]), float(ps[6])))
    return (variant_dir.name, trial_idx, crash_t, int(stats.get("execs_done", 0)), len(dl_rows), easy_pf[:1], hard_pf[:1])


def main():
    if BASE.exists():
        shutil.rmtree(BASE)
    BASE.mkdir(parents=True)
    seed_dir = BASE / "seeds"
    seed_dir.mkdir()
    (seed_dir / "s_a.bin").write_bytes(b"A" + b"\x00" * 35)
    (seed_dir / "s_b.bin").write_bytes(b"B" + b"\x00" * 35)

    d_van = build_variant("mod_vanilla", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "vanilla"}, py_flag=True)
    d_hyb = build_variant("mod_hybrid", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "hybrid"})
    d_cmp = build_variant("mod_complexity", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "complexity"})
    d_dom = build_variant("mod_dominator", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "dominator"})
    d_both = build_variant("mod_both", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "both"})

    m_hyb = build_variant("mod_mand_hybrid", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "hybrid"}, mandatory=True)
    m_cmp = build_variant("mod_mand_cmp", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "complexity"}, mandatory=True)

    test_strict_fail()

    compare_maps("hybrid vs mod_vanilla (branching)", d_van, d_hyb)
    compare_maps("complexity vs mod_vanilla (branching)", d_van, d_cmp)
    compare_maps("dominator vs mod_vanilla (branching)", d_van, d_dom)
    compare_maps("both vs mod_vanilla (branching)", d_van, d_both)
    m_van = build_variant("mod_mand_vanilla", "dgf-fuzzer-aflgo_mod:latest", {"AFLGO_MOD_MODE": "vanilla"}, mandatory=True, py_flag=True)
    compare_maps("hybrid vs mod_vanilla (MANDATORY)", m_van, m_hyb)
    compare_maps("complexity vs mod_vanilla (MANDATORY)", m_van, m_cmp)

    print("\n=== RUNNING 5x PARALLEL 45s FUZZING TRIALS (c=1m) ===")
    jobs = []
    for name, vdir, img in [
        ("mod_vanilla", d_van, "dgf-fuzzer-aflgo_mod:latest"),
        ("mod_hybrid", d_hyb, "dgf-fuzzer-aflgo_mod:latest"),
        ("mod_complexity", d_cmp, "dgf-fuzzer-aflgo_mod:latest"),
        ("mod_dominator", d_dom, "dgf-fuzzer-aflgo_mod:latest"),
    ]:
        for t in range(1, 6):
            jobs.append((vdir, img, seed_dir, t, 45))

    results = []
    with ThreadPoolExecutor(max_workers=20) as ex:
        for res in ex.map(lambda a: fuzz_once(*a), jobs):
            results.append(res)
            print("  trial:", res)

    print("\n=== SUMMARY ===")
    for name in ("mod_vanilla", "mod_hybrid", "mod_complexity", "mod_dominator"):
        sub = [r for r in results if r[0] == name]
        hits = [r[2] for r in sub if r[2] is not None]
        execs = [r[3] for r in sub]
        med = f"{statistics.median(hits):.2f}s" if hits else "N/A"
        print(f"  {name:16s}: succ={len(hits)}/{len(sub)} med={med} hits={hits} avg_execs={statistics.mean(execs):.0f}")
        for r in sub[:1]:
            if r[5] or r[6]:
                print(f"    sample dist_log: s_a(easy)={r[5]} s_b(hard)={r[6]}")


if __name__ == "__main__":
    main()
