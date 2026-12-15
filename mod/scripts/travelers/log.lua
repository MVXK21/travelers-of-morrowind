-- Travelers of Morrowind: logging. Lines go to openmw.log with a "[Travelers]" prefix.
-- Warnings always print; info and debug lines only while the "Debug logging" setting is
-- on. The setting lives in global storage, which every script context can read.

local storage = require('openmw.storage')

local M = {}
M.GROUP = 'SettingsTravelersOfMorrowind'   -- settings group / storage section (see global.lua)

local section = nil
function M.debugOn()
    if not section then
        local ok, s = pcall(storage.globalSection, M.GROUP)
        if not ok then return false end
        section = s
    end
    local ok, v = pcall(section.get, section, 'debugLog')
    return ok and v == true
end

local function fmt(...)
    local parts = {}
    for i = 1, select('#', ...) do parts[#parts + 1] = tostring((select(i, ...))) end
    return table.concat(parts, ' ')
end

function M.debug(...) if M.debugOn() then print('[Travelers] ' .. fmt(...)) end end
function M.info(...) if M.debugOn() then print('[Travelers] ' .. fmt(...)) end end
function M.warn(...) print('[Travelers] WARNING: ' .. fmt(...)) end
-- always printed (answers to the debug hotkey, startup line)
function M.always(...) print('[Travelers] ' .. fmt(...)) end

return M
