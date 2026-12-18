# Travelers of Morrowind - Living Morrowind Patch

Optional patch for [Living Morrowind](https://www.nexusmods.com/morrowind/mods/61045) 1.3.1. Requires Travelers of Morrowind.

Without the patch, Living Morrowind already works with travelers: you can talk to them, recruit them and arrange meetings. But travelers of one kind share their game records, so Living Morrowind sees every pilgrim as the same "Pilgrim", with one shared memory.

With the patch:

- **Every traveler is their own person** to Living Morrowind: a personal name from the setting's own names for their race and sex, and their own memory and personality, kept for as long as you know them.
- **They know who they are.** They introduce themselves by name when it fits (others only see their role, "Pilgrim" or "Traveler", until then), say they're on the road between settlements with a reason that fits their role, and know which region they're walking through and whether they set out with companions.
- Follower and meeting messages use their name.

Travelers you recruit or arrange to meet are left alone by Travelers of Morrowind for as long as Living Morrowind has them, and walk back onto the roads when you let them go.

## Installation

1. **Install the patch** as a mod (Mod Organizer 2) or data directory (OpenMW launcher), **after Living Morrowind** so its scripts win: in MO2, above Living Morrowind in the left pane; in the launcher, below it in Data Directories. It has no plugin to enable.
2. **Copy `addons/travelers_addon.py`** into Living Morrowind's own `addons` folder (next to `morrowind_immersion_addon.py`). Living Morrowind's companion program runs from its own folder, not through your mod manager, so it only finds addons there. Restart the companion program after copying.

## What it changes

Five of Living Morrowind's scripts (`openmw_main.lua`, `sent_serialize.lua`, `sent_dialogue_chat.lua`, `sent_followers.lua`, `sent_meetups.lua`), each with a few small edits that ask `travelers_bridge.lua` for a traveler's key and name, and fall back to Living Morrowind's own behaviour for everyone else. The patch is built for **Living Morrowind 1.3.1**; with another version, use the patch made for it.

With Living Morrowind 1.3.1, use patch 0.1.3 or newer: older patches replace `sent_serialize.lua` with the 1.3.0 version and bring back the bug that made Living Morrowind treat every NPC, and the player, as male.

To uninstall, remove the patch and delete `travelers_addon.py` from Living Morrowind's `addons` folder.
