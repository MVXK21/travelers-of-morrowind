"""Build the Living Morrowind patch for Travelers of Morrowind.

Copies the Living Morrowind scripts that name or identify NPCs, applies small anchored
edits so travelers are known by their Travelers key and personal name, and writes them
with the bridge module into a patch mod folder that overrides Living Morrowind's files.
Every anchor must match exactly once: if Living Morrowind changes, the build stops and
says which edit no longer fits, instead of writing a half-patched file.

    python build_lm_patch.py [--lm "path/to/Living Morrowind"] [--out lm-patch/mod]
                             [--install-addon]

--install-addon also copies addons/travelers_addon.py into Living Morrowind's own
addons folder: the daemon runs from that folder, not through Mod Organizer.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
SRC = PROJECT / "lm-patch" / "src"
LOCAL = PROJECT / "tools" / "roadgen" / "paths.local.json"   # {"living_morrowind": "..."}, machine-specific
DEFAULT_LM = json.loads(LOCAL.read_text()).get("living_morrowind") if LOCAL.exists() else None

PATCH_VERSION = "0.1.3"    # the patch's own version: it follows Living Morrowind, not the main mod

REQ = "local travBridge = require('scripts.living_morrowind.travelers_bridge')"

# file -> list of (description, old, new) or (description, regex, new, "re")
EDITS = {
    "sent_serialize.lua": [
        ("require the bridge", "local serialize = {}\n", "local serialize = {}\n" + REQ + "\n"),
        ("getNPCName: traveler's personal name",
         '    end)\n    return name or "Unknown"\nend\n\n-- Race display name',
         '    end)\n    name = travBridge.name(actor, name)\n    return name or "Unknown"\nend\n\n-- Race display name'),
        ("serializeNPC: traveler key, name and traveler info",
         '        id                = actor.recordId or "unknown",\n        name              = rec.name or "Unknown",\n',
         '        id                = travBridge.key(actor) or "unknown",\n'
         '        name              = travBridge.name(actor, rec.name) or "Unknown",\n'
         '        traveler          = travBridge.describe(actor),\n'),
        ("getObjectName: traveler's personal name",
         "    end)\n    return name\nend\n\nfunction serialize.getRaycastObject()",
         "    end)\n    name = travBridge.name(ref, name)\n    return name\nend\n\nfunction serialize.getRaycastObject()"),
        ("nearby entities: traveler key and name",
         '                id = ref.recordId or "unknown",\n                name = recName,\n',
         '                id = travBridge.key(ref) or "unknown",\n                name = travBridge.name(ref, recName),\n'),
    ],
    "openmw_main.lua": [
        ("require the bridge",
         "local sentSer  = require('scripts.living_morrowind.sent_serialize')\n",
         "local sentSer  = require('scripts.living_morrowind.sent_serialize')\n" + REQ + "\n"),
        ("chat request: traveler key and name",
         "        reqCounter = reqCounter + 1\n        local reqId = tostring(os.time()) .. \"_\" .. tostring(reqCounter)\n\n"
         "        local payload = string.format(\n            '{\"command\":\"dialogue\"",
         "        if targetNPC then\n"
         "            npcId = travBridge.key(targetNPC) or npcId\n"
         "            npcName = travBridge.name(targetNPC, npcName)\n"
         "        end\n\n"
         "        reqCounter = reqCounter + 1\n        local reqId = tostring(os.time()) .. \"_\" .. tostring(reqCounter)\n\n"
         "        local payload = string.format(\n            '{\"command\":\"dialogue\""),
        ("vanilla dialogue log: traveler key",
         "        local npcId = (actor and actor.recordId) or actorName:lower()\n",
         "        local npcId = (actor and travBridge.key(actor)) or actorName:lower()\n"),
    ],
    "sent_dialogue_chat.lua": [
        ("require the bridge", "local I       = require('openmw.interfaces')\n",
         "local I       = require('openmw.interfaces')\n" + REQ + "\n"),
        ("chat window request: traveler key",
         "(ipc.escapeJSON(sessionActor.recordId))",
         "(ipc.escapeJSON(travBridge.key(sessionActor) or sessionActor.recordId))"),
    ],
    "sent_followers.lua": [
        ("require the bridge", "local util  = require('openmw.util')\n",
         "local util  = require('openmw.util')\n" + REQ + "\n"),
        ("follower names: traveler's personal name",
         "    pcall(function() name = types.NPC.record(actor).name or name end)\n    return name\n",
         "    pcall(function() name = types.NPC.record(actor).name or name end)\n"
         "    name = travBridge.name(actor, name)\n    return name\n"),
    ],
    "sent_meetups.lua": [
        ("require the bridge", "local util     = require('openmw.util')\n",
         "local util     = require('openmw.util')\n" + REQ + "\n"),
        ("meeting names: traveler's personal name",
         "    pcall(function() name = types.NPC.record(actor).name or name end)\n    return name\n",
         "    pcall(function() name = types.NPC.record(actor).name or name end)\n"
         "    name = travBridge.name(actor, name)\n    return name\n"),
    ],
}

HEADER = ("-- Patched by Travelers of Morrowind (tools/lmpatch/build_lm_patch.py) from Living Morrowind's {name}:\n"
          "-- traveler NPCs are identified by their Travelers key and personal name. Do not edit; rebuild.\n")


def patch_file(src: Path, edits) -> str:
    raw = src.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    for desc, old, new in edits:
        n = text.count(old)
        if n != 1:
            raise SystemExit(f"{src.name}: edit '{desc}' matches {n} times (expected 1). "
                             "Living Morrowind changed: update tools/lmpatch/build_lm_patch.py.")
        text = text.replace(old, new)
    text = HEADER.format(name=src.name) + text
    return text.replace("\n", "\r\n") if crlf else text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lm", default=DEFAULT_LM, help="Living Morrowind mod folder (or paths.local.json)")
    ap.add_argument("--out", default=str(PROJECT / "lm-patch" / "mod"), help="patch mod folder to write")
    ap.add_argument("--install-addon", action="store_true",
                    help="copy the daemon addon into Living Morrowind's addons folder")
    args = ap.parse_args()

    if not args.lm:
        ap.error("--lm is required (or set living_morrowind in tools/roadgen/paths.local.json)")
    lm = Path(args.lm)
    lm_scripts = lm / "scripts" / "living_morrowind"
    out = Path(args.out)
    out_scripts = out / "scripts" / "living_morrowind"
    out_scripts.mkdir(parents=True, exist_ok=True)

    for name, edits in EDITS.items():
        text = patch_file(lm_scripts / name, edits)
        (out_scripts / name).write_bytes(text.encode("utf-8"))
        print(f"patched {name}: {len(edits)} edits")
    shutil.copy2(SRC / "scripts" / "living_morrowind" / "travelers_bridge.lua", out_scripts / "travelers_bridge.lua")
    print("copied travelers_bridge.lua")

    (out / "addons").mkdir(exist_ok=True)
    shutil.copy2(SRC / "addons" / "travelers_addon.py", out / "addons" / "travelers_addon.py")
    (out / "meta.ini").write_text(
        f"[General]\ngameName=Morrowind\nmodid=0\nversion={PATCH_VERSION}\ncategory=\n"
        f"notes=\"Travelers of Morrowind patch for {lm.name}. Overrides five Living Morrowind scripts; "
        "must win over Living Morrowind. Built by tools\\\\lmpatch\\\\build_lm_patch.py.\"\n", encoding="utf-8")

    if args.install_addon:
        dest = lm / "addons" / "travelers_addon.py"
        shutil.copy2(SRC / "addons" / "travelers_addon.py", dest)
        print(f"installed daemon addon: {dest}")
    print(f"patch written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
