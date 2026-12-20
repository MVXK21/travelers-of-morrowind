"""Travelers of Cyrodiil - roster generator (Project Cyrodiil: Abecean Shores).

Same output format as build_roster.py, with a stricter pool: everything comes from the
NPCs Cyr_Main.ESM itself defines.
- templates (outfit, faction, dialogue script): Cyr_Main NPCs only, without keys, books or
  scripted items, quest scripts, travel services or a hostile Fight value;
- faces: only heads and hair that Cyr_Main's own NPCs wear, per race and sex;
- names: Cyr_Main's own named NPCs;
- race mix: how often each race appears among the NPCs of that kind (guards as they are).

    python cyrodiil.py [--cfg openmw.cfg] [--ngla path] [--out mod folder] [--content release]

Shares paths.local.json with tools/roadgen.
"""
from __future__ import annotations

import argparse
import json
import random
import struct
import sys
from collections import Counter
from pathlib import Path

import build_roster as base

SOURCE = "cyr_main.esm"
RELEASE_CONTENT = ["Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm", "Tamriel_Data.esm", "Cyr_Main.ESM"]
# Regions of Cyr_Main's exterior cells that aren't Cyrodiil (it also touches a cell at Ebonheart).
NOT_CYRODIIL = {"ascadian isles region"}
# Project Cyrodiil's generic NPC scripts: they only set the kingdom its dialogue filters on.
LOCAL_SCRIPTS = {"t_scnpc_cyr_anvil", "t_scnpc_cyr_sutch"}
# Item scripts that are fine on a copy: the Legion cuirasses' uniform check.
ITEM_SCRIPTS = {"legionuniform"}
MAX_TEMPLATES = 16
MIN_RACE_SHARE = 0.005      # leave out races rarer than this among an archetype's people
MIN_HEADS = 2               # ...and those without at least this many faces for both sexes

GOLD, STIRK, DASEK, GILDED = "gold coast", "stirk isle", "dasek marsh", "gilded hills"


def guards(prefix, kinds=("FS", "FW", "MS", "MW", "AFS", "AFW", "AMS", "AMW")):
    return [f"{prefix}_{k}".lower() for k in kinds]


# races: "own" = the mix among the archetype's own templates, "people" = all ordinary folk
ARCHETYPES = [
    # Charach and Brina Cross guards: Anvil's own carry a script that turns them hostile
    # during a quest
    dict(id="anvilguard", name="Anvil Guard", templates=guards("PC_m1_Guard_Cha") + guards("PC_m1_Guard_SC"),
         races="own", group=(1, 3), weights={GOLD: 4, STIRK: 2, DASEK: 2, GILDED: 0.5}),
    dict(id="sutchguard", name="Sutch Guard", templates=guards("PC_m2_Guard_Sut"),
         races="own", group=(1, 3), weights={GILDED: 4, DASEK: 1}),
    dict(id="legion", name="Legion Soldier", classes={"guard", "warrior", "archer"},
         factions={"t_cyr_imperiallegion"}, races="legion", group=(1, 3), weights={"*": 1.5}),
    dict(id="navy", name="Imperial Navy Marine", templates=guards("PC_Guard_Navy"),
         races="own", group=(1, 3), weights={STIRK: 3, GOLD: 1}),
    dict(id="sailor", name="Sailor", classes={"t_glb_sailor"}, factions={""},
         races="people", group=(1, 3), weights={STIRK: 3, GOLD: 1.5}),
    dict(id="traveler", name="Traveler", classes={"t_glb_commoner", "t_glb_scribe", "t_glb_artist", "caretaker"},
         factions={""}, races="people", group=(1, 2), weights={"*": 4}),
    dict(id="farmer", name="Farmer", classes={"farmer", "herder"}, factions={""},
         races="people", group=(1, 2), weights={GOLD: 2, GILDED: 2, DASEK: 1, STIRK: 0.5}),
    dict(id="trader", name="Trader", classes={"merchant", "t_glb_traderservice"}, factions={""},
         races="people", group=(1, 2), weights={"*": 2}),
    dict(id="company", name="Abecean Trading Company Agent", classes=None, factions={"t_cyr_abeceantradingcompany"},
         races="people", group=(1, 2), weights={GOLD: 1, STIRK: 1.5}),
    # few pilgrims have a plain outfit: paupers and wandering monks lend theirs
    dict(id="pilgrim", name="Pilgrim", classes={"pilgrim", "t_glb_pauper", "monk"}, factions={"", "t_cyr_kingdomsutch"},
         races="people", group=(1, 3), weights={"*": 2}),
    dict(id="cult", name="Imperial Cult Priest", classes={"t_glb_priest", "monk", "t_glb_healer"},
         factions={"t_cyr_imperialcult", "t_cyr_itinerantpriests"}, races="people", group=(1, 2), weights={"*": 1}),
    dict(id="mage", name="Mages Guild Journeyman", classes=None, factions={"t_cyr_magesguild"},
         races="people", group=(1, 2), weights={"*": 1}),
    dict(id="fighter", name="Fighters Guild Escort", classes=None, factions={"t_cyr_fightersguild"},
         races="people", group=(1, 2), weights={"*": 1}),
]
NOT_A_TEMPLATE = ("dead", "corpse", "vampire", "ghost", "test", "slave", "hostage", "prisoner", "mannequin", "template",
                  "bandit")
FOREIGN_FACTIONS = {"hlaalu", "t_cyr_darkbrotherhood", "t_cyr_vampirumorder"}


def load(cfg: Path, ngla: Path, content: str | None):
    sys.path.insert(0, str(ngla))
    import esm
    import ngla_generate
    dirs, names = ngla_generate.read_cfg(cfg)
    if content:
        wanted = RELEASE_CONTENT if content == "release" else [c.strip() for c in content.split(",")]
        names = base.select_content(names, ",".join(wanted))
    paths, missing = ngla_generate.resolve(names, dirs)
    print(f"content files: {len(paths)} found, {len(missing)} not found")
    s = lambda sub, k: esm.cstr(sub.get(k, b"")).strip()                     # noqa: E731
    npcs, bodies, regions, barred = {}, {}, set(), {}
    for p in paths:
        if p.name.lower() == SOURCE:
            for rec in esm.iter_records(p, {"CELL"}):
                cell = esm.parse_cell(rec)
                if not cell.interior and cell.region and cell.region not in NOT_CYRODIIL:
                    regions.add(cell.region)
        for rec in esm.iter_records(p, {"NPC_", "BODY", "MISC", "BOOK", "WEAP", "ARMO", "CLOT", "INGR", "ALCH"}):
            sub, items = {}, []
            for n, v in rec.subs:
                if n == "NPCO":
                    items.append(esm.cstr(v[4:]).lower())
                elif n not in sub:
                    sub[n] = v
            sub["_travel"] = any(n == "DODT" for n, _ in rec.subs)
            rid = s(sub, "NAME").lower()
            if not rid:
                continue
            if rec.type == "NPC_":
                if "DELE" in sub:
                    npcs.pop(rid, None)
                    continue
                a = sub.get("AIDT", b"")
                npcs[rid] = dict(
                    origin=npcs[rid]["origin"] if rid in npcs else p.name, name=s(sub, "FNAM"),
                    race=s(sub, "RNAM").lower(), cls=s(sub, "CNAM").lower(), faction=s(sub, "ANAM").lower(),
                    script=s(sub, "SCRI"), head=s(sub, "BNAM").lower(), hair=s(sub, "KNAM").lower(), items=items,
                    flags=struct.unpack_from("<I", sub["FLAG"])[0] if "FLAG" in sub else 0,
                    fight=a[2] if len(a) > 2 else 0, travel=sub["_travel"])
            elif rec.type == "BODY":
                bd = sub.get("BYDT", b"")
                if len(bd) >= 4:
                    bodies[rid] = dict(origin=bodies[rid]["origin"] if rid in bodies else p.name, part=bd[0],
                                       vampire=bd[1], female=bool(bd[2] & 1), race=s(sub, "FNAM").lower())
            else:
                # what a copy of an NPC must not carry: keys, books and notes, scripted items
                barred[rid] = (rec.type == "BOOK" or s(sub, "SCRI").lower() not in ITEM_SCRIPTS | {""}
                               or (rec.type == "MISC" and "key" in rid))
    return npcs, bodies, regions, barred


def main() -> int:
    loc_file = base.ROADGEN / "paths.local.json"
    loc = json.loads(loc_file.read_text()) if loc_file.exists() else {}
    ap = argparse.ArgumentParser()
    ap.add_argument("--cfg", default=loc.get("openmw_cfg"))
    ap.add_argument("--ngla", default=loc.get("ngla_generator"))
    ap.add_argument("--out", default=str(base.HERE.parent.parent / "cyrodiil" / "src"))
    ap.add_argument("--content", help='"release" or a comma-separated list of content files')
    args = ap.parse_args()
    npcs, bodies, regions, barred = load(Path(args.cfg), Path(args.ngla), args.content)
    people = {rid: n for rid, n in npcs.items() if n["origin"].lower() == SOURCE}
    print(f"{SOURCE}: {len(people)} NPCs; regions: {', '.join(sorted(regions))}")

    # faces its people wear
    face: dict = {}
    for n in people.values():
        if "vampire" in n["cls"]:
            continue
        sex = "f" if n["flags"] & base.FLAG_FEMALE else "m"
        for slot, part, pid in (("heads", 0, n["head"]), ("hairs", 1, n["hair"])):
            b = bodies.get(pid)
            if b and b["part"] == part and not b["vampire"] and b["race"] == n["race"] and b["female"] == (sex == "f"):
                lst = (face.setdefault(b["origin"], {}).setdefault(n["race"], {})
                           .setdefault(sex, {"heads": [], "hairs": []})[slot])
                if pid not in lst:
                    lst.append(pid)
    for f in face.values():
        for r in f.values():
            for x in r.values():
                x["heads"].sort()
                x["hairs"].sort()

    def worn(race, sex, slot):
        return sum(len(f.get(race, {}).get(sex, {}).get(slot, ())) for f in face.values())

    def usable(race):
        return all(worn(race, x, "heads") >= MIN_HEADS and worn(race, x, "hairs") >= 1 for x in "mf")

    def mix(records):
        c = Counter(n["race"] for n in records if usable(n["race"]))
        total = sum(c.values()) or 1
        return {r: round(100 * k / total, 1) for r, k in c.most_common() if k / total >= MIN_RACE_SHARE}

    def why_not(rid, n):
        if n["fight"] > base.MAX_FIGHT:
            return "hostile"
        if n["script"].lower() not in LOCAL_SCRIPTS:
            return "own script"
        if n["flags"] & base.FLAG_ESSENTIAL or n["travel"]:
            return "essential or travel service"
        if len(n["items"]) < 2:
            return "no outfit"
        if any(barred.get(i) for i in n["items"]):
            return "key, book or scripted item"
        if any(w in rid + " " + n["name"].lower() for w in NOT_A_TEMPLATE):
            return "special"
        return None

    folk = mix([n for n in people.values() if n["cls"] != "guard" and n["faction"] not in FOREIGN_FACTIONS])
    legion = mix([n for n in people.values() if n["faction"] == "t_cyr_imperiallegion"])
    print("race mix, people:", folk)
    print("race mix, legion:", legion)
    rng = random.Random(7)
    archetypes = []
    for a in ARCHETYPES:
        if "templates" in a:
            cands = [t for t in a["templates"] if t in people]
        else:
            cands = [rid for rid, n in sorted(people.items())
                     if (a["classes"] is None or n["cls"] in a["classes"])
                     and (n["faction"] in a["factions"] if a["factions"] is not None
                          else n["faction"] not in FOREIGN_FACTIONS)]
        skipped = Counter(filter(None, (why_not(t, people[t]) for t in cands)))
        tpl = [t for t in cands if not why_not(t, people[t])]
        n_ok = len(tpl)
        if len(tpl) > MAX_TEMPLATES:
            rng.shuffle(tpl)
            tpl = tpl[:MAX_TEMPLATES]
        if not tpl:
            raise SystemExit(f"{a['id']}: no templates left ({dict(skipped)})")
        races = {"people": folk, "legion": legion}.get(a["races"]) or mix([people[t] for t in tpl])
        archetypes.append(dict(id=a["id"], name=a["name"],
                               templates=[{"id": t, "file": people[t]["origin"]} for t in sorted(tpl)], races=races,
                               groupMin=a["group"][0], groupMax=a["group"][1], weights=a["weights"]))
        print(f"  {a['id']}: {len(tpl)} of {n_ok} usable (skipped {dict(skipped)}): "
              + ", ".join(people[t]["name"] for t in sorted(tpl)[:5]))

    races = {r for a in archetypes for r in a["races"]}
    face = {f: {r: s for r, s in rs.items() if r in races} for f, rs in face.items()}
    face = {f: rs for f, rs in face.items() if rs}
    for r in sorted(races):
        print(f"  faces {r}: " + ", ".join(f"{x} {worn(r, x, 'heads')} heads/{worn(r, x, 'hairs')} hairs" for x in "mf"))
    count = Counter(n["name"].lower() for n in people.values())
    names = base.name_pools(people, races, {nm for nm, c in count.items() if c > 2})
    for f, rs in names.items():
        for r in sorted(rs):
            print(f"  names {r}: " + ", ".join(f"{x} {len(p['first'])}/{len(p['last'])}/{len(p['single'])}"
                                               for x, p in rs[r].items()))

    out = Path(args.out) / "scripts" / "travelers_cyrodiil" / "generated" / "roster.lua"
    out.parent.mkdir(parents=True, exist_ok=True)
    body = base.lua(dict(version=2, content=args.content or "load order", archetypes=archetypes, faces=face, names=names,
                         cyrodiilRegions={r: True for r in sorted(regions)}))
    out.write_text("-- GENERATED by tools/rostergen/cyrodiil.py. Do not edit.\nreturn " + body + "\n", encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
