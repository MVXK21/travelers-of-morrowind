# Travelers of Cyrodiil

An OpenMW Lua mod for [Project Cyrodiil](https://www.project-tamriel.com/) (Abecean Shores). Generated travelers walk the roads of the Gold Coast, the Gilded Hills, Dasek Marsh and Stirk: Anvil and Sutch guards, Legion soldiers, Imperial Navy marines, sailors, farmers, traders, pilgrims, priests and guild members, according to the region.

OpenMW 0.51 or newer · Lua only · needs Project Cyrodiil

The companion of [Travelers of Morrowind](../README.md), with the same rules. The difference is the people: every traveler is made from Project Cyrodiil's own NPCs, faces and names.

## Download

- [GitHub releases](https://github.com/MVXK21/travelers-of-morrowind/releases)

## What it does

**Who travels.** Thirteen kinds of travelers, weighted by region:
- Anvil guards (Gold Coast, also Stirk and Dasek Marsh) and Sutch guards (Gilded Hills).
- Imperial Legion soldiers and archers, everywhere.
- Imperial Navy marines and sailors, mostly around Stirk and the coast.
- Ordinary travelers, traders and pilgrims, everywhere.
- Farmers in the Gold Coast and Gilded Hills.
- Abecean Trading Company agents on the coast.
- Imperial Cult priests, Mages Guild and Fighters Guild members.

They walk alone or in groups of two or three.

**Only Project Cyrodiil's people.** Travelers are copied from NPCs placed by `Cyr_Main.ESM`: their outfits, faction and dialogue come along. Each gets a race, sex, face and hair of their own, drawn only from the heads and hair Project Cyrodiil's NPCs wear, so races turn up about as often as they do in PC: mostly Imperials, then Redguards, Bosmer, Bretons and the rest, including the odd Khajiit and Imga. Names come from PC's NPCs too. NPCs that carry keys, notes or scripted quest items are never used, nor Anvil guards whose script turns them hostile in a quest.

**On the roads.** The mod ships a map of Project Cyrodiil's roads, traced from its road and highway textures. Travelers walk it from junction to junction, keep roughly straight on and turn back at dead ends.

**Around you, not in front of you.** Every 20 seconds outdoors there is a chance (45% by default) that a group sets out on a road 3500 to 6500 units away, at a spot you can't see. About three in four groups head your way along the roads, so you actually cross paths; the rest go their own way. Fewer set out at night. Once you're far enough away, they're removed.

**Towns.** Travelers never appear in towns, but they walk through them. About 40% of groups are bound for the first town they reach, and go indoors there once you can't see them.

**They're ordinary NPCs.** You can talk to them and trade with traders. Their Fight setting is capped at that of ordinary townsfolk, so none of them attack you or your companions unprovoked.

## Installation

- **Mod Organizer 2:** install the release zip as a mod and enable `TravelersOfCyrodiil.omwscripts` in the plugin list (shown as `TravelersOfCyrodiil.omwscripts.esp` with the OpenMW Player plugin).
- **Manual:** extract the zip to a folder, add it as a data directory in the OpenMW launcher, and enable `TravelersOfCyrodiil.omwscripts` under Content Files.

Load order doesn't matter. Safe to add to an existing game.

Requirements: OpenMW 0.51 or newer, Project Cyrodiil (`Cyr_Main.ESM`) with Tamriel Data, and navigation meshes (built by default).

**With Travelers of Morrowind.** The two mods are independent: install either or both. Each keeps to its own land, with its own settings page, log lines and debug hotkey.

## Settings

In a loaded game: **Options > Scripts > Travelers of Cyrodiil**.

| Setting | Default | |
|---|---|---|
| Travelers on the roads | on | turn off to stop new groups setting out |
| Spawn chance | 45% | per 20 seconds outdoors |
| Most groups at once | 4 | |
| Most travelers at once | 7 | |
| Night traffic | 25% | spawn chance multiplier from 21:00 to 6:00 |
| Groups heading your way | 75% | |
| Groups ending their trip in town | 40% | |
| Debug logging | off | detailed `[Travelers Cyrodiil]` lines in openmw.log; also enables Ctrl+Shift+T to send out a group at once |

Finer tuning is in `scripts/travelers_cyrodiil/config.lua`.

## Compatibility

- **Living Morrowind:** works as is. The **Living Morrowind patch** for Travelers of Morrowind covers these travelers too (personal names, their own memory); install it as described in its README.
- **Npcs in Motion:** travelers are excluded from it. **(OpenMW) Night Patrol:** its curfew script is taken off travelers.
- Travelers taken over by another mod (Living Morrowind's followers and meetings) are left alone while that mod controls them, and return to the roads afterwards.

## Good to know

- Project Cyrodiil's roads come in several pieces that don't all join up, and some stretches are short, so travelers turn back at dead ends more often than in Morrowind. They're most common on the Gold Coast roads around Anvil and Brina Cross.
- If you run past travelers coming up behind you, they may never catch up before they're removed. Stand at a junction or walk for a while to see more of them.
- Your save doesn't grow with play time: travelers are made from a small pool of generated NPC records per save, and spawned travelers are removed again.
- **Uninstalling:** turn off *Travelers on the roads*, walk somewhere else until nobody's around, save, then remove the mod.

## For modders

- Global interface `I.TravelersCyrodiil`: `isTraveler(actor)`, `info(actor)`, `isHeld(actor)`, `count()`, as in Travelers of Morrowind.
- Identities go into the same global storage section, `TravelersIdentity`, as Travelers of Morrowind's.

## Building

The scripts are Travelers of Morrowind's, renamed by `tools/build_cyrodiil.py` (script paths, events, settings and log prefix). The road map and roster are generated:

```
python tools/roadgen/export_roads.py --edition cyrodiil --content release --out cyrodiil/src
python tools/rostergen/cyrodiil.py --content release
python tools/build_cyrodiil.py
python tools/package.py cyrodiil
```

`cyrodiil/src/` holds the generated data and the settings text; `cyrodiil/mod/` is the built mod.

## Bug reports

Turn on *Debug logging*, reproduce the issue, and open an issue with the lines starting with `[Travelers Cyrodiil]` from `openmw.log`.

## Credits and license

MIT, see [LICENSE](../LICENSE). Credits: [CREDITS.md](CREDITS.md).
