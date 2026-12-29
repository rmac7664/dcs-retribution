# Fork notes

Background for working on Reid's fork. Facts here were true when written; check the
code before relying on a detail.

## What the personal build is

`personal/my-tweaks` is upstream Retribution (`dev`) plus:

- **From DCS Escalation** (juanjux/dcs-escalation, merged 2026-11, then trimmed
  2026-11-29): the AI commander (OPFOR High Command and the BLUFOR AI agent, with
  its docs in `game/agent/docs`), Escalation's UI, Ground Movement plugin, package
  prerequisites, kneeboards, GPS jamming, persistent ship/building damage, and its
  freeze diagnostics in `dcs_retribution.lua`. Escalation updates are no longer
  taken.
- **Removed again** (by Reid's choice): Escalation's reworked IADS (Retribution's
  IadsNetwork and Skynet plugin are back), Live Pilots (hidden and forced off;
  Retribution's mission-count levelling is back; the dormant code is still there),
  Realistic CAS with its AI AFAC (JTACs and MooseAutolase are back), and the
  logistics system (2026-12-06; it lives only on the `logistics` branch).
- **Reid's own additions**: DCS-ATC / SkyEye radio presets, Carrier Deck Clear
  plugin, ATO timeline window, KC-135 cruise speed, `state.json` written to
  `Saved Games\DCS\Missions`, and Fast Forward kept.

Old saves keep loading through `__setstate__` migrations and
`persistency.MigrationUnpickler` (retired logistics objects become
`RetiredObject` and are dropped). Never rename or move a class that ends up in a
save without such a mapping.

The installed app and its folder are still called "DCS Escalation"
(`escalation_main.exe`); that is Escalation's branding, kept as is.

## DCS-ATC and SkyEye presets

Reid's group runs DCS-ATC (his fork, rmac7664/DCS-ATC-Cloud-Recognition) on a
friend's dedicated server, with SkyEye as the GCI bot on **269.0**.

- `game/radio/dcsatc.py` reads `config.jsonc` and `frequencies.jsonc` from
  `Saved Games\DCS-ATC` at every mission generation; with no files, the vanilla
  presets apply.
- Setting: Mission Generator → "Radio presets for DCS-ATC and SkyEye" (on by
  default). `CommonRadioChannelAllocator.assign_dcs_atc_channels` builds player
  presets, each frequency once: departure airfield, carrier (Strike/Marshal/Tower/
  Paddles) and Red Crown, Centers along the route, AWACS (SkyEye 269.0, then the
  friendly in-game AWACS), JTACs, package, arrival, tankers, divert. Stations the
  main radio can't tune go on the second radio.
- `MissionGenerator.reserve_dcs_atc_frequencies` keeps every DCS-ATC and SkyEye
  frequency away from flights, so the in-game AWACS never lands on a controller.
- The AWACS and tankers of one support package share the package frequency (as in
  upstream).

## Carrier Deck Clear

`resources/plugins/deckclear` (on by default): removes AI (never players) from a
ship's deck a set time after landing, plus a backstop for AI that has flown and
then sits still on deck. Removed units are listed in `RetributionDeckCleared` so
`dcs_retribution.lua` doesn't count them as losses. Log lines start with
`DECKCLEAR:`.

## Inaccurate AAA

`resources/plugins/flakspread` (on by default, added 2026-12): Stormtrooper-style
AAA, written for this build (WirtsTools' Stormtrooper AA is the idea, but its
licence is non-commercial and it needs `AA_` group names). Mission generation
passes the DCS names of air defence site groups as `dcsRetribution.AirDefenseGroups`;
the script takes over a site only if its guns have no radar and it has no missile
launchers, sets it to engage ground targets only, and every few seconds orders
FireAtPoint well ahead of the nearest visible enemy aircraft (players and AI) with
random spread. Log lines start with `FlakSpread|`. Not yet tested in DCS: if the
guns stay silent, FireAtPoint at altitude is the first suspect.

## Low-level attacks and AI lofting

Flown in DCS 2.9.34 with F-16s and F-4Es (Shrikes with the F-4E only):

- AI flights set to Loft use DCS's `TossAttack` task (`waypoints/lowlevel.py`), one
  pass per flight. Rules of engagement set to weapons free turn the toss into a level
  drop, and `TossAttack` never fires Shrikes.
- The AI often skips an attack ordered from 45 NM out, so low-level flights get the
  order 20 NM from the target.
- The AI lofts a Shrike when the missile's own `EAS_bypass_ctrl` setting is 0 (1 is
  Direct). Each seeker head also needs its own frequency limits.
- One-time SEAD orders are dropped if the radars are tracking another aircraft, so
  `seadingress.py` adds an `EngageGroup` order that lasts five minutes. That limit is
  not yet tested in DCS.

## DCS Terrain map

A planning-map base layer drawn from DCS's own terrain (added 2026-12), so points
like F-4E VIPs can be picked against what exists in the sim. Three steps:

1. `tools/terrainmap/make_export_mission.py THEATRE CX CZ HALF OUT.miz` builds a
   mission that runs `terrain_export.lua`; flown as spectator in DCS it samples
   heights (100 m), surface type (50 m: water, road, runway) and the road and rail
   networks (`land.findPathOnRoads` between 1 km probes), writing to
   `Saved Games\DCS\Retribution\TerrainExport\<theatre>`.
2. `tools/terrainmap/make_tiles.py EXPORT_DIR towns.lua OUT.mbtiles` renders WebP
   tiles (zoom 7-13: relief, contours, water, roads, rails, DCS towns.lua names,
   airfields). Needs cairocffi, so it runs in the cloud workspace, not the app.
3. The app serves `Saved Games\DCS\Retribution\TerrainMap\<terrain.name>.mbtiles`
   at `/terrain-map/...`; the map panel shows a "DCS Terrain" button only when the
   file exists (Esri Topographic stays underneath outside the exported area).

Tiles are made from DCS data, so they stay on Reid's PC, never in the repository.
They don't follow DCS updates; re-export a theatre after a terrain update. Forests
and built-up areas aren't available from the scripting API.

## How Retribution works (short)

- Turn: `Game.initialize_turn` plans (AI missions, purchases); mission generation
  writes the `.miz`; in DCS, `dcs_retribution.lua` writes `state.json`;
  `MissionResultsProcessor.commit` applies results; `Game.finish_turn` does income,
  deliveries and transfers.
- `initialize_turn` also re-runs mid-turn (buying/selling a SAM, cheats) and wipes
  the ATO, so once-per-turn logic goes in `finish_turn`.
- Key bases and ground objects by `cp.id` / `tgo.id`, never by name.
- Settings are declared once in `game/settings/settings.py` and appear in the UI
  automatically.
- Results map back only through unit names in the in-memory UnitMap: reloading a
  save between generating and debriefing a mission loses the results.
- Only `game/` and `tests/` are type-checked in CI.

## Known upstream bugs fixed here

Kept when logistics was removed, and worth offering upstream: the `Player` enum
refund check (`coalition.py`), the helicopter airlift range check (measured from
the pickup), AI targeting its own convoys and cargo ships instead of the enemy's,
carrier cargo stops, and CTLD zones at carriers.

## Other branches

- `dev`: mirror of upstream. Sync it with GitHub's "Sync fork", never commit to it.
- `logistics`: the logistics mod meant for the Retribution devs. Before it goes
  upstream: finish DCS testing, talk to the devs on Discord (mention the AI
  assistance), split into reviewable pull requests, leave CI workflow changes out.
- `fix/upstream-airlift-refunds`, `fix/transport-squadron-change`,
  `perf/landmap-checks`: standalone upstream fixes; no pull requests opened yet.
- Ideas Reid parked: AI landing sequencing at busy airfields (MOOSE FLIGHTCONTROL,
  AI only, off by default); real F-14 squadron callsigns; Splash Damage performance
  options.

## Upstream updates

Reid decides when to take a Retribution update ("wait for a more impactful one").
Merge `dev` into `personal/my-tweaks`, resolve conflicts in the Escalation-changed
files, run the checks, generate missions on a couple of saves.
