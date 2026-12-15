-- Travelers of Morrowind: road network, from scripts/travelers/generated/roads.lua
-- (built by tools/roadgen/export_roads.py). Pure Lua, no OpenMW API: usable from
-- global and local scripts. Decoded once per script on first require.
--
--   local roads = require('scripts.travelers.roads')
--   roads.edgesNear(x, y, radius)  -> list of edge ids whose points come within radius
--   roads.nearestPoint(x, y, radius) -> edgeId, pointIndex, distance (nil if none)
--   roads.edge(id)                 -> {a=, b=, length=, link=, town=, pts={ {x,y,z}, ... }}
--                                     pts runs from node a to node b, ends included
--   roads.node(id)                 -> {x=, y=, z=, region=, named=, edges={ids}}
--   roads.otherEnd(edgeId, nodeId) -> node id at the far end
--   roads.ptsFrom(edgeId, nodeId)  -> the edge's points ordered starting at nodeId

local data = require('scripts.travelers.generated.roads')

local CELL = 8192

local M = { version = data.version, regions = data.regions }

local nodes, edges = {}, {}
local cellIndex = {}                -- "cx,cy" -> { edgeId, ... }

local function cellKey(cx, cy)
    return cx .. ',' .. cy
end

for line in data.nodes:gmatch('[^\n]+') do
    local x, y, z, r, named = line:match('^(%-?%d+) (%-?%d+) (%-?%d+) (%d+) (%d)$')
    nodes[#nodes + 1] = {
        x = tonumber(x), y = tonumber(y), z = tonumber(z),
        region = data.regions[tonumber(r) + 1] or '',
        named = named == '1',
        edges = {},
    }
end

for line in data.edges:gmatch('[^\n]+') do
    local head, rest = line:match('^([^|]*)|(.*)$')
    local a, b, len, link, town = head:match('^(%d+) (%d+) (%d+) (%d) (%d+)$')
    a, b = tonumber(a), tonumber(b)
    local na, nb = nodes[a], nodes[b]
    local pts = { { na.x, na.y, na.z } }
    local buf = {}
    for v in rest:gmatch('%-?%d+') do
        buf[#buf + 1] = tonumber(v)
        if #buf == 3 then
            pts[#pts + 1] = buf
            buf = {}
        end
    end
    pts[#pts + 1] = { nb.x, nb.y, nb.z }
    local id = #edges + 1
    edges[id] = {
        a = a, b = b, length = tonumber(len), link = link == '1',
        town = tonumber(town) / 100, pts = pts,
    }
    na.edges[#na.edges + 1] = id
    if b ~= a then nb.edges[#nb.edges + 1] = id end
    -- index the edge in every cell one of its points (or a midpoint) falls in
    local seen = {}
    for i = 1, #pts do
        local p, q = pts[i], pts[i + 1] or pts[i]
        for _, s in ipairs({ p, { (p[1] + q[1]) / 2, (p[2] + q[2]) / 2 } }) do
            local k = cellKey(math.floor(s[1] / CELL), math.floor(s[2] / CELL))
            if not seen[k] then
                seen[k] = true
                local list = cellIndex[k]
                if not list then
                    list = {}
                    cellIndex[k] = list
                end
                list[#list + 1] = id
            end
        end
    end
end

M.nodeCount, M.edgeCount = #nodes, #edges

function M.node(id) return nodes[id] end
function M.edge(id) return edges[id] end

function M.otherEnd(edgeId, nodeId)
    local e = edges[edgeId]
    return e.a == nodeId and e.b or e.a
end

function M.ptsFrom(edgeId, nodeId)
    local e = edges[edgeId]
    if e.a == nodeId then return e.pts end
    local out, pts = {}, e.pts
    for i = #pts, 1, -1 do out[#out + 1] = pts[i] end
    return out
end

-- Edge ids with any point within radius of (x, y).
function M.edgesNear(x, y, radius)
    local out, seen = {}, {}
    local r2 = radius * radius
    local c0x, c1x = math.floor((x - radius) / CELL), math.floor((x + radius) / CELL)
    local c0y, c1y = math.floor((y - radius) / CELL), math.floor((y + radius) / CELL)
    for cx = c0x, c1x do
        for cy = c0y, c1y do
            local list = cellIndex[cellKey(cx, cy)]
            if list then
                for _, id in ipairs(list) do
                    if not seen[id] then
                        seen[id] = true
                        for _, p in ipairs(edges[id].pts) do
                            local dx, dy = p[1] - x, p[2] - y
                            if dx * dx + dy * dy <= r2 then
                                out[#out + 1] = id
                                break
                            end
                        end
                    end
                end
            end
        end
    end
    return out
end

-- Nearest road point (by stored points, not the line between them).
function M.nearestPoint(x, y, radius)
    local best, be, bi = radius * radius, nil, nil
    for _, id in ipairs(M.edgesNear(x, y, radius)) do
        for i, p in ipairs(edges[id].pts) do
            local dx, dy = p[1] - x, p[2] - y
            local d = dx * dx + dy * dy
            if d < best then best, be, bi = d, id, i end
        end
    end
    if be then return be, bi, math.sqrt(best) end
end

return M
