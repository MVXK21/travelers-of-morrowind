-- Travelers of Morrowind <-> Living Morrowind bridge.
-- Travelers publishes each spawned traveler's identity in the global storage section
-- 'TravelersIdentity' (object id -> { key, name, title, archetype, region, companions }).
-- Readable from global and player scripts alike, whatever the load order; without
-- Travelers installed the section is simply empty and every function falls back.

local storage = require('openmw.storage')

local section = nil
local okSection, sectionErr = pcall(function() section = storage.globalSection('TravelersIdentity') end)
print('[Travelers bridge] loaded' .. (okSection and '' or (': no storage section: ' .. tostring(sectionErr))))

local B = {}
local diagnosed = false

-- One-time report when a runtime-spawned NPC has no identity: tells apart "nothing
-- published", "published under other ids" and "read failed".
local function diagnose(actor, how)
    if diagnosed then return end
    diagnosed = true
    local n, sample = 0, {}
    pcall(function()
        for k in pairs(section:asTable()) do
            n = n + 1
            if #sample < 5 then sample[#sample + 1] = tostring(k) end
        end
    end)
    print(('[Travelers bridge] no identity for %s (id %s, %s); section holds %d entries, e.g. %s')
        :format(tostring(actor.recordId), tostring(actor.id), how, n, table.concat(sample, ', ')))
end

-- Identity table for a traveler, or nil for everyone else.
function B.info(actor)
    if not section or not actor or not actor.id then return nil end
    local ok, v = pcall(function() return section:getCopy(actor.id) end)
    if ok and v ~= nil and v.key then return v end
    local rid = tostring(actor.recordId or '')
    if rid:sub(1, 10) == 'Generated:' then
        diagnose(actor, ok and ('value ' .. type(v)) or ('read failed: ' .. tostring(v)))
    end
    return nil
end

-- The id the daemon should know this NPC by: the traveler key, else the record id.
function B.key(actor)
    local t = B.info(actor)
    if t then return t.key end
    return actor and actor.recordId or nil
end

-- The traveler's personal name, else the given fallback.
function B.name(actor, fallback)
    local t = B.info(actor)
    if t and t.name then return t.name end
    return fallback
end

-- Extra target_data for the daemon (read by the Travelers addon), or nil.
function B.describe(actor)
    local t = B.info(actor)
    if not t then return nil end
    return {
        role = t.title, archetype = t.archetype, region = t.region,
        companions = t.companions or 0,
    }
end

return B
