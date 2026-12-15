"""Travelers of Morrowind addon for the Living Morrowind daemon.

Travelers are generated NPCs walking the roads. Their npc_id is a Travelers key
("trav_..."), their name a personal name the game itself doesn't show (the game shows
their role, e.g. "Pilgrim"). This addon tells the model who they are.

Install: copy into Living Morrowind's addons folder (the daemon loads every addons/*.py).
"""
import json
import os

import addon_manager
import paths


def _target(world_id, npc_id):
    path = os.path.join(paths.WORLDS_DIR, world_id, "environment.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            target = json.load(f).get("target")
    except Exception:
        return None
    if isinstance(target, dict) and str(target.get("id", "")).lower() == npc_id.lower():
        return target
    return None


@addon_manager.register_prompt_modifier
def travelers_identity(world_id, npc_id, npc_name, prompt, sys_prompt_lines):
    if not npc_id or not npc_id.startswith("trav_"):
        return
    target = _target(world_id, npc_id) or {}
    info = target.get("traveler") or {}
    role = info.get("role") or "traveler"
    region = info.get("region")
    companions = int(info.get("companions") or 0)

    lines = ["### Traveler",
             f"- Your name is {npc_name}. Others see only your role, '{role}', until you introduce yourself; "
             "give your name when it is natural to.",
             "- You are on the road between settlements, travelling on your own business, not a resident "
             "of any town nearby. Invent a plausible reason for your journey that fits your role, and keep "
             "to it once said."]
    if region:
        lines.append(f"- You are walking through the {region}.")
    if companions > 0:
        lines.append(f"- You set out with {companions} companion{'s' if companions > 1 else ''} of the same calling.")
    sys_prompt_lines.extend(lines)
