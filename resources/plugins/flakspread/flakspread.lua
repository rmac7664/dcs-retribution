-- Inaccurate AAA (Stormtrooper-style)
--
-- DCS gun AI leads its target almost perfectly. Scripts can't change that
-- aim, so this takes the aiming away from the guns: unguided AAA sites are
-- told to engage ground targets only, and the script orders them to fire at
-- a point some seconds ahead of the nearest enemy aircraft they can see, with
-- random spread. Holding course flies you into the barrage; jinking avoids it.
--
-- Only Retribution air defence site groups are touched (never front-line or
-- convoy groups), and only when every armed unit in the group is an unguided
-- gun. A radar-directed gun (Shilka, Gepard, Vulcan) or a missile launcher in
-- the group leaves it with normal DCS behaviour; search radars don't.

local options = { spread = 150, maxRange = 6000, debug = false }

if dcsRetribution and dcsRetribution.plugins and dcsRetribution.plugins.flakspread then
    local cfg = dcsRetribution.plugins.flakspread
    for key, _ in pairs(options) do
        if cfg[key] ~= nil then
            options[key] = cfg[key]
        end
    end
end

local SPREAD = math.max(20, tonumber(options.spread) or 150)
local MAX_RANGE = math.max(1000, tonumber(options.maxRange) or 6000)
local DEBUG = options.debug == true
local TICK = 1            -- seconds between scheduler runs
local RETASK = 5          -- seconds between new aim points for one site
local PER_TICK = 20       -- sites handled per scheduler run
local RESTRICT_TARGETS, GROUND_ONLY = 28, 2

local function log(text)
    env.info("FlakSpread| " .. text)
end

local sites = {}          -- list of {name=, firing=}
local nextSite = 1

local function eligible(group)
    local flak = false
    for _, unit in ipairs(group:getUnits()) do
        if unit:hasAttribute("SAM LL") or unit:hasAttribute("AA_missile") then
            return false
        end
        if unit:hasAttribute("AA_flak") then
            -- Radar-directed guns (Shilka, Gepard, Vulcan) keep their accuracy.
            if unit:hasSensors(Unit.SensorType.RADAR) then return false end
            flak = true
        elseif unit:hasAttribute("Armed vehicles") or unit:hasAttribute("Armed ships") then
            return false  -- tanks, IFVs etc. must not be turned on the sky
        end
    end
    return flak
end

local function setup()
    local names = (dcsRetribution and dcsRetribution.AirDefenseGroups) or {}
    for _, name in ipairs(names) do
        local group = Group.getByName(name)
        if group and group:isExist() and eligible(group) then
            local controller = group:getController()
            controller:setOption(RESTRICT_TARGETS, GROUND_ONLY)
            controller:setOption(AI.Option.Ground.id.ALARM_STATE, AI.Option.Ground.val.ALARM_STATE.RED)
            sites[#sites + 1] = { name = name, firing = false }
            if DEBUG then log("controlling " .. name) end
        end
    end
    log(#sites .. " unguided AAA sites controlled, spread " .. SPREAD .. " m, range " .. MAX_RANGE .. " m")
end

-- Airborne enemy aircraft per coalition, rebuilt at most once per tick.
local airCache, airCacheTime = {}, -1

local function airborne(side, now)
    if airCacheTime ~= now then airCache, airCacheTime = {}, now end
    if airCache[side] then return airCache[side] end
    local list = {}
    for _, category in ipairs({ Group.Category.AIRPLANE, Group.Category.HELICOPTER }) do
        for _, group in ipairs(coalition.getGroups(side, category)) do
            for _, unit in ipairs(group:getUnits()) do
                if unit:isExist() and unit:inAir() then list[#list + 1] = unit end
            end
        end
    end
    airCache[side] = list
    return list
end

local function centre(group)
    local units = group:getUnits()
    local x, y, z = 0, 0, 0
    for _, unit in ipairs(units) do
        local p = unit:getPoint()
        x, y, z = x + p.x, y + p.y, z + p.z
    end
    local n = #units
    return { x = x / n, y = y / n, z = z / n }
end

local function distance(a, b)
    local dx, dy, dz = a.x - b.x, a.y - b.y, a.z - b.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)
end

local function jitter()
    return (math.random() * 2 - 1) * SPREAD
end

local function aimAt(site, now)
    local group = Group.getByName(site.name)
    if not group or not group:isExist() or group:getSize() == 0 then return false end
    local controller = group:getController()
    local gun = centre(group)
    local eye = { x = gun.x, y = land.getHeight({ x = gun.x, y = gun.z }) + 5, z = gun.z }
    local enemy = group:getCoalition() == coalition.side.RED and coalition.side.BLUE or coalition.side.RED

    local best, bestDist
    for _, unit in ipairs(airborne(enemy, now)) do
        local p = unit:getPoint()
        local d = distance(eye, p)
        if d <= MAX_RANGE and (not bestDist or d < bestDist) and land.isVisible(eye, p) then
            best, bestDist = unit, d
        end
    end

    if not best then
        if site.firing then controller:resetTask(); site.firing = false end
        return true
    end

    -- Aim well ahead of where the shells would meet the aircraft (same idea as
    -- Stormtrooper), plus random spread, so only a steady target flies into it.
    local p, v = best:getPoint(), best:getVelocity()
    local lead = 6 + 2 * bestDist / 3000 + (math.random() * 4 - 2)
    local aim = {
        x = p.x + v.x * lead + jitter(),
        y = p.y + v.y * lead + jitter() / 2,
        z = p.z + v.z * lead + jitter(),
    }
    local ground = land.getHeight({ x = aim.x, y = aim.z })
    if aim.y < ground + 30 then aim.y = ground + 30 end

    controller:setTask({
        id = "FireAtPoint",
        params = {
            point = { x = aim.x, y = aim.z },
            radius = SPREAD,
            expendQtyEnabled = false,
            altitude = aim.y,
            alt_type = 0,
        },
    })
    site.firing = true
    return true
end

local function tick(_, now)
    local count = #sites
    if count == 0 then return nil end
    for _ = 1, math.min(PER_TICK, count) do
        if nextSite > #sites then nextSite = 1 end
        local site = sites[nextSite]
        if not site.due or site.due <= now then
            local ok, alive = pcall(aimAt, site, now)
            if not ok then
                log("error at " .. site.name .. ": " .. tostring(alive))
                alive = true
            end
            if alive == false then
                table.remove(sites, nextSite)
            else
                site.due = now + RETASK + math.random()
                nextSite = nextSite + 1
            end
        else
            nextSite = nextSite + 1
        end
        if #sites == 0 then return nil end
    end
    return now + TICK
end

timer.scheduleFunction(function(_, now)
    local ok, err = pcall(setup)
    if not ok then log("setup failed: " .. tostring(err)); return nil end
    if #sites > 0 then timer.scheduleFunction(tick, nil, now + TICK) end
    return nil
end, nil, timer.getTime() + 3)
