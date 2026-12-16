-- Travelers of Morrowind: global script.
--
-- Spawning: every rollInterval seconds, with spawnChance, while the player is outdoors in
-- Morrowind, the global script picks road points spawnMin..spawnMax from the player and
-- asks the player script which one is out of sight and on the navmesh. A group of one
-- archetype spawns there; the leader walks the road graph, the others follow it.
--
-- Routing: the global script owns each leader's position on the road graph (`nav`) and
-- hands out waypoints a few at a time (Travelers_NeedRoute -> Travelers_Route).
--
-- Despawning: travelers further than despawnDist from the player (or dead and further than
-- corpseDist) are removed, as is everyone in a group whose leader gave up.
--
-- Meeting: most groups (approachChance) walk toward the player: road distances from the
-- player are computed over the graph (approachRange), and at each junction an approaching
-- leader takes the road that brings it closer. Within meetDist, or once every way on leads
-- away (it walked past), it travels on as usual.
--
-- Towns: travelers never spawn on town roads, but walk them: at junctions a town road is
-- picked with townPassWeight against 1 for open road. Some groups (arriveChance) are bound
-- for the first town they reach: after arriveAfter seconds there they "go indoors", i.e. are
-- removed as soon as the player script reports them out of sight. The rest pass through.
--
-- Identity: each traveler object gets a stable key ("trav_...") and a personal name made
-- from the load order's own names for its race and sex. Published in the global storage
-- section 'TravelersIdentity' (object id -> info), readable by any script of any mod in
-- any load order position: Living Morrowind's patch uses it to tell travelers apart.
--
-- Hand-off: while another mod's controller script is attached (Living Morrowind's
-- lm_follower.lua: following, waiting, a meeting), the traveler is "held": it leaves its
-- group, stops walking the roads and is never despawned. When the script is removed, the
-- traveler walks on from the nearest road and is ambient again.

local world = require('openmw.world')
local core = require('openmw.core')
local types = require('openmw.types')
local util = require('openmw.util')
local I = require('openmw.interfaces')
local storage = require('openmw.storage')

local roads = require('scripts.travelers.roads')
local roster = require('scripts.travelers.generated.roster')
local cfg = require('scripts.travelers.config')
local log = require('scripts.travelers.log')

local VERSION = '0.1.2'
local TRAVELER_SCRIPT = 'scripts/travelers/traveler.lua'
local NIGHT_PATROL_SCRIPT = 'scripts/nightpatrol_guard.lua'
-- scripts of other mods that take an NPC over; while one is attached, Travelers lets go
local CONTROLLER_SCRIPTS = { 'scripts/living_morrowind/lm_follower.lua' }
local IDENTITY = storage.globalSection('TravelersIdentity')
-- Rebuilt from our own saved state on every load; never kept on disk between sessions,
-- so a new game can't see the last one's travelers.
pcall(function() IDENTITY:setLifeTime(storage.LIFE_TIME.Temporary) end)
local async = require('openmw.async')

-- ------------------------------------------------------------------ settings page
-- Options > Scripts > Travelers of Morrowind: the group lives in global storage (so every
-- script can read it); player.lua registers the page that shows it.

local function num(key, default, min, max)
    return { key = key, renderer = 'number', name = key .. '_name', description = key .. '_desc',
             default = default, argument = { min = min, max = max, integer = true } }
end
local function check(key, default)
    return { key = key, renderer = 'checkbox', name = key .. '_name', description = key .. '_desc',
             default = default }
end

I.Settings.registerGroup {
    key = log.GROUP,
    page = 'TravelersOfMorrowind',
    l10n = 'TravelersOfMorrowind',
    name = 'group_name',
    description = 'group_desc',
    permanentStorage = true,
    settings = {
        check('enabled', true),
        num('spawnChance', math.floor(cfg.spawnChance * 100 + 0.5), 0, 100),
        num('maxGroups', cfg.maxGroups, 1, 10),
        num('maxTravelers', cfg.maxTravelers, 1, 20),
        num('nightSpawns', math.floor(cfg.nightFactor * 100 + 0.5), 0, 100),
        num('approachChance', math.floor(cfg.approachChance * 100 + 0.5), 0, 100),
        num('arriveChance', math.floor(cfg.arriveChance * 100 + 0.5), 0, 100),
        check('debugLog', false),
    },
}

local settings = storage.globalSection(log.GROUP)
local enabled = true
local function applySettings()
    local function get(key, default)
        local v = settings:get(key)
        if v == nil then return default end
        return v
    end
    enabled = get('enabled', true)
    cfg.spawnChance = get('spawnChance', 45) / 100
    cfg.maxGroups = get('maxGroups', 4)
    cfg.maxTravelers = get('maxTravelers', 7)
    cfg.nightFactor = get('nightSpawns', 25) / 100
    cfg.approachChance = get('approachChance', 75) / 100
    cfg.arriveChance = get('arriveChance', 40) / 100
end
applySettings()
settings:subscribe(async:callback(function() applySettings() end))

local S = {
    pool = {},        -- archetype id -> { record ids }
    travelers = {},   -- object id -> { obj, arch, group, leader (bool), nav, held, who }
    nextGroup = 1,
    token = 0,
}
local rollTimer, maintTimer = cfg.rollInterval * 0.5, 0
local pending = nil   -- { token, cands, time }

-- The roster data tags every template, face, hair and name with the content file it
-- comes from. Keep what this load order has (built once, on first use).
local TWO_PART_MIN = 60     -- fewer distinct first names than this: use single names mostly
local active = nil
local function rosterData()
    if active then return active end
    local function has(file)
        local ok, v = pcall(function() return core.contentFiles.has(file) end)
        return ok and v
    end
    local function append(dst, src)
        for _, v in ipairs(src or {}) do dst[#dst + 1] = v end
    end
    active = { archetypes = {}, byId = {}, faces = {}, names = {} }
    for _, a in ipairs(roster.archetypes) do
        local ids = {}
        for _, t in ipairs(a.templates) do
            local id, file = t, nil
            if type(t) == 'table' then id, file = t.id, t.file end
            if (not file or has(file)) and types.NPC.records[id] then ids[#ids + 1] = id end
        end
        if #ids > 0 then
            local copy = {}
            for k, v in pairs(a) do copy[k] = v end
            copy.templates = ids
            active.archetypes[#active.archetypes + 1] = copy
            active.byId[copy.id] = copy
        else
            log.debug('archetype', a.id, 'has no templates in this load order')
        end
    end
    for file, races in pairs(roster.faces) do
        if has(file) then
            for race, sexes in pairs(races) do
                for sex, parts in pairs(sexes) do
                    active.faces[race] = active.faces[race] or {}
                    local dst = active.faces[race][sex] or { heads = {}, hairs = {} }
                    active.faces[race][sex] = dst
                    append(dst.heads, parts.heads)
                    append(dst.hairs, parts.hairs)
                end
            end
        end
    end
    for file, races in pairs(roster.names) do
        if has(file) then
            for race, sexes in pairs(races) do
                for sex, pool in pairs(sexes) do
                    active.names[race] = active.names[race] or {}
                    local dst = active.names[race][sex] or { first = {}, last = {}, single = {} }
                    active.names[race][sex] = dst
                    append(dst.first, pool.first)
                    append(dst.last, pool.last)
                    append(dst.single, pool.single)
                end
            end
        end
    end
    log.always(('%s %s: %d traveler kinds available'):format('Travelers of Morrowind', VERSION, #active.archetypes))
    return active
end

-- ------------------------------------------------------------------ helpers

local function player() return world.players[1] end

-- Group numbers: one counter for spawns, releases and adoptions, so they never collide.
local function newGroupId()
    local g = S.nextGroup
    S.nextGroup = g + 1
    return g
end

local function weightedKey(map)
    local total = 0
    for _, w in pairs(map) do total = total + w end
    if total <= 0 then return nil end
    local r = math.random() * total
    for k, w in pairs(map) do
        r = r - w
        if r <= 0 then return k end
    end
    return next(map)
end

local function regionWeight(arch, region)
    local best = 0
    for key, w in pairs(arch.weights) do
        if (key == '*' or region:find(key, 1, true)) and w > best then best = w end
    end
    return best
end

local function pickArchetype(region)
    local weights = {}
    local R = rosterData()
    for _, a in ipairs(R.archetypes) do
        local w = regionWeight(a, region)
        if w > 0 then weights[a.id] = w end
    end
    local id = weightedKey(weights)
    return id and R.byId[id]
end

local keySalt = 0
local function newKey()
    keySalt = keySalt + 1
    local t = math.floor(core.getRealTime() * 1000) % 0x1000000
    return ('trav_%06x%06x%02x'):format(t, math.random(0, 0xffffff), keySalt % 256)
end

local function pickFrom(list) return list[math.random(#list)] end

-- A personal name for a race and sex, from the load order's own names.
local function personalName(race, isMale)
    local names = rosterData().names
    local pool = names[race] and names[race][isMale and 'm' or 'f']
    if not pool then return nil end
    local twoPart = #pool.first >= TWO_PART_MIN and #pool.last > 0
    if not twoPart and #pool.single == 0 then twoPart = #pool.first > 0 and #pool.last > 0 end
    if twoPart and (#pool.single == 0 or math.random() < 0.85) then
        return pickFrom(pool.first) .. ' ' .. pickFrom(pool.last)
    end
    if #pool.single > 0 then return pickFrom(pool.single) end
    return nil
end

local function regionName(id)
    local name = id
    pcall(function()
        local r = core.regions.records[id]
        if r and r.name and r.name ~= '' then name = r.name end
    end)
    return name
end

local function publish(t)
    if t.who and t.obj:isValid() then
        IDENTITY:set(t.obj.id, t.who)
        local back = IDENTITY:getCopy(t.obj.id)
        log.debug('identity', t.obj.recordId, 'id', t.obj.id, '->', t.who.key, t.who.name,
            back and back.key == t.who.key and '(stored)' or '(NOT STORED)')
    end
end

local function unpublish(objId)
    IDENTITY:set(objId, nil)
end

local function gameHour()
    return (world.getGameTime() / 3600) % 24
end

local function count()
    local people, groups = 0, {}
    for _, t in pairs(S.travelers) do
        if not t.held then
            people = people + 1
            groups[t.group] = true
        end
    end
    local g = 0
    for _ in pairs(groups) do g = g + 1 end
    return people, g
end

local function dist2d(a, b)
    local dx, dy = a.x - b.x, a.y - b.y
    return math.sqrt(dx * dx + dy * dy)
end

-- ------------------------------------------------------------------ records

-- Build one NPC record for an archetype: the template's equipment, faction and stats,
-- with a new name and a random face. Falls back to fewer changes if the engine refuses
-- a field.
local function newRecord(arch)
    local tid = arch.templates[math.random(#arch.templates)]
    local tpl = types.NPC.records[tid]
    if not tpl then
        log.warn('template missing:', tid)
        return nil
    end
    local race = weightedKey(arch.races)
    local isMale = math.random() < 0.55
    local allFaces = rosterData().faces
    local faces = allFaces[race] and allFaces[race][isMale and 'm' or 'f']

    local attempts = {}
    local full = { template = tpl }
    if arch.name then full.name = arch.name end
    if faces and #faces.heads > 0 and #faces.hairs > 0 then
        full.race = race
        full.isMale = isMale
        full.head = faces.heads[math.random(#faces.heads)]
        full.hair = faces.hairs[math.random(#faces.hairs)]
    end
    if arch.id ~= 'trader' then
        local noServices = {}
        for k in pairs(tpl.servicesOffered or {}) do noServices[k] = false end
        local withServices = {}
        for k, v in pairs(full) do withServices[k] = v end
        withServices.servicesOffered = noServices
        attempts[#attempts + 1] = withServices
    end
    attempts[#attempts + 1] = full
    attempts[#attempts + 1] = { template = tpl, name = arch.name }
    attempts[#attempts + 1] = { template = tpl }

    for i, fields in ipairs(attempts) do
        local ok, rec = pcall(function()
            return world.createRecord(types.NPC.createRecordDraft(fields))
        end)
        if ok and rec then
            log.debug('new record', rec.id, 'for', arch.id, 'from', tid, fields.race or tpl.race,
                fields.isMale == false and 'female' or 'male', 'attempt', i)
            return rec.id
        end
        log.debug('record attempt', i, 'for', arch.id, 'failed:', rec)
    end
    return nil
end

-- A record for one member of a group; `used` holds the group's records so far, so a
-- group never has two identical people (a new record is made while the pool has room).
local function recordFor(arch, used)
    local pool = S.pool[arch.id]
    if not pool then
        pool = {}
        S.pool[arch.id] = pool
    end
    local free = {}
    for _, id in ipairs(pool) do
        if not used[id] then free[#free + 1] = id end
    end
    if #pool < cfg.poolSize and (#free == 0 or math.random() < 0.5) then
        local id = newRecord(arch)
        if id then
            pool[#pool + 1] = id
            used[id] = true
            return id
        end
    end
    if #free > 0 then
        local id = free[math.random(#free)]
        used[id] = true
        return id
    end
    return nil                                        -- pool exhausted for this group: smaller group
end

-- ------------------------------------------------------------------ routing

local function isTownEdge(id)
    return roads.edge(id).town > cfg.maxTownShare
end

local function unit2(dx, dy)
    local l = math.sqrt(dx * dx + dy * dy)
    if l < 1e-6 then return 0, 0 end
    return dx / l, dy / l
end

-- Heading out of an edge's first stretch from nodeId (a point ~500+ units along, so a
-- short kink at the junction doesn't count).
local function headingFrom(edgeId, nodeId)
    local pts = roads.ptsFrom(edgeId, nodeId)
    local a = pts[1]
    for i = 2, #pts do
        local b = pts[i]
        if (b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2 > 250000 or i == #pts then
            return unit2(b[1] - a[1], b[2] - a[2])
        end
    end
    return 0, 0
end

-- At a junction: weight each way on by road type (town roads less likely) and by how
-- straight on it goes (momentum), so travelers cross towns instead of circling in them.
local function chooseNext(nodeId, cameFrom)
    local inX, inY = 0, 0
    if cameFrom then
        local bx, by = headingFrom(cameFrom, nodeId)   -- pointing back the way we came
        inX, inY = -bx, -by
    end
    local opts = {}
    for _, id in ipairs(roads.node(nodeId).edges) do
        if id ~= cameFrom then
            local w = isTownEdge(id) and cfg.townPassWeight or 1
            if cfg.momentum > 0 and (inX ~= 0 or inY ~= 0) then
                local ox, oy = headingFrom(id, nodeId)
                local straight = (1 + inX * ox + inY * oy) / 2   -- 1 straight on, 0 straight back
                w = w * (0.05 + straight ^ (cfg.momentum * 2))
            end
            opts[id] = w
        end
    end
    return weightedKey(opts) or cameFrom             -- dead end: turn around
end

-- Crossing a town: from the junction where a traveler turns onto a town road, find the
-- town's exits (junctions with an open road out, other than the way in) by a shortest-path
-- search over town roads, pick one far from the entrance, and return the edges to walk:
-- the town roads to the exit, then the open road out. nil if the town has no other exit.
local function crossTown(entry, cameFrom, firstEdge)
    local dist, prevEdge, done = { [entry] = 0 }, {}, {}
    local exits = {}
    local visited = 0
    while visited < 3000 do
        local best, bd = nil, math.huge
        for nId, d in pairs(dist) do
            if not done[nId] and d < bd then best, bd = nId, d end
        end
        if not best then break end
        done[best] = true
        visited = visited + 1
        for _, id in ipairs(roads.node(best).edges) do
            if isTownEdge(id) then
                if best ~= entry or id == firstEdge then
                    local other = roads.otherEnd(id, best)
                    local nd = bd + roads.edge(id).length
                    if not done[other] and nd < (dist[other] or math.huge) then
                        dist[other], prevEdge[other] = nd, id
                    end
                end
            elseif best ~= entry and id ~= cameFrom then
                exits[#exits + 1] = { node = best, out = id }
            end
        end
    end
    if #exits == 0 then return nil end
    local e0 = roads.node(entry)
    local far = 0
    for _, x in ipairs(exits) do
        local n = roads.node(x.node)
        x.d = math.sqrt((n.x - e0.x) ^ 2 + (n.y - e0.y) ^ 2)
        if x.d > far then far = x.d end
    end
    local pick = {}
    for _, x in ipairs(exits) do if x.d >= far * 0.6 then pick[#pick + 1] = x end end
    local exit = pick[math.random(#pick)]
    local plan, nId = {}, exit.node
    while nId ~= entry do
        local id = prevEdge[nId]
        table.insert(plan, 1, id)
        nId = roads.otherEnd(id, nId)
    end
    plan[#plan + 1] = exit.out
    return plan
end

-- ---- road distance to the player --------------------------------------------------

local function along(pts, i, j)
    local d = 0
    for k = i, j - 1 do
        local a, b = pts[k], pts[k + 1]
        d = d + math.sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
    end
    return d
end

-- tiny binary heap of {d, node}
local function heapPush(h, d, n)
    h[#h + 1] = { d, n }
    local i = #h
    while i > 1 do
        local p = math.floor(i / 2)
        if h[p][1] <= h[i][1] then break end
        h[p], h[i] = h[i], h[p]
        i = p
    end
end
local function heapPop(h)
    local top = h[1]
    local last = table.remove(h)
    if #h > 0 then
        h[1] = last
        local i = 1
        while true do
            local l, r, m = 2 * i, 2 * i + 1, i
            if h[l] and h[l][1] < h[m][1] then m = l end
            if h[r] and h[r][1] < h[m][1] then m = r end
            if m == i then break end
            h[m], h[i] = h[i], h[m]
            i = m
        end
    end
    return top
end

-- node id -> road distance to the player, within approachRange; cached for a few seconds
local field = { time = -100, at = nil, dist = nil, edge = nil, idx = nil }
local function playerField()
    local p = player()
    if not p or not p.cell or not p.cell.isExterior then return nil end
    local now = core.getRealTime()
    if field.dist and now - field.time < 5 and field.at and dist2d(field.at, p.position) < 800 then
        return field.dist
    end
    field.time, field.at, field.dist, field.edge, field.idx = now, p.position, nil, nil, nil
    local e, i = roads.nearestPoint(p.position.x, p.position.y, 4000)
    if not e then return nil end
    field.edge, field.idx = e, i
    local edge = roads.edge(e)
    local dist, h = {}, {}
    local function relax(n, d)
        if d < (dist[n] or math.huge) and d <= cfg.approachRange then
            dist[n] = d
            heapPush(h, d, n)
        end
    end
    relax(edge.a, along(edge.pts, 1, i))
    relax(edge.b, along(edge.pts, i, #edge.pts))
    while #h > 0 do
        local top = heapPop(h)
        local d, n = top[1], top[2]
        if d <= dist[n] then
            for _, id in ipairs(roads.node(n).edges) do
                relax(roads.otherEnd(id, n), d + roads.edge(id).length)
            end
        end
    end
    field.dist = dist
    return dist
end

-- Approaching: the way on whose far end is closest to the player along the roads.
-- Returns the edge, or nil and why the approach ends: 'out of range' (no road distance
-- known here: the player is off the roads or too far along them) or 'walked past' (every
-- way on leads further away).
local function approachEdge(nav, node)
    local dist = playerField()
    if not dist or not dist[node] then return nil, 'out of range' end
    for _, id in ipairs(roads.node(node).edges) do
        if id == field.edge and id ~= nav.edge then
            nav.approach = false                      -- the player's own road: walk it, past them
            log.debug('group', nav.group or '?', "reached the player's road, walking it past them")
            return id
        end
    end
    local best, bestCost = nil, math.huge
    for _, id in ipairs(roads.node(node).edges) do
        if id ~= nav.edge then
            local far = dist[roads.otherEnd(id, node)]
            if far then
                local cost = far + roads.edge(id).length
                if cost < bestCost then best, bestCost = id, cost end
            end
        end
    end
    if best and bestCost <= dist[node] + 1 then return best end
    return nil, 'walked past'
end

-- nav = { edge, fromNode, idx, plan, planIdx, approach }: walking edge from fromNode; idx =
-- index of the last point handed out, in ptsFrom(edge, fromNode) order; plan = edges still
-- to take when crossing a town; approach = heading for the player.
local function nextEdgeAt(nav, node)
    if nav.approach then
        local id, why = approachEdge(nav, node)
        if id then
            nav.plan, nav.planIdx = nil, nil
            return id
        end
        nav.approach = false                          -- met or passed: travel on as usual
        log.debug('group', nav.group or '?', 'stops heading for the player:', why)
    end
    if nav.plan then
        local id = nav.plan[nav.planIdx]
        local e = id and roads.edge(id)
        if e and (e.a == node or e.b == node) then
            nav.planIdx = nav.planIdx + 1
            if nav.planIdx > #nav.plan then nav.plan, nav.planIdx = nil, nil end
            return id
        end
        nav.plan, nav.planIdx = nil, nil
    end
    local id = chooseNext(node, nav.edge)
    if id ~= nav.edge and isTownEdge(id) and not isTownEdge(nav.edge) then
        local plan = crossTown(node, nav.edge, id)
        if plan then
            nav.plan, nav.planIdx = plan, 2           -- plan[1] is the edge taken now
            if #plan < 2 then nav.plan, nav.planIdx = nil, nil end
            return plan[1]
        end
    end
    return id
end

local function extendRoute(nav, n)
    local out = {}
    local guard = 0
    while #out < n and guard < 200 do
        guard = guard + 1
        local pts = roads.ptsFrom(nav.edge, nav.fromNode)
        if nav.idx >= #pts then
            local node = roads.otherEnd(nav.edge, nav.fromNode)
            local nextEdge = nextEdgeAt(nav, node)
            nav.fromNode, nav.edge, nav.idx = node, nextEdge, 1
        else
            nav.idx = nav.idx + 1
            local p = pts[nav.idx]
            out[#out + 1] = util.vector3(p[1], p[2], p[3])
        end
    end
    return out
end

-- Waypoints handed out per request: fewer while heading for the player, so the route
-- keeps up with where they are now.
local function routeLength(nav)
    return (nav and nav.approach) and cfg.routeAheadApproach or cfg.routeAhead
end

local function navAt(edgeId, pointIdx, forward)
    local e = roads.edge(edgeId)
    if forward then
        return { edge = edgeId, fromNode = e.a, idx = pointIdx }
    end
    return { edge = edgeId, fromNode = e.b, idx = #e.pts - pointIdx + 1 }
end

-- Spawning toward the player: which way along the spawn edge is shorter to the player.
local function towardPlayer(edgeId, pointIdx)
    local dist = playerField()
    local e = roads.edge(edgeId)
    if dist and field.edge == edgeId and field.idx then
        return field.idx > pointIdx                   -- same road as the player: walk toward their point
    end
    if dist and (dist[e.a] or dist[e.b]) then
        local viaA = (dist[e.a] or math.huge) + along(e.pts, 1, pointIdx)
        local viaB = (dist[e.b] or math.huge) + along(e.pts, pointIdx, #e.pts)
        return viaB < viaA                            -- forward = toward b
    end
    local p = player()
    local a, b = roads.node(e.a), roads.node(e.b)
    return (b.x - p.position.x) ^ 2 + (b.y - p.position.y) ^ 2 < (a.x - p.position.x) ^ 2 + (a.y - p.position.y) ^ 2
end

local function navNear(pos)
    local e, i = roads.nearestPoint(pos.x, pos.y, 3000)
    if not e then return nil end
    return navAt(e, i, math.random() < 0.5)
end

-- ------------------------------------------------------------------ spawning

local function tryRoll(force)
    if not enabled then
        if force then log.always('spawning is turned off in the settings') end
        return
    end
    if pending and core.getRealTime() - pending.time < 5 then return end
    pending = nil
    local p = player()
    if not p or not p.cell or not p.cell.isExterior then return end
    local people, groups = count()
    if people >= cfg.maxTravelers or groups >= cfg.maxGroups then
        if force then log.always('at the cap:', people, 'travelers in', groups, 'groups') end
        return
    end
    if not force then
        local h = gameHour()
        local chance = cfg.spawnChance
        if h < cfg.hourStart or h >= cfg.hourEnd then chance = chance * cfg.nightFactor end
        if math.random() >= chance then return end
    end

    local pos = p.position
    local cands = {}
    for _, id in ipairs(roads.edgesNear(pos.x, pos.y, cfg.spawnMax)) do
        local e = roads.edge(id)
        local region = roads.node(e.a).region
        if not e.link and e.town <= cfg.maxTownShare and roster.morrowindRegions[region] then
            for i, pt in ipairs(e.pts) do
                local dx, dy = pt[1] - pos.x, pt[2] - pos.y
                local d = math.sqrt(dx * dx + dy * dy)
                if d >= cfg.spawnMin and d <= cfg.spawnMax then
                    cands[#cands + 1] = { edge = id, idx = i, region = region,
                                          pos = util.vector3(pt[1], pt[2], pt[3]) }
                end
            end
        end
    end
    if #cands == 0 then
        if force then log.always('no road within', cfg.spawnMin, '-', cfg.spawnMax, 'units') end
        return
    end
    for i = #cands, 2, -1 do
        local j = math.random(i)
        cands[i], cands[j] = cands[j], cands[i]
    end
    while #cands > cfg.candidates do table.remove(cands) end

    S.token = S.token + 1
    pending = { token = S.token, cands = cands, time = core.getRealTime() }
    local positions = {}
    for i, c in ipairs(cands) do positions[i] = c.pos end
    p:sendEvent('Travelers_CheckSpawn', { token = S.token, positions = positions, force = force })
end

local function register(obj, arch, group, isLeader, nav, region, size)
    local rec = types.NPC.records[obj.recordId]
    local who = {
        key = newKey(),
        name = rec and personalName(rec.race, rec.isMale) or nil,
        title = rec and rec.name or arch.name or arch.id,
        archetype = arch.id,
        region = regionName(region),
        companions = size - 1,
    }
    who.name = who.name or who.title
    local t = { obj = obj, arch = arch.id, group = group, leader = isLeader, nav = nav, who = who }
    S.travelers[obj.id] = t
    publish(t)
    if I.NpcsInMotion and I.NpcsInMotion.exclude then pcall(I.NpcsInMotion.exclude, obj) end
    return t
end

local function spawnGroup(cand, snapped)
    local p = player()
    local arch = pickArchetype(cand.region)
    if not arch then
        log.debug('no archetype for region', cand.region)
        return
    end
    local people = count()
    local size = math.random(arch.groupMin, arch.groupMax)
    size = math.min(size, cfg.maxTravelers - people)
    if size < 1 then return end

    local approach = math.random() < cfg.approachChance
    local forward
    if approach then forward = towardPlayer(cand.edge, cand.idx) else forward = math.random() < 0.5 end
    local arrives = math.random() < cfg.arriveChance
    local group = newGroupId()
    local nav = navAt(cand.edge, cand.idx, forward)
    nav.approach, nav.group = approach, group
    local route = extendRoute(nav, routeLength(nav))
    local heading = route[1] and (route[1] - snapped) or util.vector3(1, 0, 0)
    local yaw = math.atan2(heading.x, heading.y)
    local back = util.vector3(-math.sin(yaw), -math.cos(yaw), 0)

    local usedRecords = {}
    local leaderObj
    for i = 1, size do
        local recId = recordFor(arch, usedRecords)
        if not recId then break end
        local obj = world.createObject(recId)
        local at = snapped + back * (cfg.followGap * (i - 1))
        obj:teleport(p.cell, at, { rotation = util.transform.rotateZ(yaw), onGround = true })
        obj:addScript(TRAVELER_SCRIPT)
        if i == 1 then
            leaderObj = obj
            register(obj, arch, group, true, nav, cand.region, size).arrives = arrives
            obj:sendEvent('Travelers_Init', { role = 'leader', route = route, who = S.travelers[obj.id].who })
        else
            register(obj, arch, group, false, nil, cand.region, size).arrives = arrives
            obj:sendEvent('Travelers_Init', { role = 'follower', leader = leaderObj, who = S.travelers[obj.id].who })
        end
    end
    log.debug(('spawned %s group #%d of %d (%s, %s) at %.0f,%.0f (%.0f units away, region %s, heading %s)'):format(
        arch.id, group, size, leaderObj and S.travelers[leaderObj.id] and S.travelers[leaderObj.id].who.name or '?',
        (approach and 'coming your way, ' or '') .. (arrives and 'bound for the next town' or 'passing through'),
        snapped.x, snapped.y, dist2d(snapped, p.position), cand.region,
        forward and 'a->b' or 'b->a'))
end

-- ------------------------------------------------------------------ upkeep

local function despawn(t, why)
    S.travelers[t.obj.id] = nil
    unpublish(t.obj.id)
    if t.obj:isValid() then
        log.debug('despawn', t.obj.recordId, t.arch, 'group', t.group, '(' .. why .. ';',
            t.closest and ('closest to the player: %.0f)'):format(t.closest) or 'never measured)')
        t.obj:remove()
    end
end

local function controlled(obj)
    for _, path in ipairs(CONTROLLER_SCRIPTS) do
        if obj:hasScript(path) then return path end
    end
    return nil
end

-- The rest of a group walks on when one of them is taken over: a new leader if needed.
-- One leader per group: when the leader dies, disappears or is taken over, the first
-- remaining member leads (on the old leader's way, if it was nearby) and the rest follow
-- it. Returns the group's (new or existing) leader.
local function regroup(groupId)
    local members, oldNav = {}, nil
    for _, t in pairs(S.travelers) do
        if t.group == groupId and not t.held and t.obj:isValid() and not types.Actor.isDead(t.obj) then
            members[#members + 1] = t
        elseif t.group == groupId and t.leader and t.nav then
            oldNav = t.nav                            -- the dead leader's way on
            t.leader, t.nav = false, nil
        end
    end
    if #members == 0 then return nil end
    local lead
    for _, t in ipairs(members) do if t.leader then lead = t end end
    if lead then return lead end                     -- the leader is still with them
    lead = members[1]
    local nav = nil
    if oldNav then
        -- carry on the old leader's way: nearest point of its road, same direction
        local e = roads.edge(oldNav.edge)
        local best, bi = 2500 * 2500, nil
        for i, p in ipairs(e.pts) do
            local d = (p[1] - lead.obj.position.x) ^ 2 + (p[2] - lead.obj.position.y) ^ 2
            if d < best then best, bi = d, i end
        end
        if bi then
            nav = navAt(oldNav.edge, bi, oldNav.fromNode == e.a)
            nav.approach = oldNav.approach
        end
    end
    lead.leader, lead.nav = true, nav or navNear(lead.obj.position)
    if lead.nav then lead.nav.group = groupId end
    lead.obj:sendEvent('Travelers_Init', { role = 'leader',
        route = lead.nav and extendRoute(lead.nav, routeLength(lead.nav)) or {} })
    for i = 2, #members do
        members[i].leader, members[i].nav = false, nil
        members[i].obj:sendEvent('Travelers_Init', { role = 'follower', leader = lead.obj })
    end
    log.debug('group', groupId, 'regrouped under', lead.who and lead.who.name or lead.obj.recordId)
    return lead
end

-- A follower lost its leader (dead, removed): one new leader for the whole group.
local function onLeaderLost(data)
    local obj = data.actor
    local t = obj and S.travelers[obj.id]
    if not t or t.held then return end
    local lead = regroup(t.group)
    if lead and lead ~= t and not t.leader then
        obj:sendEvent('Travelers_Init', { role = 'follower', leader = lead.obj })
    end
end

local function handOff(t)
    local obj = t.obj
    local by = controlled(obj)
    if by and not t.held then
        t.held = true
        local oldGroup = t.group
        t.group = 'held_' .. obj.id
        t.leader, t.nav = false, nil
        obj:sendEvent('Travelers_Hold', {})
        log.debug(t.who and t.who.name or obj.recordId, 'taken over by', by)
        regroup(oldGroup)
    elseif not by and t.held then
        t.held = false
        if types.Actor.isDead(obj) then return end
        t.group, t.leader, t.nav = newGroupId(), true, nil
        obj:sendEvent('Travelers_Release', {})
        log.debug(t.who and t.who.name or obj.recordId, 'released, back on the roads')
    end
end

-- Leaders of arriving groups: once one has been on a town road for arriveAfter seconds,
-- the whole group is marked to go indoors. Then ask the player script which of the marked
-- travelers are out of sight; those are removed (Travelers_Hidden).
local hiddenToken = 0
local function arrivals(p)
    local now = world.getSimulationTime()
    for _, t in pairs(S.travelers) do
        if t.leader and t.arrives and not t.held and not t.indoors and t.obj:isValid()
                and not types.Actor.isDead(t.obj) then
            local e = roads.nearestPoint(t.obj.position.x, t.obj.position.y, 700)
            if e and isTownEdge(e) then
                t.townSince = t.townSince or now
                if now - t.townSince >= cfg.arriveAfter then
                    for _, m in pairs(S.travelers) do
                        if m.group == t.group and not m.held then m.indoors = true end
                    end
                    log.debug(t.who and t.who.name or t.obj.recordId, 'arrived in town; group', t.group,
                        'goes indoors when out of sight')
                end
            else
                t.townSince = nil
            end
        end
    end
    local ids, positions = {}, {}
    for id, t in pairs(S.travelers) do
        if t.indoors and not t.held and t.obj:isValid() and not types.Actor.isDead(t.obj) then
            ids[#ids + 1] = id
            positions[#positions + 1] = t.obj.position
        end
    end
    if #ids > 0 then
        hiddenToken = hiddenToken + 1
        p:sendEvent('Travelers_CheckHidden', { token = hiddenToken, ids = ids, positions = positions })
    end
end

local function maintain(full)
    local p = player()
    if not p then return end
    local outdoors = p.cell and p.cell.isExterior
    for id, t in pairs(S.travelers) do
        local obj = t.obj
        if not obj:isValid() or obj.count == 0 then
            S.travelers[id] = nil
            unpublish(id)
        else
            handOff(t)
            if full and obj:hasScript(NIGHT_PATROL_SCRIPT) then obj:removeScript(NIGHT_PATROL_SCRIPT) end
            if full and outdoors and not t.held and S.travelers[id] then
                local d = obj.cell and obj.cell.isExterior and dist2d(obj.position, p.position) or math.huge
                if d < (t.closest or math.huge) then t.closest = d end
                if types.Actor.isDead(obj) then
                    if d > cfg.corpseDist then despawn(t, 'corpse far away') end
                elseif d > cfg.despawnDist then
                    despawn(t, ('%.0f units away'):format(d))
                    if t.leader then
                        -- the rest of the group leaves too, unless they're near the player
                        for _, m in pairs(S.travelers) do
                            if m.group == t.group and not m.held and m.obj:isValid()
                                    and not types.Actor.isDead(m.obj) then
                                local md = m.obj.cell and m.obj.cell.isExterior
                                    and dist2d(m.obj.position, p.position) or math.huge
                                if md < (m.closest or math.huge) then m.closest = md end
                                if md > cfg.spawnMin then
                                    despawn(m, ('with their leader, %.0f units away'):format(md))
                                end
                            end
                        end
                    end
                end
            end
        end
    end
end

-- ------------------------------------------------------------------ handlers

local fullTimer = 0
local function onUpdate(dt)
    if dt <= 0 then return end
    maintTimer = maintTimer + dt
    if maintTimer >= 0.5 then
        fullTimer = fullTimer + maintTimer
        maintTimer = 0
        local full = fullTimer >= 2
        if full then fullTimer = 0 end
        maintain(full)
        if full and player() then arrivals(player()) end
    end
    rollTimer = rollTimer + dt
    if rollTimer >= cfg.rollInterval then
        rollTimer = 0
        tryRoll(false)
    end
end

local function onSpawnPoint(data)
    if not pending or data.token ~= pending.token then return end
    local cand = pending.cands[data.index]
    pending = nil
    if not cand then
        if data.force then log.always('no road point out of sight and on the navmesh; try again') end
        return
    end
    spawnGroup(cand, data.pos)
end

-- A traveler introduces itself whenever it becomes active (Travelers_Hello, with the
-- identity it keeps in its own saved data). One we aren't tracking (state lost, older
-- save, another mod's doing) is taken back: held if a controller script is attached,
-- else back on the roads, so it walks on and despawns instead of staying forever.
local function onHello(data)
    local obj = data.actor
    if not obj or not obj:isValid() or S.travelers[obj.id] then return end
    local who = data.who
    if type(who) ~= 'table' or not who.key then
        local rec = types.NPC.records[obj.recordId]
        who = { key = newKey(), name = rec and personalName(rec.race, rec.isMale) or nil,
                title = rec and rec.name or 'Traveler', archetype = 'traveler', region = '', companions = 0 }
        who.name = who.name or who.title
    end
    local t = { obj = obj, arch = who.archetype or 'traveler', group = newGroupId(), leader = true, nav = nil, who = who }
    S.travelers[obj.id] = t
    publish(t)
    log.info('adopted untracked traveler', who.name, obj.recordId)
    if types.Actor.isDead(obj) then return end
    local by = controlled(obj)
    if by then
        t.held, t.group, t.leader = true, 'held_' .. obj.id, false
        obj:sendEvent('Travelers_Hold', {})
    else
        obj:sendEvent('Travelers_Release', {})
    end
end

local function onNeedRoute(data)
    local obj = data.actor
    if not obj or not obj:isValid() then return end
    local t = S.travelers[obj.id]
    if not t or t.held then return end
    if not t.nav then
        t.nav = navNear(obj.position)
        t.leader = true
        if not t.nav then
            despawn(t, 'lost the road')
            return
        end
    end
    t.nav.group = t.group
    if t.nav.approach then
        local p = player()
        if p and dist2d(obj.position, p.position) < cfg.meetDist then
            t.nav.approach = false
            log.debug(t.who and t.who.name or obj.recordId, 'met the player, travelling on')
        end
    end
    obj:sendEvent('Travelers_Route', { route = extendRoute(t.nav, routeLength(t.nav)) })
end

local function onGiveUp(data)
    local obj = data.actor
    local t = obj and S.travelers[obj.id]
    if not t then return end
    local p = player()
    local d = p and dist2d(obj.position, p.position) or math.huge
    if d < cfg.spawnMin then
        -- in view: don't vanish, take a fresh spot on the graph instead
        t.nav = navNear(obj.position)
        if t.nav then
            obj:sendEvent('Travelers_Route', { route = extendRoute(t.nav, routeLength(t.nav)), reset = true })
            return
        end
    end
    for _, other in pairs(S.travelers) do
        if other.group == t.group and not other.held then despawn(other, 'stuck') end
    end
end

local function onSave()
    return { version = 1, state = S }
end

local function onLoad(saved)
    if saved and saved.state then
        S = saved.state
        S.pool = S.pool or {}
        S.travelers = S.travelers or {}
    end
    -- the storage section is rebuilt from our own state, so it never holds stale entries
    local values = {}
    for id, t in pairs(S.travelers) do
        if t.who and t.obj and t.obj:isValid() then values[id] = t.who end
    end
    IDENTITY:reset(values)
end

return {
    engineHandlers = {
        onUpdate = onUpdate,
        onSave = onSave,
        onLoad = onLoad,
        onActorActive = function(actor)
            if S.travelers[actor.id] and actor:hasScript(NIGHT_PATROL_SCRIPT) then
                actor:removeScript(NIGHT_PATROL_SCRIPT)
            end
        end,
    },
    eventHandlers = {
        Travelers_SpawnPoint = onSpawnPoint,
        Travelers_NeedRoute = onNeedRoute,
        Travelers_GiveUp = onGiveUp,
        Travelers_ForceRoll = function() tryRoll(true) end,
        Travelers_Hello = onHello,
        Travelers_LeaderLost = onLeaderLost,
        Travelers_Hidden = function(data)
            if data.token ~= hiddenToken then return end
            for _, id in ipairs(data.ids or {}) do
                local t = S.travelers[id]
                if t and t.indoors and not t.held and t.obj:isValid() and not types.Actor.isDead(t.obj) then
                    despawn(t, 'arrived, went indoors')
                end
            end
        end,
    },
    interfaceName = 'Travelers',
    interface = {
        version = 1,
        -- for other mods: leave these actors alone
        isTraveler = function(actor) return actor ~= nil and S.travelers[actor.id] ~= nil end,
        -- { key, name, title, archetype, region, companions } or nil
        info = function(actor)
            local t = actor and S.travelers[actor.id]
            return t and t.who or nil
        end,
        isHeld = function(actor)
            local t = actor and S.travelers[actor.id]
            return t ~= nil and t.held == true
        end,
        count = function() return count() end,
    },
}
