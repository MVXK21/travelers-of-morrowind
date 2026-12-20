# Travelers of Morrowind

An OpenMW Lua mod. Generated travelers walk Morrowind's roads: Legion patrols, House guards, Ordinators, pilgrims, traders, guild members and Ashlanders, according to the region.

OpenMW 0.51 or newer · Lua only · works with vanilla and Tamriel Rebuilt

The wilderness roads of Morrowind are empty: you can walk from Balmora to Caldera and meet nobody but cliff racers. Travelers of Morrowind puts people on them. They aren't unique characters with destinations; they set out somewhere on the roads around you, pass you, go through towns or stop at one, and disappear once you've moved on.

## Download

- [GitHub releases](https://github.com/MVXK21/travelers-of-morrowind/releases)
- [Nexus Mods](https://www.nexusmods.com/morrowind/mods/61298) (same files)

## What it does

**Who travels.** Thirteen kinds of travelers, weighted by region: Imperial Legion soldiers everywhere; Hlaalu guards around the Ascadian Isles, Bitter Coast and the Hlaalu mainland; Redoran guards in the West Gash and the Ashlands; Telvanni guards on Azura's Coast and the Telvanni lands; Ordinators and Buoyant Armigers, more often near Temple ground; pilgrims; ordinary travelers and traders; Mages Guild, Fighters Guild and Imperial Cult members; and Ashlanders in the Ashlands, Grazelands and Molag Amur. They walk alone or in groups of two or three.

**Each one looks different.** Travelers are made from existing NPCs of their kind (equipment, faction and dialogue come along) with their own race, sex, face and hair, picked from the playable heads and hair in your game.

**On the roads.** The mod ships a map of every road in Morrowind and Tamriel Rebuilt, traced from the game's own road textures. Travelers walk it from junction to junction, keep roughly straight on, turn back at dead ends, and cross bridges and river fords.

**Around you, not in front of you.** Every 20 seconds outdoors there is a chance (45% by default) that a group sets out on a road 3500 to 6500 units away, at a spot you can't see. About three in four groups head your way along the roads, so you actually cross paths; the rest go their own way. Fewer set out at night. Once you're far enough away, they're removed.

**Towns.** Travelers never appear in towns, but they walk through them: they plan a way across the town's streets and leave by another road, so they don't circle the streets. About 40% of groups are bound for the first town they reach; they go indoors there once you can't see them.

**They're ordinary NPCs.** You can talk to them, trade with traders, and they fight off cliff racers and bandits. Their Fight setting is capped at that of ordinary townsfolk, so none of them attack you or your companions unprovoked.

## Installation

- **Mod Organizer 2:** install the release zip as a mod and enable `TravelersOfMorrowind.omwscripts` in the plugin list (shown as `TravelersOfMorrowind.omwscripts.esp` with the OpenMW Player plugin).
- **Manual:** extract the zip to a folder, add it as a data directory in the OpenMW launcher, and enable `TravelersOfMorrowind.omwscripts` under Content Files.

Load order doesn't matter. Safe to add to an existing game.

Requirements: OpenMW 0.51 or newer and navigation meshes (built by default; running the navmesh tool from the launcher helps travelers start walking sooner in new areas). Tamriel Rebuilt is optional: with it, travelers also walk the mainland roads, and Tamriel Data's heads and names are added to the mix.

## Settings

In a loaded game: **Options > Scripts > Travelers of Morrowind**.

| Setting | Default | |
|---|---|---|
| Travelers on the roads | on | turn off to stop new groups setting out |
| Spawn chance | 45% | per 20 seconds outdoors |
| Most groups at once | 4 | |
| Most travelers at once | 7 | |
| Night traffic | 25% | spawn chance multiplier from 21:00 to 6:00 |
| Groups heading your way | 75% | |
| Groups ending their trip in town | 40% | |
| Debug logging | off | detailed `[Travelers]` lines in openmw.log; also enables Ctrl+Shift+T to send out a group at once |

Finer tuning (distances, hours, walking behaviour) is in `scripts/travelers/config.lua`.

## Compatibility

- **(OpenMW) Night Patrol:** its curfew script is taken off travelers, so traveling guards don't escort you at night.
- **Npcs in Motion:** travelers are excluded from it.
- **(OpenMW) Lua NPC Schedule:** leaves the wilderness alone; no conflict.
- **Living Morrowind:** works as is (you can talk to travelers, recruit them and arrange meetings). The optional **Living Morrowind patch** gives every traveler their own identity in it: a personal name, their own memory, and knowledge that they're on the road. See [lm-patch/README.md](lm-patch/README.md).
- Any mod that adds NPCs, creatures or encounters along roads works alongside it.

Travelers taken over by another mod (Living Morrowind's followers and meetings) are left alone while that mod controls them, and return to the roads afterwards.

## Good to know

- Travelers are made from a pool of up to eight generated NPC records per kind per save (about a hundred in all), which are reused; spawned travelers themselves are removed again. Your save doesn't grow with play time.
- Roads made of meshes rather than road textures (bridges, Vivec's walkways) aren't on the map; short gaps are bridged. A few towns whose streets are plain dirt textures (Seyda Neen) have no road into them, so travelers pass them by. Solstheim has very few road textures, so travelers are rare there.
- Skyrim: Home of the Nords isn't populated yet. For Project Cyrodiil there is a separate mod, **Travelers of Cyrodiil**: see [cyrodiil/README.md](cyrodiil/README.md).
- **Uninstalling:** turn off *Travelers on the roads*, walk somewhere else until nobody's around, save, then remove the mod. Travelers still in the world when the mod is removed stay where they are.

## For modders

- Global interface `I.Travelers`: `isTraveler(actor)`, `info(actor)` (identity: `key`, `name`, `title`, `archetype`, `region`, `companions`), `isHeld(actor)`, `count()`.
- Global storage section `TravelersIdentity`: object id → identity, readable from any script, in any load order position.
- To take a traveler over, attach a controller script; Travelers lets go of actors carrying one of `CONTROLLER_SCRIPTS` (in `global.lua`), and picks them up again when it's removed.

## Your own load order: regenerating the data

The shipped road map and traveler roster are built from Morrowind, Tribunal, Bloodmoon, Tamriel Data and Tamriel Rebuilt. To build them from your whole load order instead (land mods, NPC mods, head and hair replacers), use the generators in `tools/`. They need Python 3 with numpy and Pillow, and the generator of [NGLA Map and Tracking Overhaul](https://github.com/MVXK21/NGLA-Map-and-Tracking-Overhaul) (`tools/generator`), whose road detection they share:

```
python tools/roadgen/export_roads.py --cfg path/to/openmw.cfg --ngla path/to/NGLA/tools/generator --out "Travelers Custom Data"
python tools/rostergen/build_roster.py --cfg path/to/openmw.cfg --ngla path/to/NGLA/tools/generator --out "Travelers Custom Data"
```

Add the output folder as a data directory after the mod. `--content release` rebuilds the shipped data.

## Repository layout

- `mod/`: the mod (`scripts/travelers/`, `l10n/`, `TravelersOfMorrowind.omwscripts`).
- `mod/scripts/travelers/generated/`: the road graph and roster data.
- `lm-patch/`: the Living Morrowind patch: sources, and its build script in `tools/lmpatch/`.
- `cyrodiil/`: Travelers of Cyrodiil, built from these scripts by `tools/build_cyrodiil.py` (`src/` holds its generated data and settings text).
- `tools/roadgen/`, `tools/rostergen/`: the data generators. `tools/package.py`: builds the release zips.
- `docs/nexus-description.txt`, `docs/nexus-description-cyrodiil.txt`: the Nexus pages.

## Bug reports

Turn on *Debug logging*, reproduce the issue, and open an issue with the lines starting with `[Travelers]` from `openmw.log`.

## Credits and license

MIT, see [LICENSE](LICENSE). Credits for the data and code this builds on: [CREDITS.md](CREDITS.md).
