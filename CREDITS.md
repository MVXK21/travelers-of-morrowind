# Credits

## NGLA Map and Tracking Overhaul (MVXK21)
https://www.nexusmods.com/morrowind/mods/60973. Same author as this mod.
The road network is found with NGLA's map generator: its texture-name road test, ESM reader, load-order merging and road tracing. `tools/roadgen/` imports NGLA's generator (`tools/generator` in its repository) and turns its road paths into the graph the mod walks.

## Living Morrowind (MVXK21)
https://www.nexusmods.com/morrowind/mods/61045. Same author as this mod.
The Living Morrowind patch contains five of Living Morrowind's scripts with small edits (marked in each file's header), built from Living Morrowind 1.3.0 by `tools/lmpatch/build_lm_patch.py`.

## Tamriel Rebuilt and Tamriel Data (Tamriel Rebuilt team)
https://www.tamriel-rebuilt.org/
The shipped data is generated from `Tamriel_Data.esm` and `TR_Mainland.esm` along with the base game: the road map of the mainland is traced from TR's landscape, and the roster lists the record ids of Tamriel Data's playable heads and hair and of TR NPCs used as templates, and first names and surnames of TR's NPCs. No meshes, textures or records from their files are included; the data only refers to them, and is used only when they're in your load order.

## The Elder Scrolls III: Morrowind (Bethesda Softworks)
The same kind of data (roads, template and body part ids, names) is generated from Morrowind.esm, Tribunal.esm and Bloodmoon.esm.

## Compatibility
Travelers of Morrowind removes (OpenMW) Night Patrol's curfew script from travelers (https://www.nexusmods.com/morrowind/mods/58553) and excludes them from Npcs in Motion (https://www.nexusmods.com/morrowind/mods/61259, same author) through its interface. No code from either is included.
