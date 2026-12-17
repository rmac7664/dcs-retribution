-- DCS terrain export for the planning map.
--
-- Runs inside a DCS mission and samples the terrain through the scripting API:
-- ground height, surface type (land, water, road, runway) and the road and
-- railway networks. Results are written to
--   Saved Games\DCS\Retribution\TerrainExport\<theatre>\
-- and turned into map tiles by tools/terrainmap/make_tiles.py.
--
-- Requires io and lfs in mission scripts, which Retribution already needs.
-- The work is spread over many short steps so DCS stays responsive; progress
-- is shown on screen. TERRAIN_EXPORT (set before this file runs) chooses the area.

local cfg = TERRAIN_EXPORT or {}
local CX, CZ = cfg.centerX or 0, cfg.centerZ or 0
local HALF = cfg.halfSize or 80000          -- metres from centre to edge
local HEIGHT_STEP = cfg.heightStep or 100   -- metres between height samples
local SURFACE_STEP = cfg.surfaceStep or 50  -- metres between surface samples
local NET_STEP = cfg.networkStep or 1000    -- metres between road probes
local ROWS_PER_TICK = cfg.rowsPerTick or 4
local PROBES_PER_TICK = cfg.probesPerTick or 40

local theatre = env.mission.theatre or "unknown"
local outDir = lfs.writedir() .. "Retribution\\TerrainExport\\" .. theatre .. "\\"
lfs.mkdir(lfs.writedir() .. "Retribution")
lfs.mkdir(lfs.writedir() .. "Retribution\\TerrainExport")
lfs.mkdir(outDir)

local function say(text, seconds)
    trigger.action.outText("Terrain export: " .. text, seconds or 10, true)
    env.info("TerrainExport| " .. text)
end

local x0, z0 = CX - HALF, CZ - HALF
local size = HALF * 2

local function writeMeta(state)
    local f = assert(io.open(outDir .. "meta.lua", "w"))
    f:write(string.format(
        "return { theatre = %q, x0 = %.1f, z0 = %.1f, size = %.1f, heightStep = %d, surfaceStep = %d, networkStep = %d, state = %q }\n",
        theatre, x0, z0, size, HEIGHT_STEP, SURFACE_STEP, NET_STEP, state))
    f:close()
end

-- Grid pass: one text line per row, west to east, rows south to north (x grows north).
local function gridPass(fileName, step, sample, label, nextPass)
    local n = math.floor(size / step) + 1
    local f = assert(io.open(outDir .. fileName, "w"))
    local row = 0
    local function tick(_, t)
        for _ = 1, ROWS_PER_TICK do
            if row >= n then
                f:close()
                say(label .. " done")
                timer.scheduleFunction(nextPass, nil, t + 0.1)
                return nil
            end
            local x = x0 + row * step
            local parts = {}
            for col = 0, n - 1 do
                parts[col + 1] = sample(x, z0 + col * step)
            end
            f:write(table.concat(parts, " "), "\n")
            row = row + 1
        end
        if row % 40 == 0 then say(string.format("%s %d%%", label, math.floor(100 * row / n)), 5) end
        return t + 0.01
    end
    return tick
end

local function height(x, z)
    return string.format("%d", math.floor(land.getHeight({ x = x, y = z }) + 0.5))
end

local function surface(x, z)
    return tostring(land.getSurfaceType({ x = x, y = z }))
end

-- Network pass: snap a probe grid to the nearest road (or rail) point, then ask
-- DCS for the path to the snapped point of the next probe east and north. The
-- returned paths follow the real road vertices; detours are dropped.
local function networkPass(kind, fileName, label, nextPass)
    local n = math.floor(size / NET_STEP) + 1
    local snapped = {}
    local f = assert(io.open(outDir .. fileName, "w"))
    local i = 0
    local total = n * n
    local seen = {}

    local function snap(r, c)
        local key = r * n + c
        if snapped[key] == nil then
            local ok, sx, sz = pcall(land.getClosestPointOnRoads, kind, x0 + r * NET_STEP, z0 + c * NET_STEP)
            if ok and sx and math.abs(sx - (x0 + r * NET_STEP)) <= NET_STEP
                and math.abs(sz - (z0 + c * NET_STEP)) <= NET_STEP then
                snapped[key] = { x = sx, z = sz }
            else
                snapped[key] = false
            end
        end
        return snapped[key]
    end

    local function link(a, b)
        if not a or not b then return end
        local d = math.sqrt((a.x - b.x) ^ 2 + (a.z - b.z) ^ 2)
        if d < 1 then return end
        local ok, path = pcall(land.findPathOnRoads, kind, a.x, a.z, b.x, b.z)
        if not ok or type(path) ~= "table" or #path < 2 then return end
        local length, pts = 0, {}
        for k, p in ipairs(path) do
            if k > 1 then length = length + math.sqrt((p.x - path[k - 1].x) ^ 2 + (p.y - path[k - 1].y) ^ 2) end
            pts[k] = string.format("%.0f,%.0f", p.x, p.y)
        end
        if length > 2.5 * d + 200 then return end  -- a detour, not a direct road
        local line = table.concat(pts, ";")
        if not seen[line] then
            seen[line] = true
            f:write(line, "\n")
        end
    end

    local function tick(_, t)
        for _ = 1, PROBES_PER_TICK do
            if i >= total then
                f:close()
                say(label .. " done")
                timer.scheduleFunction(nextPass, nil, t + 0.1)
                return nil
            end
            local r, c = math.floor(i / n), i % n
            local here = snap(r, c)
            if here then
                if c + 1 < n then link(here, snap(r, c + 1)) end
                if r + 1 < n then link(here, snap(r + 1, c)) end
            end
            i = i + 1
        end
        if i % (PROBES_PER_TICK * 50) == 0 then say(string.format("%s %d%%", label, math.floor(100 * i / total)), 5) end
        return t + 0.01
    end
    return tick
end

local function finished()
    writeMeta("complete")
    say("finished. Files are in Saved Games\\DCS\\Retribution\\TerrainExport\\" .. theatre .. ". You can quit the mission.", 600)
    return nil
end

local rails = networkPass("railroads", "rails.txt", "Railways", finished)
local roads = networkPass("roads", "roads.txt", "Roads", rails)
local surfaces = gridPass("surface.txt", SURFACE_STEP, surface, "Water and roads", roads)
local heights = gridPass("heights.txt", HEIGHT_STEP, height, "Heights", surfaces)

writeMeta("running")
say(string.format("starting on %s, %d km square. This takes a while; leave DCS running.", theatre, size / 1000), 20)
timer.scheduleFunction(heights, nil, timer.getTime() + 2)
