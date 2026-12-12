#!/usr/bin/env python3
"""
Construct CG and calculate distances, similarly to gen_distance_orig.sh.
The distance is parallelized and uses the compiled distance calculation
version by default, so that it's much faster.

MODIFIED: branch-aware, scale-preserving complexity weighting.
- Reads block complexity from BBcomplexities.txt (format: bb_name,complexity).
- Weights the OUTGOING edge(s) of a comparison block that lead toward a
  target, instead of penalising every edge entering the block.
- Complexity -> weight uses a graded log mapping with a low cap, and edge
  weights are centred on 1.0 so the distance scale matches the unweighted
  baseline and only the ordering changes.
- Dominator / ideal-path discounts are applied to every edge; pseudo-targets
  are derived from the call graph for functions without an explicit BB target.
- Uses Python distance calculator for CFG to respect edge weights.
"""
import argparse
import math
import multiprocessing as mp
import sys
import subprocess
import re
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
    with outfilepath.open('w') as f:
        nx.drawing.nx_pydot.write_dot(G, f)


def opt_callgraph(args, binary):
    print(f"({STEP}) Constructing CG for {binary}..")
    dot_files = args.temporary_directory / DOT_DIR_NAME
    prefix = dot_files / f"{binary.name}"
    cmd = ["opt", "-dot-callgraph", f"{binary}",
           "-callgraph-dot-filename-prefix", prefix,
           "-o", "/dev/null"]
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
    cmd = [prog,
           "-d", dot,
           "-t", targets,
           "-o", out,
           "-n", names]
    if cg_distance is not None and cg_callsites is not None:
        cmd.extend(["-c", cg_distance,
                    "-s", cg_callsites])
    pipe = subprocess.PIPE
    r = subprocess.run(cmd, stdout=pipe, stderr=pipe, check=True)
    return r


def dd_cleanup(cfg):
    cmd = fr"""
    awk '!a[$0]++' {cfg} > {cfg}.smaller.dot;
    mv {cfg}.smaller.dot {cfg};
    sed -i s/\\\\\"//g {cfg};
    sed -i 's/\(^\s*[0-9a-zA-Z_]*\):[a-zA-Z0-9]*\( -> \)/\1\2/g' {cfg}
    """
    subprocess.run(cmd, shell=True)


def merge_distance_files(cfg_cg_path, output):
    with output.open('w') as f:
        for dist in cfg_cg_path.glob("*.distances.txt"):
            with dist.open("r") as df:
                f.write(df.read())


def load_block_complexities(bbnames_path):
    """Return dict {bb_name: complexity} where complexity is an integer >= 0.
    Checks BBcomplexities.txt first, falls back to bbnames_path."""
    complexities = {}
    bbcomplexities_path = bbnames_path.parent / "BBcomplexities.txt"
    source_path = bbcomplexities_path if bbcomplexities_path.exists() else bbnames_path
    if not source_path.exists():
        return complexities
    with source_path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split(",")
            if len(parts) >= 2:
                bb_name = parts[0].strip()
                try:
                    complexity = int(parts[1].strip())
                except ValueError:
                    complexity = 0
                if complexity > 0:
                    complexities[bb_name] = complexity
                    # Also register without trailing colon if present
                    if bb_name.endswith(":"):
                        complexities[bb_name[:-1]] = complexity
    return complexities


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
                d[s[0].strip()] = s[1].strip()
    return d


def resolve_local_targets(dot_path, bbcalls_map, cg_dist):
    """Pseudo-targets for a function without an explicit BB target: the blocks
    that call the function with the smallest call-graph distance to the real
    target. This lets dominator / ideal-path discounts work in every function,
    not only in the one containing the target line."""
    if not bbcalls_map or not cg_dist:
        return set()
    content = dot_path.read_text(encoding="utf-8", errors="ignore")
    node_to_bb = parse_node_mapping(content)
    cands = []
    for nid, bb in node_to_bb.items():
        called = bbcalls_map.get(bb.rstrip(':')) or bbcalls_map.get(bb)
        if called in cg_dist:
            cands.append((cg_dist[called], nid))
    if not cands:
        return set()
    min_d = min(d for d, _ in cands)
    return {nid for d, nid in cands if d == min_d}


def parse_node_mapping(dot_content):
    """Maps graph node identifiers (e.g. Node0x...) to basic block names (e.g. file.c:123:)."""
    node_to_bb = {}
    pattern = re.compile(r'^\s*"?([a-zA-Z0-9_]+)"?\s*\[.*?label="\{([^:\\]+:[^:\\]*:?)', re.MULTILINE)
    for m in pattern.finditer(dot_content):
        node_id = m.group(1)
        raw_name = m.group(2).strip()
        node_to_bb[node_id] = raw_name
    return node_to_bb


def parse_cfg_content(content):
    """Return (node_to_bb, edges, DiGraph) parsed from a CFG dot file body."""
    node_to_bb = parse_node_mapping(content)
    edge_pattern = re.compile(
        r'^\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*->\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*(?:\[(.*?)\])?\s*;?\s*$'
    )
    G = nx.DiGraph()
    edges = []
    for line in content.split('\n'):
        m = edge_pattern.match(line)
        if m:
            src, dst = m.group(1), m.group(2)
            G.add_node(src)
            G.add_node(dst)
            G.add_edge(src, dst)
            edges.append((src, dst))
    return node_to_bb, edges, G


def find_entry(G):
    for node in G.nodes():
        if G.in_degree(node) == 0:
            return node
    return next(iter(G.nodes())) if G.nodes() else None


def compute_dominator_factors(G, entry, target_nodes):
    if entry is None:
        return {}
    try:
        idoms = immediate_dominators(G, entry)
    except Exception:
        idoms = {}

    dominator_set = set()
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

    shortest_path_set = set()
    for t in target_nodes:
        if t in G:
            try:
                # ideal route = plain block-count Dijkstra (weights applied later)
                shortest_path_set.update(nx.dijkstra_path(G, entry, t))
            except nx.NetworkXNoPath:
                continue

    factors = {}
    for node in G.nodes():
        if node in dominator_set:
            factors[node] = 0.2   # mandatory checkpoint (dominator)
        elif node in shortest_path_set:
            factors[node] = 0.5   # soft checkpoint (hint)
        else:
            factors[node] = 1.0
    return factors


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


def complexity_weight(comp):
    """Graded, bounded mapping from accumulated comparison weight to an edge
    multiplier. Logarithmic so a single `x == 0` is no longer indistinguishable
    from a 160-way comparison, and capped low so the gradient does not saturate."""
    return min(1.0 + 0.15 * math.log2(1.0 + comp), 2.5)


def apply_complexity_weights(dot_path, complexities, target_nodes):
    if not dot_path.exists() or not complexities:
        return None

    content = dot_path.read_text(encoding="utf-8", errors="ignore")
    node_to_bb, _edges, G = parse_cfg_content(content)
    entry = find_entry(G)
    factors = compute_dominator_factors(G, entry, target_nodes)
    reach = reaching_set(G, target_nodes) if target_nodes else None

    # Centre edge weights on 1.0 so that only the *ordering* of distances
    # changes relative to the unweighted baseline (AFLGo normalises by
    # min/max, so a global scale shift is invisible to it). The mean is taken
    # over ALL edges with the same gating used below, so the average weight of
    # an edge really is 1.0 and the spread is not compressed.
    edge_pattern = re.compile(
        r'^(\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*->\s*"?([a-zA-Z0-9_]+)"?(?::[a-zA-Z0-9_]+)?\s*)(?:\[(.*?)\])?\s*;?\s*$'
    )
    lines = content.split('\n')
    parsed = []
    for idx, line in enumerate(lines):
        m = edge_pattern.match(line)
        if m:
            parsed.append([idx, m.group(1).rstrip(), m.group(2), m.group(3), m.group(4) or ""])

    bases = []
    for _, _, src_id, dst_id, _ in parsed:
        bb = node_to_bb.get(src_id, "").rstrip(':')
        comp = complexities.get(bb, 0)
        # Penalise only the branch that leads toward a target (the check
        # actually guards that branch); other successors keep unit weight.
        toward = (reach is None) or (dst_id in reach)
        bases.append(complexity_weight(comp) if (comp > 0 and toward) else 1.0)

    mean_base = (sum(bases) / len(bases)) if bases else 1.0

    for (idx, prefix, _src_id, dst_id, attrs), base in zip(parsed, bases):
        penalized = base > 1.0
        # A dominator / ideal-path discount must not cancel the complexity
        # penalty on the very edge that carries it, otherwise the two effects
        # annihilate each other and the distance spread collapses.
        factor = 1.0 if penalized else factors.get(dst_id, 1.0)
        weight = round((base / mean_base) * factor, 3)

        if abs(weight - 1.0) >= 1e-6:
            if 'weight=' in attrs:
                attrs = re.sub(r'weight=\d+(\.\d+)?', f'weight={weight}', attrs)
            else:
                attrs = f'{attrs}, weight={weight}' if attrs else f'weight={weight}'
            lines[idx] = f'{prefix} [{attrs}];'
    return '\n'.join(lines)


def calculating_distances(args):
    dot_files = args.temporary_directory / DOT_DIR_NAME
    bbcalls = args.temporary_directory / "BBcalls.txt"
    bbnames = args.temporary_directory / "BBnames.txt"
    fnames = args.temporary_directory / "Fnames.txt"
    bbtargets = args.temporary_directory / "BBtargets.txt"
    ftargets = args.temporary_directory / "Ftargets.txt"
    callgraph = dot_files / CALLGRAPH_NAME
    callgraph_distance = args.temporary_directory / "callgraph.distance.txt"

    complexities = load_block_complexities(bbnames)
    if complexities:
        print(f"({STEP}) Loaded complexities for {len(complexities)} blocks.")
        use_python_for_cfg = True
    else:
        use_python_for_cfg = args.python_only

    target_nodes = set()
    if bbtargets.exists():
        with bbtargets.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line:
                    target_nodes.add(line)

    if STEP == 1:
        print(f"({STEP}) Computing distance for callgraph")
        log_p = args.temporary_directory / f"step{STEP}.log"
        try:
            r = exec_distance_prog(
                callgraph,
                ftargets,
                callgraph_distance,
                fnames,
                py_version=args.python_only)
        except subprocess.CalledProcessError as err:
            with log_p.open("w") as f:
                f.write(err.stderr.decode())
            abort(args)
        if not callgraph_distance.exists():
            with log_p.open("w") as f:
                f.write(r.stdout.decode())
                f.write(r.stderr.decode())
            abort(args)
        next_step(args)

    cg_dist = load_cg_distance(callgraph_distance) if callgraph_distance.exists() else {}
    bbcalls_map = load_bbcalls(bbcalls) if bbcalls.exists() else {}

    with callgraph.open("r", encoding="utf-8", errors="ignore") as f:
        callgraph_dot = f.read()

    def resolve_target_nodes(dot_path, target_lines):
        resolved = set()
        try:
            with dot_path.open("r", encoding="utf-8", errors="ignore") as df:
                cfg_content = df.read()
            node_to_bb = parse_node_mapping(cfg_content)
        except Exception:
            return resolved

        for node_id, bb_name in node_to_bb.items():
            for tline in target_lines:
                # Matches if target line (e.g. file.c:123) is in or matches basic block name
                t_clean = tline.rstrip(':')
                bb_clean = bb_name.rstrip(':')
                if t_clean == bb_clean or bb_clean.startswith(t_clean + ':'):
                    resolved.add(node_id)
                    break
        return resolved

    def calculate_cfg_distance_from_file(cfg: Path):
        if cfg.stat().st_size == 0:
            return

        if complexities:
            relevant_targets = resolve_target_nodes(cfg, target_nodes)
            if not relevant_targets:
                relevant_targets = resolve_local_targets(cfg, bbcalls_map, cg_dist)
            new_dot = apply_complexity_weights(
                cfg, complexities, relevant_targets)
            if new_dot is not None:
                with cfg.open("w", encoding="utf-8") as f:
                    f.write(new_dot)

        dd_cleanup(cfg)
        name = cfg.name.split('.')[-2]
        if name not in callgraph_dot:
            return
        outname = name + ".distances.txt"
        outpath = cfg.parent / outname
        exec_distance_prog(
            cfg,
            bbtargets,
            outpath,
            bbnames,
            callgraph_distance,
            bbcalls,
            py_version=use_python_for_cfg)

    print(f"({STEP}) Computing distance for control-flow graphs (this might "
          "take a while)")
    with ThreadPoolExecutor(max_workers=mp.cpu_count()) as executor:
        results = executor.map(calculate_cfg_distance_from_file,
                               dot_files.glob("cfg.*.dot"))

    try:
        for r in results:
            pass
    except subprocess.CalledProcessError as err:
        log_p = args.temporary_directory / f"step{STEP}.log"
        with log_p.open("w") as f:
            f.write(err.stderr.decode())
        abort(args)

    print(f"({STEP}) Done computing distance for CFG")
    merge_distance_files(
        dot_files,
        args.temporary_directory / "distance.cfg.txt")
    next_step(args)


def done(args):
    fn = args.temporary_directory / STATE_FN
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


# -- Argparse --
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
    parser.add_argument("binaries_directory", metavar="binaries-directory",
                        type=is_path_to_dir,
                        help="Directory where binaries of 'subject' are "
                             "located")
    parser.add_argument("temporary_directory", metavar="temporary-directory",
                        type=is_path_to_dir,
                        help="Directory where dot files and target files are "
                             "located")
    parser.add_argument("fuzzer_name", metavar="fuzzer-name",
                        nargs='?',
                        help="Name of fuzzer binary")
    parser.add_argument("-p", "--python-only",
                        action="store_true",
                        default=False,
                        help="Use the python version for distance calculation")
    args = parser.parse_args()

    binaries = list(args.binaries_directory.glob("*.0.0.*.bc"))
    if len(binaries) == 0:
        parser.error("Couldn't find any binaries in folder "
                     f"{args.binaries_directory}.")
    if args.fuzzer_name:
        tmp = args.binaries_directory.glob(f"{args.fuzzer_name}.0.0.*.bc")
        args.fuzzer_name = args.binaries_directory / args.fuzzer_name
        if not args.fuzzer_name.exists() or args.fuzzer_name.is_dir():
            parser.error(f"Couldn't find {args.fuzzer_name}.")
        if len(list(tmp)) == 0:
            parser.error(f"Couldn't find bytecode for fuzzer {args.fuzzer_name} "
                         f"in folder {args.binaries_directory}.")

    STEP = get_resume(args)
    if not STEP:
        construct_callgraph(args, binaries),
    calculating_distances(args),
    done(args)


if __name__ == '__main__':
    main()
