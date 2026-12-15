# Road exporter

Builds `mod/scripts/travelers/generated/roads.lua`: the road network of a load order as a graph,
read in game by `mod/scripts/travelers/roads.lua`.

Road detection is NGLA Map and Tracking Overhaul's (`tools/generator` in https://github.com/MVXK21/NGLA-Map-and-Tracking-Overhaul):
a ground texture is a road if its file name matches `road|beatenpath|cobble`; road squares are
thinned to centre lines and traced into paths between junctions and ends. This tool imports those
modules and adds:

- conversion to world units (512 units per texture square) and ground heights from LAND;
- simplification (Douglas-Peucker, 96 units) with no step longer than 2048 units;
- cleanup: short stubs off junctions pruned, dead ends linked to a road within 4096 units
  (splitting that road if the nearest spot is mid-edge; links over water only up to 2500 units),
  pieces with under 6000 units of road dropped;
- per node: region and whether it is in a named (town) cell; per edge: length, link flag,
  share of points in named cells.

## Run

```
python tools/roadgen/export_roads.py --cfg path/to/openmw.cfg --ngla path/to/NGLA/tools/generator --out "Travelers Custom Data"
```

Needs Python 3 with numpy and Pillow. Paths can also come from `paths.local.json` next to the
script (`openmw_cfg`, `ngla_generator`, `out`). `--content release` builds the data shipped with
the mod (Morrowind, Tribunal, Bloodmoon, Tamriel Data, Tamriel Rebuilt); without it, the whole
load order is used. About 35 s for a 1,400-plugin load order. Rerun when land mods change.

Outputs besides the Lua data: `output/roads_debug.png` (roads white, gap links red, dead ends
orange) and `output/road_textures.txt` (every texture counted as road).

## Known limits

- Roads made of meshes (bridges, Vivec walkways) or plain dirt textures aren't seen. Seyda Neen's
  streets are `Tx_BC_mud` / `Tx_BC_dirt`, so its road starts about a cell east of town.
- Dead ends are mostly real side paths (to dungeons, farms); the runtime should turn travelers
  around there.
- Positions are texture-square centres (512 units): good for waypoints, the navmesh does the rest.
  Alignment with the in-game road still has to be checked in game.
