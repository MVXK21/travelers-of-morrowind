-- Travelers of Morrowind: tuning. Distances in game units (one cell = 8192).
-- Values marked [setting] are defaults for the in-game settings page
-- (Options > Scripts > Travelers of Morrowind), which overrides them.
return {
    -- spawning
    rollInterval = 20,            -- seconds of play between spawn rolls
    spawnChance = 0.45,           -- [setting] chance per roll, if under the cap
    maxGroups = 4,                -- [setting] traveler groups alive at once
    maxTravelers = 7,             -- [setting] people alive at once
    spawnMin = 3500,              -- spawn this far from the player...
    spawnMax = 6500,              -- ...up to this far
    visibleOkDist = 5500,         -- in plain view, only spawn at least this far away
    candidates = 16,              -- road points offered to the player script per roll
    maxTownShare = 0.5,           -- road edges with more of their length in named (town) cells
                                  -- count as town roads: never spawned on
    hourStart = 6, hourEnd = 21,  -- travelers spawn only between these game hours
    nightFactor = 0.25,           -- [setting] spawn chance multiplier outside those hours (0 = never)

    -- despawning
    despawnDist = 9000,           -- remove travelers further than this from the player
    corpseDist = 7000,            -- dead travelers are removed beyond this distance

    -- meeting the player
    approachChance = 0.75,        -- [setting] share of groups that walk toward the player along the roads
    approachRange = 20000,        -- how far along the roads (game units) they look for the player
    meetDist = 1500,              -- once this close (or walked past), they travel on as usual

    -- towns
    townPassWeight = 0.6,         -- at a junction, a town road is this likely vs an open road (1)
    arriveChance = 0.4,           -- [setting] share of groups bound for the first town they walk into
    arriveAfter = 15,             -- seconds inside a town before an arriving group goes indoors
                                  -- (removed once the player can't see them)
    vanishMinDist = 1500,         -- never removed out of sight closer than this to the player...
    vanishBehindDist = 3000,      -- ...or than this when only "behind the camera" hides them

    -- walking
    momentum = 2,                 -- how strongly travelers keep their heading at junctions
                                  -- (0 = random turns; higher = straighter through towns)
    routeAhead = 12,              -- waypoints handed to a traveler at a time
    routeAheadApproach = 4,       -- ...while heading for the player (route follows the player)
    arriveDist = 160,             -- waypoint counts as reached within this distance
    stuckTime = 6,                -- seconds without progress before skipping a waypoint
    stuckDist = 40,
    maxStuck = 4,                 -- skips in a row before the traveler gives up and despawns
    followGap = 140,              -- group members start this far apart
    maxFight = 30,                -- travelers' Fight AI is capped here (ordinary townsfolk: 30), so a
                                  -- template with a hostile Fight value can't make them attack people

    -- record pool: each archetype gets up to this many generated NPC records per save,
    -- each with its own face; spawns reuse them
    poolSize = 8,
}
