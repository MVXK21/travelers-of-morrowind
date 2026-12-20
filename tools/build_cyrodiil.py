"""Build Travelers of Cyrodiil from the Travelers of Morrowind engine.

The scripts in mod/scripts/travelers are copied under their own names (folder, events,
settings, interface), so both mods can run side by side: global events reach every
global script, and each mod must only hear its own. Data and texts come from cyrodiil/src
(tools/rostergen/cyrodiil.py and tools/roadgen/export_roads.py --edition cyrodiil).
Every replacement must match, and nothing of the original's names may be left over.

    python tools/build_cyrodiil.py        writes cyrodiil/mod
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "mod" / "scripts" / "travelers"
SRC = ROOT / "cyrodiil" / "src"
OUT = ROOT / "cyrodiil" / "mod"
VERSION = "0.1.0"
PACKAGE = "travelers_cyrodiil"

# in every script (the order matters)
RENAMES = [
    ("scripts.travelers.", f"scripts.{PACKAGE}."),
    ("scripts/travelers/", f"scripts/{PACKAGE}/"),
    ("TravelersOfMorrowind", "TravelersOfCyrodiil"),
    ("Travelers of Morrowind", "Travelers of Cyrodiil"),
    ("Travelers_", "TravelersCyrodiil_"),
    ("[Travelers] ", "[Travelers Cyrodiil] "),
    ('"[Travelers]" prefix', '"[Travelers Cyrodiil]" prefix'),
]
# file -> exact edits, each matching once
EDITS = {
    "global.lua": [
        ("interfaceName = 'Travelers',", "interfaceName = 'TravelersCyrodiil',"),
        ("roster.morrowindRegions[region]", "roster.cyrodiilRegions[region]"),
        ("-- Morrowind, the global script picks", "-- Cyrodiil, the global script picks"),
        # Both mods publish identities in one section (Living Morrowind's patch reads it), and
        # Travelers of Morrowind resets it on load: publish ours after every onLoad has run.
        ("""    -- the storage section is rebuilt from our own state, so it never holds stale entries
    local values = {}
    for id, t in pairs(S.travelers) do
        if t.who and t.obj and t.obj:isValid() then values[id] = t.who end
    end
    IDENTITY:reset(values)
end
""", """    republish = true        -- on the first update: see onUpdate
end
"""),
        ("""local function onUpdate(dt)
    if dt <= 0 then return end
""", """-- The identity section is shared with Travelers of Morrowind, which rebuilds it on load;
-- ours go in after that. It is temporary storage, so it starts empty in every game.
local republish = false
local function onUpdate(dt)
    if republish then
        republish = false
        for _, t in pairs(S.travelers) do
            if t.obj then publish(t) end
        end
    end
    if dt <= 0 then return end
"""),
    ],
}
LEFTOVERS = re.compile(r"scripts[./]travelers[./]|TravelersOfMorrowind|morrowindRegions|\[Travelers\]|"
                       r"Travelers_|interfaceName = 'Travelers'|IDENTITY:reset")


def convert(name: str, text: str) -> str:
    text = text.replace("\r\n", "\n")
    for a, b in RENAMES:
        text = text.replace(a, b)
    for a, b in EDITS.get(name, []):
        if text.count(a) != 1:
            raise SystemExit(f"{name}: edit matches {text.count(a)} times (expected 1): {a[:70]!r}")
        text = text.replace(a, b)
    if name == "global.lua":
        text, n = re.subn(r"local VERSION = '[^']+'", f"local VERSION = '{VERSION}'", text)
        if n != 1:
            raise SystemExit("global.lua: VERSION not found")
    left = LEFTOVERS.search(text)
    if left:
        raise SystemExit(f"{name}: original name left over: {left.group(0)!r}")
    return text


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    scripts = OUT / "scripts" / PACKAGE
    (scripts / "generated").mkdir(parents=True)
    for p in sorted(ENGINE.glob("*.lua")):
        (scripts / p.name).write_text(convert(p.name, p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    for n in ("roads.lua", "roster.lua"):
        shutil.copy2(SRC / "scripts" / PACKAGE / "generated" / n, scripts / "generated" / n)
    shutil.copytree(SRC / "l10n", OUT / "l10n")
    entry = convert("omwscripts", (ROOT / "mod" / "TravelersOfMorrowind.omwscripts").read_text(encoding="utf-8"))
    (OUT / "TravelersOfCyrodiil.omwscripts").write_text(entry, encoding="utf-8", newline="\n")
    print(f"built {OUT}: {sum(1 for p in OUT.rglob('*') if p.is_file())} files, version {VERSION}")


if __name__ == "__main__":
    main()
