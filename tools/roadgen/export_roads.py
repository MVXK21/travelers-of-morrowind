"""Travelers of Morrowind - road network exporter.

Reads a load order (an openmw.cfg), finds every road texture square in the
landscape, and writes the road network as a graph the mod's Lua scripts read:

    scripts/travelers/generated/roads.lua

Road detection is NGLA Map and Tracking Overhaul's: the same texture-name test
(landtex.ROAD_TEXTURE), the same thinning and path tracing (render._road_paths).
This tool imports NGLA's generator modules instead of copying them.

    python export_roads.py [--cfg openmw.cfg] [--ngla path/to/ngla/tools/generator]
                           [--out mod folder] [--debug-png file.png]
                           [--content release | --content "A.esm,B.esp"]

--content release builds the data shipped with the mod (base game + Tamriel Rebuilt);
without --content, the whole load order of the openmw.cfg is used (personal data).

Defaults come from paths.local.json next to this file (machine-specific):
    {"openmw_cfg": "...", "ngla_generator": "...", "out": "..."}

Graph:
- nodes are road ends and junctions (where NGLA's paths start and stop);
- edges are the paths between them, simplified to fewer points, each point with
  a ground height from the LAND record;
- "link" edges join dead ends to a nearby node of another road piece, to bridge
  gaps where a road crosses a bridge or a mesh instead of a road texture. They
  are straight and may cross water: the runtime checks them with a navmesh path.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent

CELL = 8192.0
T = 16                       # texture squares per cell side
SQ = CELL / T                # 512 game units per texture square
SIMPLIFY_TOL = 96.0          # Douglas-Peucker tolerance, game units
MAX_SEG = 2048.0             # longest step between two points of an edge, game units
RELEASE_CONTENT = ["Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm", "Tamriel_Data.esm", "TR_Mainland.esm"]
LINK_DIST = 4096.0           # join a dead end to another road piece within this distance
LINK_MIN_HOPS = 12           # ...unless the two are already this close along the graph
LINK_WATER_MAX = 2500.0      # links that cross water (bridges) only up to this length
SPUR_MAX = 1536.0            # dead-end stubs off a junction shorter than this are thinning noise
MIN_COMPONENT = 6000.0       # drop road pieces with less road than this in total (game units)


def _local_paths() -> dict:
    p = HERE / "paths.local.json"
    return json.loads(p.read_text()) if p.exists() else {}


# ------------------------------------------------------------------ geometry

def _dp(pts: list[tuple], tol: float) -> list[tuple]:
    """Douglas-Peucker in x, y; keeps the first and last point."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a][:2]
        bx, by = pts[b][:2]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy) or 1e-9
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i][:2]
            d = abs(dy * (px - ax) - dx * (py - ay)) / L
            if d > best:
                best, bi = d, i
        if best > tol:
            keep[bi] = True
            stack.append((a, bi))
            stack.append((bi, b))
    return [p for p, k in zip(pts, keep) if k]


def _densify(pts: list[tuple], max_seg: float) -> list[tuple]:
    out = [pts[0]]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = int(math.hypot(x1 - x0, y1 - y0) // max_seg)
        for k in range(1, n + 1):
            t = k / (n + 1)
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
        out.append((x1, y1))
    return out


class Heights:
    """Ground height at a world position, bilinear over the LAND vertex grid."""

    def __init__(self, land: dict):
        self.land = land

    def at(self, x: float, y: float) -> float:
        gx, gy = math.floor(x / CELL), math.floor(y / CELL)
        l = self.land.get((gx, gy))
        if l is None or l.heights is None:
            return 0.0
        fx = (x - gx * CELL) / 128.0
        fy = (y - gy * CELL) / 128.0
        i0, j0 = min(63, int(fx)), min(63, int(fy))
        tx, ty = fx - i0, fy - j0
        h = l.heights                     # [row = y (south first), col = x]
        a = h[j0, i0] * (1 - tx) + h[j0, i0 + 1] * tx
        b = h[j0 + 1, i0] * (1 - tx) + h[j0 + 1, i0 + 1] * tx
        return float(a * (1 - ty) + b * ty)


# ------------------------------------------------------------------ road mask

def road_mask(world, road_re: re.Pattern):
    import numpy as np
    grids = [g for g, l in world.land.items() if l.textures is not None]
    min_x = min(g[0] for g in grids)
    max_y = max(g[1] for g in grids)
    cols = max(g[0] for g in grids) - min_x + 1
    rows = max_y - min(g[1] for g in grids) + 1

    is_road: dict[tuple[int, int], bool] = {}
    names: set[str] = set()
    mask = np.zeros((rows * T, cols * T), bool)
    for (gx, gy), land in world.land.items():
        if land.textures is None:
            continue
        lut = {}
        for v in np.unique(land.textures).tolist():
            key = (land.tex_plugin, v)
            if key not in is_road:
                name = world.ltex.get(land.tex_plugin, {}).get(v - 1) if v else None
                is_road[key] = bool(name and road_re.search(name))
                if is_road[key]:
                    names.add(name.lower())
            lut[v] = is_road[key]
        r = (max_y - gy) * T
        c = (gx - min_x) * T
        cell_mask = np.vectorize(lut.get)(land.textures).astype(bool)
        mask[r:r + T, c:c + T] = cell_mask[::-1]          # LAND row 0 is south
    return mask, min_x, max_y, sorted(names)


# ------------------------------------------------------------------ graph

def build_graph(paths, min_x: int, max_y: int, heights: Heights, world):
    """NGLA polylines (texture squares from the top-left) -> nodes and edges in world units."""
    def to_world(c, r):
        return (min_x * CELL + c * SQ, (max_y + 1) * CELL - r * SQ)

    node_id: dict[tuple, int] = {}
    nodes: list[list] = []                                 # [x, y]

    def node(p) -> int:
        k = (round(p[0]), round(p[1]))
        if k not in node_id:
            node_id[k] = len(nodes)
            nodes.append([p[0], p[1]])
        return node_id[k]

    edges = []                                             # (a, b, [(x, y), ...], is_link)
    for p in paths:
        pts = [to_world(float(c), float(r)) for c, r in p.tolist()]
        a, b = node(pts[0]), node(pts[-1])
        if a == b and len(pts) < 4:
            continue
        pts = _densify(_dp(pts, SIMPLIFY_TOL), MAX_SEG)
        edges.append((a, b, pts, False))

    # drop exact duplicate edges (same ends, same length within a square)
    seen, unique = set(), []
    for e in edges:
        L = sum(math.dist(p, q) for p, q in zip(e[2], e[2][1:]))
        k = (min(e[0], e[1]), max(e[0], e[1]), round(L / SQ))
        if k not in seen:
            seen.add(k)
            unique.append(e)
    edges = unique

    stats = {"raw_edges": len(edges)}
    edges, stats["spurs"] = _prune_spurs(edges)
    edges, stats["links"] = _link_gaps(nodes, edges, heights)
    edges, stats["small_pieces"] = _drop_small(edges)
    nodes, edges = _compact(nodes, edges)
    return nodes, edges, stats


def _length(pts) -> float:
    return sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))


def _degrees(edges):
    deg = defaultdict(int)
    for a, b, _, _ in edges:
        deg[a] += 1
        deg[b] += 1
    return deg


def _prune_spurs(edges):
    """Remove short dead-end stubs hanging off a junction (thinning noise), repeatedly."""
    removed = 0
    while True:
        deg = _degrees(edges)
        keep = []
        for e in edges:
            a, b, pts, _ = e
            if _length(pts) < SPUR_MAX and ((deg[a] == 1 and deg[b] >= 3) or (deg[b] == 1 and deg[a] >= 3)):
                deg[a] -= 1
                deg[b] -= 1
                removed += 1
                continue
            keep.append(e)
        if len(keep) == len(edges):
            return edges, removed
        edges = keep


def _link_gaps(nodes, edges, heights: "Heights"):
    """Join each dead end to the nearest point of another road within LINK_DIST: a node,
    or a point inside an edge (the edge is then split there). Skips targets already
    close along the graph, and long links over water."""
    adj = defaultdict(set)
    for a, b, _, _ in edges:
        adj[a].add(b)
        adj[b].add(a)

    def near_in_graph(a, targets: set) -> bool:
        frontier, seen = {a}, {a}
        for _ in range(LINK_MIN_HOPS):
            nxt = set()
            for n in frontier:
                for m in adj[n]:
                    if m in targets:
                        return True
                    if m not in seen:
                        seen.add(m)
                        nxt.add(m)
            frontier = nxt
        return False

    def wet(p, q) -> bool:
        n = max(2, int(math.dist(p, q) // 256))
        under = sum(1 for k in range(n + 1)
                    if heights.at(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) < 0)
        return under > 0

    # candidate points: every point of every edge, hashed by area.
    # entry: (x, y, edge index, point index); point index 0 / last = the edge's end nodes
    grid = defaultdict(list)
    for ei, (a, b, pts, _) in enumerate(edges):
        for pi, (x, y) in enumerate(pts):
            grid[(int(x // LINK_DIST), int(y // LINK_DIST))].append((x, y, ei, pi))

    edges = list(edges)
    splits: dict[int, set] = defaultdict(set)       # edge index -> point indices to split at
    plan = []                                       # (dead end node, edge index, point index)
    for i, (x, y) in enumerate(nodes):
        if len(adj[i]) != 1:
            continue
        gx, gy = int(x // LINK_DIST), int(y // LINK_DIST)
        cands = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for (px, py, ei, pi) in grid[(gx + dx, gy + dy)]:
                    a, b, pts, _ = edges[ei]
                    if i in (a, b):
                        continue
                    d = math.hypot(px - x, py - y)
                    if d < LINK_DIST:
                        cands.append((d, px, py, ei, pi))
        for d, px, py, ei, pi in sorted(cands):
            a, b, pts, _ = edges[ei]
            if near_in_graph(i, {a, b}):
                continue
            if d > LINK_WATER_MAX and wet((x, y), (px, py)):
                continue
            plan.append((i, ei, pi))
            if 0 < pi < len(pts) - 1:
                splits[ei].add(pi)
            adj[i].add(a)                           # so the other end doesn't link back to the same spot
            adj[a].add(i)
            break

    # split edges at the planned points; remember the node each split point became
    point_node: dict[tuple, int] = {}
    new_edges = []
    for ei, (a, b, pts, link) in enumerate(edges):
        cut = sorted(splits.get(ei, ()))
        if not cut:
            new_edges.append((a, b, pts, link))
            continue
        prev_i, prev_n = 0, a
        for pi in cut:
            n = len(nodes)
            nodes.append([pts[pi][0], pts[pi][1]])
            point_node[(ei, pi)] = n
            new_edges.append((prev_n, n, pts[prev_i:pi + 1], link))
            prev_i, prev_n = pi, n
        new_edges.append((prev_n, b, pts[prev_i:], link))

    links, done = [], set()
    for i, ei, pi in plan:
        a, b, pts, _ = edges[ei]
        j = a if pi == 0 else b if pi == len(pts) - 1 else point_node[(ei, pi)]
        k = (min(i, j), max(i, j))
        if i == j or k in done:
            continue
        done.add(k)
        links.append((i, j, _densify([tuple(nodes[i]), tuple(nodes[j])], MAX_SEG), True))
    return new_edges + links, len(links)


def _drop_small(edges):
    """Drop connected road pieces with less than MIN_COMPONENT of road in total."""
    adj = defaultdict(list)
    for ei, (a, b, _, _) in enumerate(edges):
        adj[a].append(ei)
        adj[b].append(ei)
    comp_of: dict[int, int] = {}
    totals = []
    for start in adj:
        if start in comp_of:
            continue
        cid = len(totals)
        total, stack, seen_e = 0.0, [start], set()
        comp_of[start] = cid
        while stack:
            n = stack.pop()
            for ei in adj[n]:
                if ei in seen_e:
                    continue
                seen_e.add(ei)
                a, b, pts, _ = edges[ei]
                total += _length(pts)
                for m in (a, b):
                    if m not in comp_of:
                        comp_of[m] = cid
                        stack.append(m)
        totals.append(total)
    keep = [e for e in edges if totals[comp_of[e[0]]] >= MIN_COMPONENT]
    return keep, sum(1 for t in totals if t < MIN_COMPONENT)


def _compact(nodes, edges):
    """Renumber nodes so only those used by edges remain."""
    used = sorted({n for a, b, _, _ in edges for n in (a, b)})
    remap = {old: new for new, old in enumerate(used)}
    return ([nodes[o] for o in used],
            [(remap[a], remap[b], pts, link) for a, b, pts, link in edges])


# ------------------------------------------------------------------ output

def write_lua(path: Path, nodes, edges, heights: Heights, world, meta: dict):
    """Compact Lua: numbers packed into strings (one constant per edge), decoded at load.
    Keeps the chunk far below LuaJIT's per-function constant limit."""
    regions: list[str] = []
    region_idx: dict[str, int] = {}

    def cell_info(x, y):
        c = world.cells.get(("ext", math.floor(x / CELL), math.floor(y / CELL)))
        reg = (c.region or "") if c else ""
        if reg not in region_idx:
            region_idx[reg] = len(regions)
            regions.append(reg)
        named = 1 if (c and c.name) else 0
        return region_idx[reg], named

    node_rows = []
    for x, y in nodes:
        r, named = cell_info(x, y)
        node_rows.append(f"{round(x)} {round(y)} {round(heights.at(x, y))} {r} {named}")

    edge_rows = []
    total = 0.0
    for a, b, pts, link in edges:
        L = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
        total += L
        inner = pts[1:-1]
        named = 0
        for x, y in pts:
            named += cell_info(x, y)[1]
        flat = " ".join(f"{round(x)} {round(y)} {round(heights.at(x, y))}" for x, y in inner)
        # a b length link townShare | x y z x y z ...   (inner points only; ends are the nodes)
        edge_rows.append(f"{a + 1} {b + 1} {round(L)} {1 if link else 0} "
                         f"{round(100 * named / len(pts))}|{flat}")

    def lua_str(s: str) -> str:
        return "[==[" + s + "]==]"

    out = [
        "-- GENERATED by tools/roadgen/export_roads.py. Do not edit.",
        "-- nodes: one per line, 'x y z regionIndex inNamedCell' (1-based region index into regions)",
        "-- edges: one per line, 'nodeA nodeB length isLink townPercent|x y z x y z ...' (inner points)",
        "return {",
        f"  version = 1,",
        f"  generated = {json.dumps(meta['generated'])},",
        f"  content = {json.dumps(meta['content'])},",
        f"  contentCount = {meta['content_count']},",
        f"  roadTextures = {len(meta['road_textures'])},",
        "  regions = {" + ", ".join(json.dumps(r) for r in regions) + "},",
        "  nodes = " + lua_str("\n".join(node_rows)) + ",",
        "  edges = " + lua_str("\n".join(edge_rows)) + ",",
        "}",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return {"regions": len(regions), "length_km": total}


def debug_png(path: Path, world, nodes, edges, px: int = 16):
    """Land/water background with roads (white), links (red) and dead ends (orange)."""
    import numpy as np
    from PIL import Image, ImageDraw
    grids = [g for g, l in world.land.items() if l.heights is not None]
    min_x, max_x = min(g[0] for g in grids) - 1, max(g[0] for g in grids) + 1
    min_y, max_y = min(g[1] for g in grids) - 1, max(g[1] for g in grids) + 1
    W, H = (max_x - min_x + 1) * px, (max_y - min_y + 1) * px
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (26, 50, 76)
    step = 64 // px
    for (gx, gy), l in world.land.items():
        if l.heights is None:
            continue
        h = l.heights[:64:step, :64:step][::-1]
        r, c = (max_y - gy) * px, (gx - min_x) * px
        tile = np.where((h > 0)[..., None], np.array((78, 74, 60), np.uint8), np.array((40, 70, 96), np.uint8))
        img[r:r + px, c:c + px] = tile
    im = Image.fromarray(img, "RGB")
    d = ImageDraw.Draw(im)

    def P(x, y):
        return ((x / CELL - min_x) * px, (max_y + 1 - y / CELL) * px)

    deg = defaultdict(int)
    for a, b, pts, link in edges:
        deg[a] += 1
        deg[b] += 1
        d.line([P(*p) for p in pts], fill=(255, 60, 60) if link else (235, 230, 215), width=2 if link else 1)
    for i, (x, y) in enumerate(nodes):
        if deg[i] == 1:
            cx, cy = P(x, y)
            d.ellipse((cx - 1.5, cy - 1.5, cx + 1.5, cy + 1.5), fill=(255, 150, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)


# ------------------------------------------------------------------ main

# Editions: what "release" content is, where the data goes, and (cell_files) which files'
# exterior cells the roads are limited to, by region, leaving out skip_regions.
EDITIONS = {
    "morrowind": dict(content=RELEASE_CONTENT, package="travelers", cell_files=None, skip_regions=set(),
                      road_re=None),
    "cyrodiil": dict(content=["Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm", "Tamriel_Data.esm", "Cyr_Main.ESM"],
                     package="travelers_cyrodiil", cell_files={"cyr_main.esm"},
                     skip_regions={"ascadian isles region"},
                     # Project Cyrodiil's Imperial highway texture is pc_imp_highway_dry_*
                     road_re=re.compile(r"road|beatenpath|cobble|highway", re.I)),
}


def limit_land(world, paths, edition):
    """The land records of the edition's own regions (all of them without cell_files)."""
    if not edition["cell_files"]:
        return world.land
    import esm
    regions = set()
    for p in paths:
        if p.name.lower() in edition["cell_files"]:
            for rec in esm.iter_records(p, {"CELL"}):
                cell = esm.parse_cell(rec)
                if not cell.interior and cell.region:
                    regions.add(cell.region)
    regions -= edition["skip_regions"]
    print(f"Regions: {', '.join(sorted(regions))}")

    def inside(g):
        c = world.cells.get(("ext", g[0], g[1]))
        return c is not None and c.region in regions
    return {g: l for g, l in world.land.items() if inside(g)}


def main() -> int:
    loc = _local_paths()
    ap = argparse.ArgumentParser(description="Export the road network for Travelers of Morrowind.")
    ap.add_argument("--cfg", default=loc.get("openmw_cfg"), help="openmw.cfg of the load order")
    ap.add_argument("--ngla", default=loc.get("ngla_generator"), help="NGLA tools/generator folder")
    ap.add_argument("--out", default=loc.get("out", str(HERE.parent.parent / "mod")),
                    help="mod folder; writes scripts/travelers/generated/roads.lua inside it")
    ap.add_argument("--debug-png", default=str(HERE.parent.parent / "output" / "roads_debug.png"))
    ap.add_argument("--content", help='"release" or a comma-separated list of content files')
    ap.add_argument("--edition", choices=sorted(EDITIONS), default="morrowind",
                    help="which Travelers mod the data is for")
    args = ap.parse_args()
    edition = EDITIONS[args.edition]
    if not args.cfg or not args.ngla:
        ap.error("--cfg and --ngla are required (or set them in paths.local.json)")

    sys.path.insert(0, str(Path(args.ngla)))
    import extract          # noqa: E402  (NGLA generator)
    import landtex
    import ngla_generate
    import render

    t0 = time.time()
    cfg = Path(args.cfg)
    dirs, names = ngla_generate.read_cfg(cfg)
    if args.content:
        wanted = edition["content"] if args.content == "release" else [c.strip() for c in args.content.split(",")]
        low = {w.lower() for w in wanted}
        names = [n for n in names if n.lower() in low]
        if len(names) != len(low):
            ap.error(f"--content files missing from the load order: {sorted(low - {n.lower() for n in names})}")
    paths, missing = ngla_generate.resolve(names, dirs)
    print(f"openmw.cfg: {cfg}\ncontent files: {len(paths)} found, {len(missing)} not found")
    for m in missing[:10]:
        print(f"  not found: {m}")

    quiet = lambda *a, **k: None                           # noqa: E731
    world = extract.load_world(paths, log=quiet)
    print(f"Loaded {len(world.cells)} cells, {len(world.land)} land records ({time.time() - t0:.0f}s)")

    all_land = world.land
    world.land = limit_land(world, paths, edition)
    mask, min_x, max_y, road_tex = road_mask(world, edition["road_re"] or landtex.ROAD_TEXTURE)
    print(f"Road textures in use: {len(road_tex)}; road squares: {int(mask.sum())}")
    polylines = render._road_paths(mask)
    heights = Heights(all_land)
    nodes, edges, st = build_graph(polylines, min_x, max_y, heights, world)
    deg = _degrees(edges)
    print(f"Cleanup: {st['raw_edges']} traced edges, {st['spurs']} stubs pruned, "
          f"{st['links']} gap links added, {st['small_pieces']} small pieces dropped")
    print(f"Graph: {len(nodes)} nodes, {len(edges)} edges, "
          f"{sum(1 for v in deg.values() if v == 1)} dead ends, "
          f"{sum(1 for v in deg.values() if v >= 3)} junctions")

    out = Path(args.out) / "scripts" / edition["package"] / "generated" / "roads.lua"
    meta = {"generated": time.strftime("%Y-%m-%d %H:%M"), "content_count": len(paths), "content": args.content or "load order",
            "road_textures": road_tex}
    info = write_lua(out, nodes, edges, heights, world, meta)
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB): {info['length_km'] / 1000:.0f}k game units "
          f"of road, {info['regions']} regions")
    report = HERE.parent.parent / "output" / "road_textures.txt"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(road_tex) + "\n", encoding="utf-8")
    print(f"Road texture list: {report}")
    if args.debug_png:
        debug_png(Path(args.debug_png), world, nodes, edges)
        print(f"Debug map: {args.debug_png}")
    print(f"Done in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
