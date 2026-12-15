-- Travelers of Morrowind: player script.
-- Checks the global script's candidate road points: snaps each to the navmesh and keeps
-- the first one the player can't see (hidden by terrain or objects, behind the camera,
-- or far enough away). Also the debug hotkey: Ctrl+Shift+T spawns a group now.

local self = require('openmw.self')
local core = require('openmw.core')
local nearby = require('openmw.nearby')
local camera = require('openmw.camera')
local types = require('openmw.types')
local util = require('openmw.util')
local input = require('openmw.input')

local cfg = require('scripts.travelers.config')
local log = require('scripts.travelers.log')
local I = require('openmw.interfaces')

-- The settings group is registered by global.lua (global storage); the page is shown here.
I.Settings.registerPage {
    key = 'TravelersOfMorrowind',
    l10n = 'TravelersOfMorrowind',
    name = 'page_name',
    description = 'page_desc',
}

local HEAD = util.vector3(0, 0, 100)

local function hidden(pos)
    local cam = camera.getPosition()
    local target = pos + HEAD
    local toTarget = target - cam
    local dist = toTarget:length()
    if dist >= cfg.visibleOkDist then return true, 'far' end

    local fwd = camera.viewportToWorldVector(util.vector2(0.5, 0.5))
    local flatF = util.vector2(fwd.x, fwd.y):normalize()
    local flatT = util.vector2(toTarget.x, toTarget.y):normalize()
    if flatF:dot(flatT) < 0.2 then return true, 'behind' end   -- outside a ~150 degree cone ahead

    local ray = nearby.castRay(cam, target, {
        ignore = self.object,
        collisionType = nearby.COLLISION_TYPE.World + nearby.COLLISION_TYPE.HeightMap,
    })
    if ray.hit and (ray.hitPos - target):length() > 150 then return true, 'blocked' end
    return false
end

local function onCheckSpawn(data)
    local bounds = types.Actor.getPathfindingAgentBounds(self)
    for i, pos in ipairs(data.positions) do
        local snapped = nearby.findNearestNavMeshPosition(pos, {
            agentBounds = bounds,
            includeFlags = nearby.NAVIGATOR_FLAGS.Walk,
            searchAreaHalfExtents = util.vector3(400, 400, 1500),
        })
        if snapped then
            local ok, why = hidden(snapped)
            if ok then
                log.debug('spawn point', i, 'of', #data.positions, why)
                core.sendGlobalEvent('Travelers_SpawnPoint', { token = data.token, index = i, pos = snapped,
                                                               force = data.force })
                return
            end
        end
    end
    core.sendGlobalEvent('Travelers_SpawnPoint', { token = data.token, index = nil, force = data.force })
end

-- Which of the given travelers can go indoors unseen: out of sight and not close by, so
-- nobody vanishes right behind the player (turning around would show the gap).
local function goneUnseen(pos)
    local d = (pos - camera.getPosition()):length()
    if d < cfg.vanishMinDist then return false end
    local ok, why = hidden(pos)
    if not ok then return false end
    if why == 'behind' and d < cfg.vanishBehindDist then return false end
    return true
end

local function onCheckHidden(data)
    local out = {}
    for i, pos in ipairs(data.positions) do
        if goneUnseen(pos) then out[#out + 1] = data.ids[i] end
    end
    if #out > 0 then
        core.sendGlobalEvent('Travelers_Hidden', { token = data.token, ids = out })
    end
end

return {
    engineHandlers = {
        onKeyPress = function(key)
            if key.withCtrl and key.withShift and key.code == input.KEY.T and log.debugOn() then
                log.always('debug: spawning a group now')
                core.sendGlobalEvent('Travelers_ForceRoll')
            end
        end,
    },
    eventHandlers = {
        Travelers_CheckSpawn = onCheckSpawn,
        Travelers_CheckHidden = onCheckHidden,
    },
}
