-- Travelers of Morrowind: traveler (local script, attached by the global script).
--
-- leader:   walks its waypoints with Travel packages, asking the global script for more
--           before it runs out; skips a waypoint it can't reach, gives up after several.
-- follower: follows the leader; takes over as leader if the leader dies or disappears.
-- held:     another mod (Living Morrowind) has taken the traveler over; do nothing until
--           the global script releases it, then walk on as a leader from the nearest road.
-- Combat and other packages the engine pushes (fights, avoiding doors) are left alone;
-- walking resumes when they end.

local self = require('openmw.self')
local core = require('openmw.core')
local types = require('openmw.types')
local util = require('openmw.util')
local I = require('openmw.interfaces')

local cfg = require('scripts.travelers.config')
local log = require('scripts.travelers.log')

local TICK = 0.5
-- the package each role runs; anything else (combat, another mod's Follow) is in charge
local OURS = { leader = 'Travel', follower = 'Follow' }

local S = {
    role = nil,          -- 'leader' | 'follower'
    held = false,        -- taken over by another mod
    who = nil,           -- identity (key, name...), kept here too so it survives with the object
    leader = nil,        -- follower: the leader's object
    route = {},          -- leader: waypoints still to walk
    asked = nil,         -- real time of the last route request
    target = nil,        -- waypoint the current Travel package heads for
    lastPos = nil, stuckT = 0, stuck = 0,
}
local timer = 0

local function flat(a, b)
    local dx, dy = a.x - b.x, a.y - b.y
    return math.sqrt(dx * dx + dy * dy)
end

-- Templates can carry a hostile Fight value (some are bandits in another mod's hands); a
-- traveler with Fight 90 attacks the player's followers on sight. Cap it.
local function calm()
    local ok, err = pcall(function()
        local fight = types.Actor.stats.ai.fight(self)
        if fight.base > cfg.maxFight then
            log.debug(self.object.recordId, 'fight', fight.base, '->', cfg.maxFight)
            fight.base = cfg.maxFight
        end
    end)
    if not ok then log.warn('could not cap fight:', err) end
end

local function askRoute()
    local now = core.getRealTime()
    if S.asked and now - S.asked < 4 then return end
    S.asked = now
    core.sendGlobalEvent('Travelers_NeedRoute', { actor = self.object })
end

local function travelTo(pos)
    S.target = pos
    I.AI.startPackage({ type = 'Travel', destPosition = pos, cancelOther = true })
    S.lastPos, S.stuckT = self.position, 0
end

local function busyWithOther(pkg)
    -- a package we didn't start (combat, pursue, avoid door, another mod's Follow) is in charge
    return pkg ~= nil and pkg.type ~= OURS[S.role]
end

local function leaderTick(pkg)
    if #S.route < 4 then askRoute() end
    local target = S.route[1]
    if not target then return end

    if flat(self.position, target) < cfg.arriveDist then
        table.remove(S.route, 1)
        S.stuck = 0
        target = S.route[1]
        if not target then return end
        travelTo(target)
        return
    end
    if not pkg or pkg.type ~= 'Travel' or S.target ~= target then
        travelTo(target)
        return
    end

    -- progress check
    S.stuckT = S.stuckT + TICK
    if S.stuckT >= cfg.stuckTime then
        if S.lastPos and flat(self.position, S.lastPos) < cfg.stuckDist then
            S.stuck = S.stuck + 1
            log.debug(self.object.recordId, 'stuck, skipping waypoint', S.stuck)
            table.remove(S.route, 1)
            if S.stuck > cfg.maxStuck then
                S.stuck = 0
                core.sendGlobalEvent('Travelers_GiveUp', { actor = self.object })
                return
            end
            if S.route[1] then travelTo(S.route[1]) end
            return
        end
        S.lastPos, S.stuckT = self.position, 0
    end
end

local function followerTick(pkg)
    local l = S.leader
    if not l or not l:isValid() or l.count == 0 or types.Actor.isDead(l) then
        -- the global script picks one new leader for the whole group (Travelers_Init)
        local now = core.getRealTime()
        if not S.lostAsked or now - S.lostAsked > 4 then
            S.lostAsked = now
            log.debug(self.object.recordId, 'leader gone')
            core.sendGlobalEvent('Travelers_LeaderLost', { actor = self.object })
        end
        return
    end
    if not pkg or pkg.type ~= 'Follow' then
        I.AI.startPackage({ type = 'Follow', target = l, cancelOther = true })
    end
end

local function onUpdate(dt)
    if dt <= 0 or not S.role or S.held then return end
    timer = timer + dt
    if timer < TICK then return end
    timer = 0
    if types.Actor.isDead(self) then return end
    local pkg = I.AI.getActivePackage()
    if busyWithOther(pkg) then return end
    if S.role == 'leader' then leaderTick(pkg) else followerTick(pkg) end
end

return {
    engineHandlers = {
        onUpdate = onUpdate,
        onActive = function()
            calm()
            core.sendGlobalEvent('Travelers_Hello', { actor = self.object, who = S.who })
        end,
        onSave = function() return S end,
        onLoad = function(saved)
            if saved then S = saved end
            S.asked, S.target = nil, nil      -- re-issue packages after loading
        end,
    },
    eventHandlers = {
        Travelers_Init = function(data)
            calm()
            S.who = data.who or S.who
            S.role = data.role
            S.leader = data.leader
            S.route = data.route or {}
            I.AI.removePackages()
        end,
        Travelers_Hold = function()
            S.held = true
            S.route, S.target = {}, nil
        end,
        Travelers_Release = function()
            S.held = false
            S.role, S.leader, S.route, S.target, S.stuck = 'leader', nil, {}, nil, 0
            I.AI.removePackages()
            askRoute()
        end,
        Travelers_Route = function(data)
            if data.reset then S.route = {} end
            for _, p in ipairs(data.route or {}) do S.route[#S.route + 1] = p end
            S.asked = nil
        end,
    },
}
