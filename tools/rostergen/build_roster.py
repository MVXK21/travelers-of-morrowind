"""Travelers of Morrowind - roster generator.

Reads a load order and writes scripts/travelers/generated/roster.lua:
- archetypes (who travels): template NPC record ids checked against the load order,
  display name, race mix, and region weights;
- faces: playable head and hair body parts per race and sex, so each spawned
  traveler record can get its own face (OpenMW Lua can't list body parts);
- names: first names, surnames and single names per race and sex, from the content's
  own named NPCs;
- regions: which region ids belong to Morrowind (Vvardenfell, the mainland,
  Solstheim), so travelers don't spawn in Skyrim or Cyrodiil for now.

Every template, face, hair and name is tagged with the content file that defines it;
the mod keeps only those whose file is in the player's load order.

    python build_roster.py [--cfg openmw.cfg] [--ngla path] [--out mod folder]
                           [--content release | --content "A.esm,B.esp"]

--content release builds the data shipped with the mod (base game + Tamriel Rebuilt);
without --content, the whole load order of the openmw.cfg is used (personal data).

Shares paths.local.json with tools/roadgen.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROADGEN = HERE.parent / "roadgen"

# Morrowind's regions are those its exterior cells use in these files (Tamriel_Data defines
# Cyrodiil and Skyrim regions too, so defining a region doesn't make it Morrowind's).
MORROWIND_CELL_FILES = {"morrowind.esm", "bloodmoon.esm", "tr_mainland.esm"}
# The content the released data is built from (each part optional in the player's game).
RELEASE_CONTENT = ["Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm", "Tamriel_Data.esm", "TR_Mainland.esm"]
VANILLA = {"morrowind.esm", "tribunal.esm", "bloodmoon.esm"}

DUNMER = {"dark elf": 1}
LEGION_RACES = {"imperial": 40, "breton": 15, "nord": 20, "redguard": 15, "dark elf": 6, "wood elf": 4}
CIVIL_RACES = {"dark elf": 55, "imperial": 10, "breton": 7, "nord": 7, "redguard": 5, "wood elf": 4,
               "high elf": 4, "orc": 3, "argonian": 3, "khajiit": 2}
GUILD_RACES = {"dark elf": 25, "imperial": 20, "breton": 15, "nord": 10, "redguard": 10, "high elf": 8,
               "wood elf": 6, "orc": 4, "argonian": 1, "khajiit": 1}

# Region weights: keys are substrings of region ids ("*" = any Morrowind region).
VVARDENFELL_HLAALU = ["ascadian isles", "bitter coast", "west gash"]
REDORAN = ["west gash", "ashlands", "armun ashlands", "velothi mountains"]
TELVANNI = ["azura's coast", "sheogorad", "molag mar", "molagreahd", "telvanni isles", "boethiah's spine",
            "aanthirin"]
HLAALU_TR = ["lan orethan", "alt orethan", "aanthirin", "roth roryn", "thirr valley"]
TEMPLE = ["ascadian isles", "molag mar", "azura's coast", "ashlands", "grazelands", "mephalan vales",
          "sacred lands", "nedothril"]
ASH = ["ashlands", "grazelands", "molag mar", "molagreahd", "armun ashlands"]

# name: display name (None = keep the template's); templates: explicit ids or a filter;
# group: (min, max) people walking together; weights: base weight per region match.
ARCHETYPES = [
    dict(id="legion", name=None, templates=["imperial guard", "imperial archer"], races=LEGION_RACES,
         group=(1, 3), weights={"*": 3}),
    dict(id="hlaalu", name=None, templates=["hlaalu guard", "hlaalu guard_outside", "hlaalu sharpshooter"],
         races=DUNMER, group=(1, 2), weights={**{r: 3 for r in VVARDENFELL_HLAALU + HLAALU_TR}}),
    dict(id="redoran", name=None, templates=["redoran guard male", "redoran guard female"],
         races=DUNMER, group=(1, 2), weights={r: 3 for r in REDORAN}),
    dict(id="telvanni", name=None, templates=["telvanni guard", "ab_telvanniguardf"],
         races=DUNMER, group=(1, 2), weights={r: 3 for r in TELVANNI}),
    dict(id="ordinator", name=None, templates=["ordinator wander"], races=DUNMER, group=(1, 2),
         weights={"*": 0.5, **{r: 1.5 for r in TEMPLE}}),
    dict(id="armiger", name=None, templates=["buoyant armiger_wander"], races=DUNMER, group=(1, 1),
         weights={"*": 0.4}),
    dict(id="pilgrim", name="Pilgrim", filter=dict(classes={"pilgrim", "monk"}, factions={"", "temple"}),
         races={"dark elf": 1}, group=(1, 3), weights={"*": 2, **{r: 4 for r in TEMPLE}}),
    dict(id="traveler", name="Traveler", filter=dict(classes={"commoner", "pilgrim", "agent"}, factions={""}),
         races=CIVIL_RACES, group=(1, 2), weights={"*": 4}),
    dict(id="trader", name="Trader", filter=dict(classes={"trader", "pawnbroker", "merchant"}, factions={""}),
         races=CIVIL_RACES, group=(1, 2), weights={"*": 2}),
    dict(id="mage", name="Mages Guild Journeyman", filter=dict(classes=None, factions={"mages guild"}),
         races=GUILD_RACES, group=(1, 2), weights={"*": 1}),
    dict(id="fighter", name="Fighters Guild Escort", filter=dict(classes=None, factions={"fighters guild"}),
         races=GUILD_RACES, group=(1, 2), weights={"*": 1}),
    dict(id="cult", name="Imperial Cult Lay Healer", filter=dict(classes=None, factions={"imperial cult"}),
         races=GUILD_RACES, group=(1, 1), weights={"*": 0.6}),
    dict(id="ashlander", name=None, filter=dict(classes={"hunter", "scout", "warrior", "archer", "herder"},
                                                factions={"ashlanders"}),
         races=DUNMER, group=(1, 3), weights={r: 2 for r in ASH}),
]
MAX_TEMPLATES = 8
MAX_FIGHT = 40          # templates more aggressive than this are bandits or monsters in disguise
FLAG_FEMALE, FLAG_ESSENTIAL = 0x1, 0x2


def select_content(names: list[str], content: str | None) -> list[str]:
    """The load order's content files, or only those listed (kept in load order)."""
    if not content:
        return names
    wanted = RELEASE_CONTENT if content == "release" else [c.strip() for c in content.split(",") if c.strip()]
    low = {w.lower() for w in wanted}
    picked = [n for n in names if n.lower() in low]
    have = {n.lower() for n in picked}
    missing = [w for w in wanted if w.lower() not in have]
    if missing:
        raise SystemExit(f"--content files not in the openmw.cfg load order: {missing}")
    return picked


def load(cfg: Path, ngla: Path, content: str | None = None):
    sys.path.insert(0, str(ngla))
    import esm
    import ngla_generate
    dirs, names = ngla_generate.read_cfg(cfg)
    names = select_content(names, content)
    paths, missing = ngla_generate.resolve(names, dirs)
    print(f"content files: {len(paths)} found, {len(missing)} not found")

    npcs, bodies, regions, region_origin = {}, {}, {}, {}
    mw_regions: set = set()
    for p in paths:
        if p.name.lower() in MORROWIND_CELL_FILES:
            for rec in esm.iter_records(p, {"CELL"}):
                cell = esm.parse_cell(rec)
                if not cell.interior and cell.region:
                    mw_regions.add(cell.region)
        for rec in esm.iter_records(p, {"NPC_", "BODY", "REGN"}):
            sub = dict()
            items = 0
            for n, v in rec.subs:
                if n == "NPCO":
                    items += 1
                elif n not in sub:
                    sub[n] = v
            rid = esm.cstr(sub.get("NAME", b"")).lower()
            if not rid:
                continue
            deleted = "DELE" in sub
            if rec.type == "NPC_":
                if deleted:
                    npcs.pop(rid, None)
                    continue
                npdt = sub.get("NPDT", b"")
                aidt = sub.get("AIDT", b"")
                first_file = npcs[rid]["origin"] if rid in npcs else p.name
                npcs[rid] = dict(origin=first_file,
                    name=esm.cstr(sub.get("FNAM", b"")), race=esm.cstr(sub.get("RNAM", b"")).lower(),
                    cls=esm.cstr(sub.get("CNAM", b"")).lower(), faction=esm.cstr(sub.get("ANAM", b"")).lower(),
                    script=esm.cstr(sub.get("SCRI", b"")), items=items,
                    flags=struct.unpack_from("<I", sub["FLAG"])[0] if "FLAG" in sub else 0,
                    level=struct.unpack_from("<h", npdt)[0] if len(npdt) >= 2 else 0, file=p.name,
                    fight=aidt[2] if len(aidt) >= 3 else 0)
            elif rec.type == "BODY":
                if deleted:
                    bodies.pop(rid, None)
                    continue
                bd = sub.get("BYDT", b"")
                if len(bd) < 4:
                    continue
                part, vampire, flags, kind = bd[0], bd[1], bd[2], bd[3]
                bodies[rid] = dict(origin=bodies[rid]["origin"] if rid in bodies else p.name,
                                   part=part, vampire=vampire, female=bool(flags & 1),
                                   playable=not (flags & 2), kind=kind,
                                   race=esm.cstr(sub.get("FNAM", b"")).lower())
            elif rec.type == "REGN":
                regions[rid] = esm.cstr(sub.get("FNAM", b"")) or rid
                region_origin.setdefault(rid, p.name.lower())
    return npcs, bodies, regions, mw_regions


def pick_templates(arch, npcs, rng):
    """Template ids for an archetype. Filtered picks take up to MAX_TEMPLATES from each
    source (the base game together, every other content file on its own), so a player
    without one of them still has templates."""
    if "templates" in arch:
        ok, bad = [], []
        for t in arch["templates"]:
            if t not in npcs:
                bad.append(t)
            elif npcs[t]["fight"] > MAX_FIGHT:
                print(f"  {arch['id']}: template {t} skipped, Fight {npcs[t]['fight']}")
            else:
                ok.append(t)
        if bad:
            print(f"  {arch['id']}: missing templates {bad}")
        return ok
    f = arch["filter"]
    cands = []
    for rid, n in npcs.items():
        if n["script"] or n["flags"] & FLAG_ESSENTIAL or n["items"] < 2 or n["fight"] > MAX_FIGHT:
            continue
        if f["classes"] is not None and n["cls"] not in f["classes"]:
            continue
        if n["faction"] not in f["factions"]:
            continue
        low = rid + " " + n["name"].lower()
        if any(w in low for w in ("dead", "corpse", "vampire", "ghost", "test", "dream", "slave", "_q",
                                  "hostage", "prisoner", "mannequin", "template")):
            continue
        cands.append(rid)
    by_source: dict = {}
    for rid in sorted(cands):
        o = npcs[rid]["origin"].lower()
        by_source.setdefault("vanilla" if o in VANILLA else o, []).append(rid)
    out = []
    for src in sorted(by_source):
        lst = by_source[src]
        rng.shuffle(lst)
        out += lst[:MAX_TEMPLATES]
    return sorted(out)


def faces(bodies, races):
    """{content file: {race: {sex: {heads, hairs}}}}"""
    out = {}
    for rid, b in bodies.items():
        if b["kind"] != 0 or b["vampire"] or not b["playable"] or b["part"] not in (0, 1):
            continue
        if b["race"] not in races:
            continue
        if any(w in rid for w in ("vampire", "_v_", "skeleton", "mask")):
            continue
        sex = "f" if b["female"] else "m"
        slot = "heads" if b["part"] == 0 else "hairs"
        (out.setdefault(b["origin"], {}).setdefault(b["race"], {})
            .setdefault(sex, {"heads": [], "hairs": []})[slot].append(rid))
    for f in out.values():
        for r in f.values():
            for s in r.values():
                s["heads"].sort()
                s["hairs"].sort()
    return out


NAME_WORD = re.compile(r"^[A-Z][A-Za-z'\-]+$")
SURNAME_WORD = re.compile(r"^(?:gr[ao]-)?[A-Za-z][A-Za-z'\-]+$")
MAX_NAMES = 400
TWO_PART_MIN = 100   # races with fewer distinct first names use single (whole) names only
NOT_A_NAME = {"old", "young", "uncle", "aunt", "brother", "sister", "mother", "father", "lady", "lord",
              "master", "mistress", "sir", "dame", "captain", "drowned", "dead", "shady", "shade", "mad",
              "crazed", "sick", "lost", "little", "big", "fat", "the", "slave", "kitty", "salvager",
              "reflection", "sworn-sword", "skooma-crazed", "salt-mane", "four-eyes", "eye-fly", "sick-claw",
              "drunk", "ghost", "spirit", "wandering", "mysterious", "strange", "hooded", "masked"}


def name_pools(npcs, races, generic: set[str]):
    """{content file: {race: {sex: {first, last, single}}}}: first names and surnames
    (surnames by sex too: orc gro-/gra-) and single names from the content's own named
    NPCs, so generated travelers sound like the setting. Merged per player load order
    by the mod, which also decides two-part vs single names (see global.lua)."""
    out = {}
    by_file: dict = {}
    for n in npcs.values():
        by_file.setdefault(n["origin"], []).append(n)
    for file, lst in sorted(by_file.items()):
        pools = _name_pools(lst, races, generic)
        if pools:
            out[file] = pools
    return out


def _name_pools(npcs, races, generic: set[str]):
    first: dict = {}
    last: dict = {}
    whole: dict = {}
    for n in npcs:
        name, race = n["name"].strip(), n["race"]
        if race not in races or not name or name.lower() in generic or n["script"].lower().startswith("gvea"):
            continue
        sex = "f" if n["flags"] & FLAG_FEMALE else "m"
        parts = name.split()
        if any(p.lower() in NOT_A_NAME for p in parts):
            continue
        if len(parts) == 1 and NAME_WORD.match(parts[0]):
            whole.setdefault(race, {}).setdefault(sex, set()).add(parts[0])
        elif len(parts) == 2 and NAME_WORD.match(parts[0]) and SURNAME_WORD.match(parts[1]):
            first.setdefault(race, {}).setdefault(sex, set()).add(parts[0])
            last.setdefault(race, {}).setdefault(sex, set()).add(parts[1])
    out = {}
    for race in races:
        r = {}
        for sex in ("m", "f"):
            f = sorted(first.get(race, {}).get(sex, ()))[:MAX_NAMES]
            l = sorted(last.get(race, {}).get(sex, set()) | (last.get(race, {}).get("m" if sex == "f" else "f", set())
                                                          if race != "orc" else set()))[:MAX_NAMES]
            w = sorted(whole.get(race, {}).get(sex, ()))[:MAX_NAMES]
            if f or w:
                r[sex] = {"first": f, "last": l, "single": w}
        if r:
            out[race] = r
    return out


def lua(v, indent=0) -> str:
    pad = "  " * indent
    if isinstance(v, dict):
        if not v:
            return "{}"
        items = []
        for k, x in v.items():
            key = k if isinstance(k, str) and k.isidentifier() else f"[{json.dumps(k)}]"
            items.append(f"{pad}  {key} = {lua(x, indent + 1)}")
        return "{\n" + ",\n".join(items) + f"\n{pad}}}"
    if isinstance(v, (list, tuple)):
        if all(not isinstance(x, (dict, list, tuple)) for x in v):
            return "{" + ", ".join(lua(x) for x in v) + "}"
        return "{\n" + ",\n".join(f"{pad}  {lua(x, indent + 1)}" for x in v) + f"\n{pad}}}"
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "nil"
    return json.dumps(v, ensure_ascii=False)


def main() -> int:
    loc = json.loads((ROADGEN / "paths.local.json").read_text()) if (ROADGEN / "paths.local.json").exists() else {}
    ap = argparse.ArgumentParser()
    ap.add_argument("--cfg", default=loc.get("openmw_cfg"))
    ap.add_argument("--ngla", default=loc.get("ngla_generator"))
    ap.add_argument("--out", default=loc.get("out", str(HERE.parent.parent / "mod")))
    ap.add_argument("--content", help='"release" or a comma-separated list of content files')
    args = ap.parse_args()

    npcs, bodies, regions, mw_region_set = load(Path(args.cfg), Path(args.ngla), args.content)
    print(f"NPC records: {len(npcs)}, body parts: {len(bodies)}, regions: {len(regions)}")
    rng = random.Random(7)

    archetypes, all_races = [], set()
    for a in ARCHETYPES:
        tpl = pick_templates(a, npcs, rng)
        if not tpl:
            print(f"  {a['id']}: no templates found, skipped")
            continue
        all_races |= set(a["races"])
        archetypes.append(dict(id=a["id"], name=a["name"],
                               templates=[{"id": t, "file": npcs[t]["origin"]} for t in tpl], races=a["races"],
                               groupMin=a["group"][0], groupMax=a["group"][1], weights=a["weights"]))
        desc = ", ".join(f"{t} ({npcs[t]['name']}, {npcs[t]['cls']}, {npcs[t]['faction'] or '-'})" for t in tpl[:4])
        print(f"  {a['id']}: {len(tpl)} templates: {desc}{' ...' if len(tpl) > 4 else ''}")

    face = faces(bodies, all_races)
    for file in sorted(face):
        n_heads = sum(len(s["heads"]) for r in face[file].values() for s in r.values())
        n_hairs = sum(len(s["hairs"]) for r in face[file].values() for s in r.values())
        print(f"  faces from {file}: {n_heads} heads, {n_hairs} hairs")
    mw_regions = sorted(mw_region_set)
    print(f"Morrowind regions: {len(mw_regions)}")

    from collections import Counter
    name_count = Counter(n["name"].strip().lower() for n in npcs.values())
    generic = {nm for nm, c in name_count.items() if c > 2}
    names = name_pools(npcs, all_races, generic)
    for file in sorted(names):
        n = sum(len(s["first"]) + len(s["single"]) for r in names[file].values() for s in r.values())
        print(f"  names from {file}: {n}")

    out = Path(args.out) / "scripts" / "travelers" / "generated" / "roster.lua"
    out.parent.mkdir(parents=True, exist_ok=True)
    body = lua(dict(version=2, content=args.content or "load order", archetypes=archetypes, faces=face,
                    names=names, morrowindRegions={r: True for r in mw_regions}))
    out.write_text("-- GENERATED by tools/rostergen/build_roster.py. Do not edit.\nreturn " + body + "\n",
                   encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
