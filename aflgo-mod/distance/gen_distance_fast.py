#!/usr/bin/env python3
"""
Construct CG and calculate distances, similarly to gen_distance_orig.sh.
The distance is parallelized and uses the compiled distance calculation
version by default for unweighted CG / vanilla runs, and the Python Dijkstra
calculator for weighted CFGs.

MODIFIED (Hybrid Simple-Path Model):
- Reads per-block comparison complexity (bits to guess) from BBcomplexities.txt
  (format: bb_name,complexity), emitted by the modified LLVM pass.
- Strictly fails if BBcomplexities.txt is missing or empty (unless
  AFLGO_MOD_MODE=vanilla or AFLGO_STRICT_COMPLEXITY=0).
- Core idea: prefer simpler alternative transitions to the target without
  blocking mandatory paths:
  * Trivial checks (complexity <= 1: e.g. x == 0, x == 1, ptr == NULL) keep
    unit edge cost (1.0).
  * Non-mandatory edges leading toward a target get a graded penalty:
    min(1.0 + alpha * log2(complexity), cap).
  * Mandatory edges (both endpoints strictly dominate a target in the CFG)
    are NEVER penalized (base = 1.0), so the only path to a bug is never
    starved by a magic check or parser guard.
- Supports ablation modes via AFLGO_MOD_MODE:
  * hybrid    (default): non-mandatory complexity penalty (no dom discount unless AFLGO_DOM_DISCOUNT=1)
  * complexity:          complexity penalty on all reaching edges, no dom discount
  * dominator:           no complexity penalty, dominator/shortest-path discounts (0.2 / 0.5)
  * both:                complexity penalty on all reaching edges + dom discount on non-penalized edges
  * vanilla:             unweighted baseline (matches aflgo_orig)
"""
import argparse
import math
import multiprocessing as mp
import os
import re
import subprocess
import sys
import threading
from argparse import ArgumentTypeError as ArgTypeErr
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import networkx as nx
from networkx.algorithms.dominance import immediate_dominators


STEP = 0
STATE_FN = "state-fast"
DOT_DIR_NAME = "dot-files"
CALLGRAPH_NAME = "callgraph.dot"
PROJ_ROOT = Path(__file__).resolve().parent.parent
DIST_BIN = PROJ_ROOT / "distance/distance_calculator/distance.bin"
DIST_PY = PROJ_ROOT / "distance/distance_calculator/distance.py"

MOD_MODE = os.environ.get("AFLGO_MOD_MODE", "hybrid").strip().lower()
COMPLEXITY_ALPHA = float(os.environ.get("AFLGO_COMPLEXITY_ALPHA", "1.25"))
COMPLEXITY_CAP = float(os.environ.get("AFLGO_COMPLEXITY_CAP", "8.0"))
COMPLEXITY_FREE_BITS = float(os.environ.get("AFLGO_COMPLEXITY_FREE_BITS", "4.0"))
USE_CG_WEIGHT = os.environ.get("AFLGO_CG_WEIGHT", "1").strip() != "0"
CG_WEIGHT_ALPHA = float(os.environ.get("AFLGO_CG_ALPHA", "0.25"))
CG_WEIGHT_CAP = float(os.environ.get("AFLGO_CG_CAP", "2.0"))
STRICT_COMPLEXITY = os.environ.get("AFLGO_STRICT_COMPLEXITY", "1").strip() != "0"
DOM_DISCOUNT_ENV = os.environ.get("AFLGO_DOM_DISCOUNT", "").strip()
USE_DOM_DISCOUNT = (
    (DOM_DISCOUNT_ENV != "0")
    if DOM_DISCOUNT_ENV != ""
    else (MOD_MODE in ("dominator", "both"))
)
VALID_MODES = ("hybrid", "complexity", "dominator", "both", "vanilla")


def next_step(args):
    global STEP
    STEP += 1
    fn = args.temporary_directory / STATE_FN
    with fn.open("w") as f:
        print(STEP, file=f)


def get_resume(args):
    fn = args.temporary_directory / STATE_FN
    r = 0
    try:
        with fn.open("r") as f:
            r = int(f.read())
    except FileNotFoundError:
        pass
    return r


def abort(args):
    print(f"Failed in step {STEP}", file=sys.stderr)
    log_p = args.temporary_directory / f"step{STEP}.log"
    print(f"Check {log_p} for more information", file=sys.stderr)
    sys.exit(1)


def remove_repeated_lines(in_path, out_path):
    lines_seen = set()
    with out_path.open("w") as out, in_path.open("r") as in_f:
        for line in in_f.readlines():
            if line not in lines_seen:
                out.write(line)
                lines_seen.add(line)


def merge_callgraphs(dots, outfilepath):
    print(f"({STEP}) Integrating several call-graphs into one.")
    G = nx.DiGraph()
    for dot in dots:
        G.update(nx.DiGraph(nx.drawing.nx_pydot.read_dot(dot)))
    with outfilepath.open("w") as f:
        nx.drawing.nx_pydot.write_dot(G, f)


def opt_callgraph(args, binary):
    print(f"({STEP}) Constructing CG for {binary}..")
    dot_files = args.temporary_directory / DOT_DIR_NAME
    prefix = dot_files / f"{binary.name}"
    cmd = [
        "opt", "-dot-callgraph", f"{binary}",
        "-callgraph-dot-filename-prefix", prefix,
        "-o", "/dev/null",
    ]
    log_p = args.temporary_directory / f"step{STEP}.log"
    with log_p.open("w") as f:
        try:
            subprocess.run(cmd, stderr=f, check=True, cwd=dot_files)
        except subprocess.CalledProcessError:
            abort(args)


def construct_callgraph(args, binaries):
    fuzzer = args.fuzzer_name
    dot_files = args.temporary_directory / DOT_DIR_NAME
    callgraph_out = dot_files / CALLGRAPH_NAME

    if fuzzer:
        tmp = next(args.binaries_directory.glob(f"{fuzzer.name}.0.0.*.bc"))
        binaries = [tmp]

    for binary in binaries:
        opt_callgraph(args, binary)
        temp = dot_files / f"{binary.name}.callgraph.temp.dot"
        callgraph = dot_files / f"{binary.name}.callgraph.dot"
        callgraph.replace(temp)
        remove_repeated_lines(temp, callgraph)
        temp.unlink()

    if fuzzer:
        cg = dot_files / f"{binary.name}.callgraph.dot"
        cg.replace(callgraph_out)
    else:
        callgraphs = dot_files.glob("*.callgraph.dot")
        merge_callgraphs(callgraphs, callgraph_out)
    next_step(args)


def exec_distance_prog(dot, targets, out, names, cg_distance=None,
                       cg_callsites=None, py_version=False):
    prog = DIST_BIN if not py_version else DIST_PY
    cmd = [
        str(prog),
        "-d", str(dot),
        "-t", str(targets),
        "-o", str(out),
        "-n", str(names),
    ]
    if cg_distance is not None and cg_callsites is not None:
        cmd.extend(["-c", str(cg_distance), "-s", str(cg_callsites)])
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)


def dd_cleanup(cfg):
    cmd = fr"""
    awk '!a[$0]++' {cfg} > {cfg}.smaller.dot;
    mv {cfg}.smaller.dot {cfg};
    sed -i s/\\\\\"//g {cfg};
    sed -i 's/\(^\s*[0-9a-zA-Z_]*\):[a-zA-Z0-9]*\( -> \)/\1\2/g' {cfg}
    """
    subprocess.run(cmd, shell=True, check=True)


def merge_distance_files(cfg_cg_path, output):
    with output.open("w") as f:
        for dist in sorted(cfg_cg_path.glob("*.distances.txt")):
            with dist.open("r") as df:
                f.write(df.read())


def normalize_base_bb(bb_name):
    """Normalize 'file.c:123:', 'file.c:123:1', or 'file.c:123' -> 'file.c:123'."""
    parts = bb_name.strip().split(":")
    if len(parts) >= 2:
        return f"{parts[0]}:{parts[1]}"
    return bb_name.strip().rstrip(":")


def load_block_complexities(bbnames_path):
    """Load BBcomplexities.txt into (exact_map, base_map, total_rows).

    No silent fallback to BBnames.txt: when BBcomplexities.txt is missing or
    empty, return empty dicts so the caller can fail fast in strict mode.
    """
    exact = {}
    base = {}
    total_rows = 0
    bbcomplexities_path = bbnames_path.parent / "BBcomplexities.txt"
    if not bbcomplexities_path.exists():
        return exact, base, total_rows

    with bbcomplexities_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or "," not in line:
                continue
            bb_name, raw_comp = line.rsplit(",", 1)
            bb_name = bb_name.strip()
            if not bb_name:
                continue
            try:
                comp = int(raw_comp.strip())
            except ValueError:
                continue
            total_rows += 1
            if comp < 0:
                comp = 0
            exact[bb_name] = max(exact.get(bb_name, 0), comp)
            if bb_name.endswith(":"):
                exact[bb_name[:-1]] = max(exact.get(bb_name[:-1], 0), comp)
            bkey = normalize_base_bb(bb_name)
            base[bkey] = max(base.get(bkey, 0), comp)
    return exact, base, total_rows


def lookup_complexity(bb_full, exact_map, base_map):
    """Return (complexity, match_kind) where match_kind in ('exact', 'base', 'miss')."""
    if not bb_full:
        return 0, "miss"
    if bb_full in exact_map:
        return exact_map[bb_full], "exact"
    stripped = bb_full.rstrip(":")
    if stripped in exact_map:
        return exact_map[stripped], "exact"
    bkey = normalize_base_bb(bb_full)
    if bkey in base_map:
        return base_map[bkey], "base"
    return 0, "miss"


def load_cg_distance(path):
    """Parse callgraph.distance.txt into {function_name: distance}."""
    d = {}
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip().split(",")
            if len(s) >= 2:
                try:
                    d[s[0]] = float(s[1])
                except ValueError:
                    pass
    return d


def load_bbcalls(path):
    """Parse BBcalls.txt into {bb_name: called_function_name}."""
    d = {}
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip().split(",")
            if len(s) >= 2:
                key = s[0].strip().rstrip(":")
                d[key] = s[1].strip()
    return d


def parse_node_mapping(dot_content):
    """Map DOT node identifiers (e.g. Node0x...) to full BB label name
    (e.g. 'file.c:123:' or 'file.c:123:1'), supporting LLVM record labels
    with escaped newlines or port fields like '|{<s0>T|<s1>F}'."""
    node_to_bb = {}
    pattern = re.compile(
        r'^\s*"?([a-zA-Z0-9_]+)"?\s*\[.*?label="\{([^\\|}"]+)',
        re.MULTILINE,
    )
    for m in pattern.finditer(dot_content):
        node_id = m.group(1)
        raw_name = m.group(2).strip()
        if ":" in raw_name:
            node_to_bb[node_id] = raw_name
    return node_to_bb


def resolve_local_targets(node_to_bb, bbcalls_map, cg_dist):
    """Pseudo-targets for a function without an explicit BB target: blocks that
    call the callee with the smallest call-graph distance to the real target."""
    if not bbcalls_map or not cg_dist:
        return set()
    cands = []
    for nid, bb in node_to_bb.items():
        called = bbcalls_map.get(bb.rstrip(":")) or bbcalls_map.get(normalize_base_bb(bb))
        if called in cg_dist:
            cands.append((cg_dist[called], nid))
    if not cands:
        return set()
    min_d = min(d for d, _ in cands)
    return {nid for d, nid in cands if d == min_d}


def parse_cfg_content(content):
    """Return (node_to_bb, edges, DiGraph) parsed from a cleaned CFG dot file."""
    node_to_bb = parse_node_mapping(content)
    edge_pattern = re.compile(
        r'^\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*->\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*(?:\[(.*?)\])?\s*;?\s*$'
    )
    G = nx.DiGraph()
    edges = []
    for line in content.split("\n"):
        m = edge_pattern.match(line)
        if m:
            src, dst = m.group(1), m.group(2)
            G.add_edge(src, dst)
            edges.append((src, dst))
    return node_to_bb, edges, G


def find_entry(G):
    for node in G.nodes():
        if G.in_degree(node) == 0:
            return node
    return next(iter(G.nodes())) if G.nodes() else None


def compute_dominator_sets(G, entry, target_nodes):
    """Return (dominator_set, shortest_path_set) relative to target_nodes."""
    dominator_set = set()
    shortest_path_set = set()
    if entry is None or not target_nodes:
        return dominator_set, shortest_path_set

    try:
        idoms = immediate_dominators(G, entry)
    except Exception:
        idoms = {}

    if idoms:
        for t in target_nodes:
            if t not in G:
                continue
            cur = t
            while cur in idoms and cur != entry:
                dominator_set.add(cur)
                cur = idoms[cur]
            if cur == entry:
                dominator_set.add(entry)

    for t in target_nodes:
        if t in G:
            try:
                shortest_path_set.update(nx.dijkstra_path(G, entry, t))
            except nx.NetworkXNoPath:
                continue

    return dominator_set, shortest_path_set


def reaching_set(G, target_nodes):
    """Nodes from which at least one target node is reachable."""
    if not target_nodes:
        return set(G.nodes())
    rev = G.reverse()
    seen = set()
    stack = [t for t in target_nodes if t in G]
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        stack.extend(rev.neighbors(n))
    return seen


def load_cg_dominators(callgraph_path, ftargets_path):
    """Return set of function names that strictly dominate at least one target
    function in the call graph (starting from 'main' or entry nodes)."""
    dom_funcs = set()
    if not callgraph_path.exists() or not ftargets_path.exists():
        return dom_funcs
    try:
        G = nx.DiGraph(nx.drawing.nx_pydot.read_dot(callgraph_path))
    except Exception:
        return dom_funcs
    if not G.nodes():
        return dom_funcs

    def node_label(n):
        lbl = str(G.nodes[n].get("label", "")).strip().strip('"').strip("{}")
        return lbl

    targets = set()
    for line in ftargets_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        fn = line.strip()
        if fn:
            targets.add(fn)
    if not targets:
        return dom_funcs

    label_to_node = {node_label(n): n for n in G.nodes()}
    target_nodes = [label_to_node[t] for t in targets if t in label_to_node]
    if not target_nodes:
        return dom_funcs

    # Prefer 'main' as program entry; fall back to zero-in-degree nodes.
    entries = [label_to_node["main"]] if "main" in label_to_node else [
        n for n in G.nodes() if G.in_degree(n) == 0
    ]
    if not entries:
        return dom_funcs

    # Union of strict dominators across reachable targets from entry.
    for entry in entries:
        try:
            idoms = immediate_dominators(G, entry)
        except Exception:
            continue
        for t in target_nodes:
            if t not in idoms:
                continue
            cur = t
            while cur in idoms and cur != entry:
                dom_funcs.add(node_label(cur))
                cur = idoms[cur]
            if cur == entry:
                dom_funcs.add(node_label(entry))
    return dom_funcs


def complexity_weight(comp):
    """Graded complexity multiplier keeping trivial checks (<= FREE_BITS bits:
    0, 1, -1, NULL, small flags) at 1.0, while steeply penalizing multi-byte
    magic constants and string comparisons.

    No global mean_base centering so local contrast between simple and complex
    alternative branches survives AFLGo's (d - min) / (max - min) normalization.
    """
    if comp <= COMPLEXITY_FREE_BITS:
        return 1.0
    eff = math.log2(float(comp)) - math.log2(max(COMPLEXITY_FREE_BITS, 1.0))
    if eff <= 0.0:
        return 1.0
    return min(1.0 + COMPLEXITY_ALPHA * eff, COMPLEXITY_CAP)


def apply_complexity_weights(dot_path, exact_map, base_map, target_nodes,
                             mode="hybrid", use_dom_discount=False,
                             is_cg_dominator_func=True):
    """Rewrite CFG DOT file with edge weights according to `mode`.

    Returns (new_dot_content_or_None, stats_dict).
    """
    stats = {
        "nodes_total": 0,
        "match_exact": 0,
        "match_base": 0,
        "match_miss": 0,
        "edges_total": 0,
        "edges_penalized": 0,
        "edges_protected_dom": 0,
        "edges_discounted": 0,
    }
    if not dot_path.exists() or mode == "vanilla":
        return None, stats

    content = dot_path.read_text(encoding="utf-8", errors="ignore")
    node_to_bb, _edges, G = parse_cfg_content(content)
    stats["nodes_total"] = len(node_to_bb)

    node_comp = {}
    for nid, bb_full in node_to_bb.items():
        comp, kind = lookup_complexity(bb_full, exact_map, base_map)
        node_comp[nid] = comp
        if kind == "exact":
            stats["match_exact"] += 1
        elif kind == "base":
            stats["match_base"] += 1
        else:
            stats["match_miss"] += 1

    entry = find_entry(G)
    dominator_set, shortest_path_set = compute_dominator_sets(G, entry, target_nodes)
    reach = reaching_set(G, target_nodes) if target_nodes else None

    edge_pattern = re.compile(
        r'^(\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*->\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*)(?:\[(.*?)\])?\s*;?\s*$'
    )
    lines = content.split("\n")
    changed = False

    for idx, line in enumerate(lines):
        m = edge_pattern.match(line)
        if not m:
            continue
        stats["edges_total"] += 1
        prefix = m.group(1).rstrip()
        src_id, dst_id = m.group(2), m.group(3)
        attrs = m.group(4) or ""

        toward = (reach is None) or (dst_id in reach)
        comp = node_comp.get(src_id, 0)
        is_mandatory = (src_id in dominator_set and dst_id in dominator_set)

        base = 1.0
        if mode in ("hybrid", "complexity", "both") and comp > COMPLEXITY_FREE_BITS and toward:
            if mode == "hybrid" and is_cg_dominator_func and is_mandatory:
                base = 1.0
                stats["edges_protected_dom"] += 1
            else:
                base = complexity_weight(comp)
                if base > 1.0:
                    stats["edges_penalized"] += 1

        factor = 1.0
        if use_dom_discount and mode in ("dominator", "both", "hybrid"):
            # Never allow a discount to cancel a complexity penalty on the same edge.
            if base <= 1.0:
                if dst_id in dominator_set:
                    factor = 0.2
                    stats["edges_discounted"] += 1
                elif dst_id in shortest_path_set:
                    factor = 0.5
                    stats["edges_discounted"] += 1

        weight = round(base * factor, 3)
        if abs(weight - 1.0) >= 1e-6:
            if "weight=" in attrs:
                attrs = re.sub(r'weight=\d+(\.\d+)?', f'weight={weight}', attrs)
            else:
                attrs = f"{attrs}, weight={weight}" if attrs else f"weight={weight}"
            lines[idx] = f"{prefix} [{attrs}];"
            changed = True

    return ("\n".join(lines) if changed else None), stats


def calculating_distances(args):
    dot_files = args.temporary_directory / DOT_DIR_NAME
    bbcalls = args.temporary_directory / "BBcalls.txt"
    bbnames = args.temporary_directory / "BBnames.txt"
    fnames = args.temporary_directory / "Fnames.txt"
    bbtargets = args.temporary_directory / "BBtargets.txt"
    ftargets = args.temporary_directory / "Ftargets.txt"
    callgraph = dot_files / CALLGRAPH_NAME
    callgraph_distance = args.temporary_directory / "callgraph.distance.txt"

    if MOD_MODE not in VALID_MODES:
        print(f"[!] ERROR: Unknown AFLGO_MOD_MODE='{MOD_MODE}'. Valid: {VALID_MODES}", file=sys.stderr)
        sys.exit(1)

    exact_map, base_map, total_rows = {}, {}, 0
    if MOD_MODE in ("hybrid", "complexity", "both"):
        exact_map, base_map, total_rows = load_block_complexities(bbnames)
        if total_rows == 0 or not exact_map:
            msg = (
                f"[!] ERROR: BBcomplexities.txt missing or empty in {bbnames.parent} "
                f"(mode={MOD_MODE}). Refusing to fall back silently to unweighted AFLGo."
            )
            if STRICT_COMPLEXITY:
                print(msg, file=sys.stderr)
                sys.exit(1)
            print(msg + " [AFLGO_STRICT_COMPLEXITY=0, continuing unweighted]", file=sys.stderr)
        else:
            nonzero = sum(1 for v in base_map.values() if v > 1)
            print(
                f"({STEP}) Loaded complexities for {total_rows} blocks "
                f"({len(base_map)} unique base BBs, {nonzero} with comp > 1) "
                f"[mode={MOD_MODE}, alpha={COMPLEXITY_ALPHA}, cap={COMPLEXITY_CAP}, "
                f"dom_discount={int(USE_DOM_DISCOUNT)}]."
            )
    else:
        print(f"({STEP}) Mode='{MOD_MODE}', dom_discount={int(USE_DOM_DISCOUNT)} (complexity loading skipped).")

    use_python_for_cfg = (MOD_MODE != "vanilla") or args.python_only

    target_lines = set()
    if bbtargets.exists():
        with bbtargets.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line:
                    target_lines.add(line)

    if STEP == 1:
        print(f"({STEP}) Computing distance for callgraph")
        log_p = args.temporary_directory / f"step{STEP}.log"
        cg_to_use = callgraph
        cg_py = args.python_only
        if MOD_MODE == "hybrid" and USE_CG_WEIGHT and (exact_map or base_map):
            cg_dom_early = load_cg_dominators(callgraph, ftargets)
            target_funcs = set()
            if ftargets.exists():
                target_funcs = {
                    line.strip()
                    for line in ftargets.read_text(encoding="utf-8", errors="ignore").splitlines()
                    if line.strip()
                }
            func_comp = {}
            for cfg_dot in dot_files.glob("cfg.*.dot"):
                fname = cfg_dot.name[4:-4]
                n2b = parse_node_mapping(cfg_dot.read_text(encoding="utf-8", errors="ignore"))
                total_excess = 0.0
                for bb in n2b.values():
                    c = exact_map.get(bb, base_map.get(bb.split("#")[0], 0.0))
                    if c > COMPLEXITY_FREE_BITS:
                        total_excess += (c - COMPLEXITY_FREE_BITS)
                if total_excess > 0.0:
                    func_comp[fname] = total_excess

            cg_text = callgraph.read_text(encoding="utf-8", errors="ignore")
            cg_n2f = {}
            for line in cg_text.splitlines():
                m = re.match(r'^\s*"?(Node[0-9a-fxA-F]+)"?\s*\[.*?label="\{([^}]+)\}"', line)
                if m:
                    cg_n2f[m.group(1)] = m.group(2).strip()

            w_edges, p_dom = 0, 0
            out_lines = []
            edge_re = re.compile(
                r'^(\s*"?(Node[0-9a-fxA-F]+)"?\s*->\s*"?(Node[0-9a-fxA-F]+)"?)\s*(?:\[(.*)\])?\s*;?\s*$'
            )
            for line in cg_text.splitlines():
                m = edge_re.match(line)
                if not m:
                    out_lines.append(line)
                    continue
                prefix, _src_id, dst_id, attrs = (
                    m.group(1),
                    m.group(2),
                    m.group(3),
                    (m.group(4) or "").strip(),
                )
                dst_fn = cg_n2f.get(dst_id, "")
                if dst_fn in cg_dom_early or dst_fn in target_funcs:
                    w = 1.0
                    p_dom += 1
                else:
                    ex = func_comp.get(dst_fn, 0.0)
                    w = round(min(1.0 + CG_WEIGHT_ALPHA * math.log2(ex), CG_WEIGHT_CAP), 3) if ex > 1.0 else 1.0
                if w > 1.0:
                    w_edges += 1
                    if "weight=" in attrs:
                        attrs = re.sub(r'weight=\d+(\.\d+)?', f'weight={w}', attrs)
                    else:
                        attrs = f"{attrs}, weight={w}" if attrs else f"weight={w}"
                    out_lines.append(f"{prefix} [{attrs}];")
                else:
                    out_lines.append(line)

            cg_weighted = dot_files / "callgraph.weighted.dot"
            cg_weighted.write_text("\n".join(out_lines), encoding="utf-8")
            cg_to_use = cg_weighted
            cg_py = True
            print(
                f"({STEP}) CG complexity weighting: funcs_complex={len(func_comp)}, "
                f"dom_protected={len(cg_dom_early)}, cg_edges_penalized={w_edges}, "
                f"cg_edges_dom_protected={p_dom}, cg_alpha={CG_WEIGHT_ALPHA}, cg_cap={CG_WEIGHT_CAP}"
            )
        try:
            r = exec_distance_prog(
                cg_to_use,
                ftargets,
                callgraph_distance,
                fnames,
                py_version=cg_py,
            )
        except subprocess.CalledProcessError as err:
            with log_p.open("w") as f:
                f.write(err.stderr.decode(errors="replace"))
            abort(args)
        if not callgraph_distance.exists():
            with log_p.open("w") as f:
                f.write(r.stdout.decode(errors="replace"))
                f.write(r.stderr.decode(errors="replace"))
            abort(args)
        next_step(args)

    cg_dist = load_cg_distance(callgraph_distance) if callgraph_distance.exists() else {}
    bbcalls_map = load_bbcalls(bbcalls) if bbcalls.exists() else {}
    cg_dom_funcs = load_cg_dominators(callgraph, ftargets) if MOD_MODE == "hybrid" else set()
    if MOD_MODE == "hybrid":
        print(f"({STEP}) Call-graph dominator functions (protected): {len(cg_dom_funcs)}")

    with callgraph.open("r", encoding="utf-8", errors="ignore") as f:
        callgraph_dot = f.read()

    def resolve_target_nodes(node_to_bb, tlines):
        resolved = set()
        for node_id, bb_name in node_to_bb.items():
            bb_clean = bb_name.rstrip(":")
            bb_base = normalize_base_bb(bb_name)
            for tline in tlines:
                t_clean = tline.split("/")[-1].rstrip(":")
                if t_clean == bb_clean or t_clean == bb_base or bb_clean.startswith(t_clean + ":"):
                    resolved.add(node_id)
                    break
        return resolved

    agg_lock = threading.Lock()
    agg = {
        "nodes_total": 0,
        "match_exact": 0,
        "match_base": 0,
        "match_miss": 0,
        "edges_total": 0,
        "edges_penalized": 0,
        "edges_protected_dom": 0,
        "edges_discounted": 0,
        "cfgs_processed": 0,
    }
    miss_samples = []

    def calculate_cfg_distance_from_file(cfg: Path):
        if cfg.stat().st_size == 0:
            return

        # Clean DOT first so edge deduplication/port-stripping never clobbers weights.
        dd_cleanup(cfg)
        name = cfg.name.split(".")[-2]
        if name not in callgraph_dot:
            return

        if MOD_MODE != "vanilla":
            content = cfg.read_text(encoding="utf-8", errors="ignore")
            node_to_bb = parse_node_mapping(content)
            relevant_targets = resolve_target_nodes(node_to_bb, target_lines)
            if not relevant_targets:
                relevant_targets = resolve_local_targets(node_to_bb, bbcalls_map, cg_dist)
            new_dot, st = apply_complexity_weights(
                cfg, exact_map, base_map, relevant_targets,
                mode=MOD_MODE, use_dom_discount=USE_DOM_DISCOUNT,
                is_cg_dominator_func=(name in cg_dom_funcs),
            )
            if new_dot is not None:
                with cfg.open("w", encoding="utf-8") as f:
                    f.write(new_dot)
            with agg_lock:
                agg["cfgs_processed"] += 1
                for k in st:
                    agg[k] += st[k]
                if len(miss_samples) < 10 and st["match_miss"] > 0:
                    for _nid, bb_full in node_to_bb.items():
                        _, kind = lookup_complexity(bb_full, exact_map, base_map)
                        if kind == "miss" and bb_full not in miss_samples:
                            miss_samples.append(bb_full)
                            if len(miss_samples) >= 10:
                                break

        outname = name + ".distances.txt"
        outpath = cfg.parent / outname
        exec_distance_prog(
            cfg,
            bbtargets,
            outpath,
            bbnames,
            callgraph_distance,
            bbcalls,
            py_version=use_python_for_cfg,
        )

    print(f"({STEP}) Computing distance for control-flow graphs (this might take a while)")
    with ThreadPoolExecutor(max_workers=mp.cpu_count()) as executor:
        results = executor.map(
            calculate_cfg_distance_from_file,
            sorted(dot_files.glob("cfg.*.dot")),
        )

    try:
        for _ in results:
            pass
    except subprocess.CalledProcessError as err:
        log_p = args.temporary_directory / f"step{STEP}.log"
        with log_p.open("w") as f:
            f.write(err.stderr.decode(errors="replace"))
        abort(args)

    if MOD_MODE in ("hybrid", "complexity", "both") and agg["nodes_total"] > 0:
        matched = agg["match_exact"] + agg["match_base"]
        rate = 100.0 * matched / agg["nodes_total"]
        print(
            f"({STEP}) Complexity match stats: {matched}/{agg['nodes_total']} ({rate:.1f}%) "
            f"[exact={agg['match_exact']}, base={agg['match_base']}, miss={agg['match_miss']}]"
        )
        if miss_samples:
            print(f"({STEP}) Sample unmatched BB names: {miss_samples[:10]}")
        print(
            f"({STEP}) Weighting stats across {agg['cfgs_processed']} CFGs: "
            f"edges={agg['edges_total']}, penalized={agg['edges_penalized']}, "
            f"protected_dominator={agg['edges_protected_dom']}, discounted={agg['edges_discounted']}"
        )
        if STRICT_COMPLEXITY and rate < 50.0:
            print(
                f"[!] ERROR: Complexity match rate {rate:.1f}% < 50% — BB name scheme mismatch!",
                file=sys.stderr,
            )
            sys.exit(1)

    print(f"({STEP}) Done computing distance for CFG")
    merge_distance_files(dot_files, args.temporary_directory / "distance.cfg.txt")
    next_step(args)


def done(args):
    fn = args.temporary_directory / STATE_FN
    if fn.exists():
        fn.unlink()
    print(f"""
----------[DONE]----------

Now, you may wish to compile your sources with
CC=\"{PROJ_ROOT}/instrument/aflgo-clang\"
CXX=\"{PROJ_ROOT}/instrument/aflgo-clang++\"
CFLAGS=\"$CFLAGS -distance=$(readlink -e $TMPDIR/distance.cfg.txt)\"
CXXFLAGS=\"$CXXFLAGS -distance=$(readlink -e $TMPDIR/distance.cfg.txt)\"

--------------------------
""")


def is_path_to_dir(path):
    p = Path(path)
    if not p.exists():
        raise ArgTypeErr("path doesn't exist")
    if not p.is_dir():
        raise ArgTypeErr("not a directory")
    return p


def main():
    global STEP
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "binaries_directory", metavar="binaries-directory",
        type=is_path_to_dir,
        help="Directory where binaries of 'subject' are located",
    )
    parser.add_argument(
        "temporary_directory", metavar="temporary-directory",
        type=is_path_to_dir,
        help="Directory where dot files and target files are located",
    )
    parser.add_argument(
        "fuzzer_name", metavar="fuzzer-name",
        nargs="?",
        help="Name of fuzzer binary",
    )
    parser.add_argument(
        "-p", "--python-only",
        action="store_true",
        default=False,
        help="Use the python version for distance calculation",
    )
    args = parser.parse_args()

    binaries = list(args.binaries_directory.glob("*.0.0.*.bc"))
    if len(binaries) == 0:
        parser.error(
            f"Couldn't find any binaries in folder {args.binaries_directory}."
        )
    if args.fuzzer_name:
        tmp = args.binaries_directory.glob(f"{args.fuzzer_name}.0.0.*.bc")
        args.fuzzer_name = args.binaries_directory / args.fuzzer_name
        if not args.fuzzer_name.exists() or args.fuzzer_name.is_dir():
            parser.error(f"Couldn't find {args.fuzzer_name}.")
        if len(list(tmp)) == 0:
            parser.error(
                f"Couldn't find bytecode for fuzzer {args.fuzzer_name} "
                f"in folder {args.binaries_directory}."
            )

    STEP = get_resume(args)
    if MOD_MODE in ("hybrid", "complexity", "both") and STRICT_COMPLEXITY:
        bbcomplexities = args.temporary_directory / "BBcomplexities.txt"
        if not bbcomplexities.exists() or bbcomplexities.stat().st_size == 0:
            print(
                f"[!] ERROR: BBcomplexities.txt missing or empty in {args.temporary_directory} "
                f"(mode={MOD_MODE}). Refusing to fall back silently to unweighted AFLGo.",
                file=sys.stderr,
            )
            sys.exit(1)
    if not STEP:
        construct_callgraph(args, binaries)
    calculating_distances(args)
    done(args)


if __name__ == "__main__":
    main()
