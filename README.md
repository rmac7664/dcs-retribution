<p align="center">
  <img src="resources/ui/splash_screen.png" width="720" alt="DCS Escalation">
</p>

# DCS Escalation

A dynamic campaign generator for DCS World, and the third name in one line of work:
**DCS Liberation** was written by shdwp and rewritten by Khopa; **DCS Retribution**
was forked from it in 2022 and is still
[actively developed](https://github.com/dcs-retribution/dcs-retribution). **DCS
Escalation** is a personal fork of Retribution by **juanjux**, carrying features and
fixes that are not (yet) in it — some of them adapted from the
[414Ret fork](https://github.com/bradyccox/414Ret).

Everything Retribution does, Escalation does. What follows is what it does on top.

# What is this exactly?

In a nutshell, Escalation is turn based dynamic campaign generator where every turn is about 4 hours if passing time. Using a UI separate from DCS,
you decide what packages and flights will do, what targets will be attacked, what you will 
improve of your air defenses and money-producing buildings, et cetera. You could assign yourself as a player (or several players, for multiplayer missions) to any of the defined packages. 
Then you would click on "take off", and it will generate a DCS mission. You would then hop into DCS, load and play that mission, and everything that happened during it would be recorded and persisted 
for the next turn, then you would go back to Escalation UI and repeat, until either your side (OWNFOR) or the enemy one (OPFOR) wins.

# What does Escalation adds over it's ancestors Liberation and Retribution?

## LLM-controlled OPFOR (REST API + MCP)
An external LLM (Claude, ChatGPT, etc) can play the enemy commander. A REST API and an MCP server expose a
token-frugal turn context (forces, targets, threats, economy, naval, motorpools, runway
states, plus an optional rendered map image) and full player parity to act on it:
packages and flights, buying and selling, front-line stances, squadron relocation,
fleet movement, repairs and rebuilds. The LLM gets its own briefing at `/start` and
`/howtoplay`. Just copy the local URL from the button to Claude Coword, ChatGPT Codex, Grok build
or any other LLM that has a local interface, and start playing with it controlling OPFOR.

**This is probably the biggest difference and how Escalation is meant to be played**; having a reasonably competent enemy totally 
changes the engagement and fun factor of every campaign. While the current version still keeps the inherited dumb OPFOR planner, 
it will probably be removed in the future.

## In-Mission Air Commander (IMAC)

Optional in-mission scripted air coordination for each coalition, without an LLM. While an operating airborne AWACS or a powered command centre survives, IMAC redirects available BARCAP/TARCAP patrols and returning fighter-capable flights against detected air threats, including interceptable cruise and anti-ship missiles. It temporarily repositions vulnerable flights and holds attacks behind known SAM defences while DEAD remains available. SAM avoidance and protective fighter evasion have independent switches; DEAD/SEAD missions ignore SAM rings by default, and Escort/Fighter Sweep flights do not evade fighters by default. Orders retain fuel, terrain and pursuit limits; the original mission remains suspended underneath. Active attack and escort missions are not interrupted for interception. Player/Client groups are never tasked, and F10 controls can pause automatic command before manual orders. Off by default under **Mission Generator → In-Mission Air Commander**. See [IMAC behaviour and limits](docs/imac.md).

## Saved map drawings

Taken from Retlab: Use the map's Draw tool to add vertices, then save a named line or area to a
player aircraft.

## Reactive BARCAP refuelling

AI-only BARCAPs with compatible planned tanker support monitor the flight's
estimated briefing BINGO against actual remaining fuel while on station. If more
than twenty minutes remain and a live compatible tanker is reachable with reserve,
the flight pushes a native refuelling task and resumes its suspended orbit after
topping off. Its original station end does not change.


## Frontline MANPADS teams

Frontline MANPADS use a vehicle-based allowance rather than a chance per group.
By default, each side receives one team per eight combat vehicles on each front,
rounded to the nearest team, minus any MANPADS already deployed there. Trucks and
infantry do not increase the allowance. Each added team has one launcher and a
rifleman from its faction when available. Teams are spread among formations,
prefer APCs/IFVs, and defend their initial positions even with normal infantry
generation off. The ratio is configurable under Difficulty; zero or switching off
*Manpads on frontlines* disables additional teams. Generated support teams are
still recreated for each mission; persistent losses and stock-based replacements
are not implemented yet.

## High Command

- **Each turn the High Command requests enemy objectives taken, each with a prize**
  paid at once or as a ticket to spend later. Its window, opened from the command
  bar, lists the requests open and spends the tickets.
  ([#421](https://github.com/juanjux/dcs-escalation/pull/421),
  [#432](https://github.com/juanjux/dcs-escalation/pull/432),
  [#433](https://github.com/juanjux/dcs-escalation/pull/433))

## Campaign alerts

The bell at the top right highlights campaign events and problems requiring attention:
weak fronts, captures and losses, completed buildings, and
missile assignments needing review. Open an alert to reach its pilot, base or site.
Acknowledgements persist in the campaign save; unresolved conditions return next turn,
including confirmed missile GPS assignments with no known target. Weapon-stock alerts
are reserved for a future stock system.

## Missile target assignments

Assign a persistent land-attack target to a missile site or capable ship from its
location dialog, using an enemy objective's code name, GPS coordinates or the main
map. Selection checks minimum and maximum range and the campaign's launch limits.
Linked objectives are cleared when destroyed or captured; empty GPS points require
confirmation and keep firing each turn until cancelled. Ships retain their finite
campaign magazines. OPFOR has equivalent REST/MCP commands and target discovery.

## Ground Movement

Ground Movement, under **Mission Generator → Ground Movement**, moves convoys and reserve armor groups over
multiple turns, with route previews, transport requirements and persistent losses.
From a base's Transfer Units dialog, deploy a custom mix of available vehicles to
friendly GPS coordinates. Survivors form an active Reserve Armor Group that can
defend its position or be moved again. Choose a GPS destination on an interactive
map with route highlighting, distance, estimated arrival and validity feedback.
Intel's Transfers tab includes these active deployments with the group name,
surviving/original unit count, GPS destination and progress. Stopping a movement
leaves its units deployed at their current position, without returning base stock.
Groups reached or passed by their front automatically reinforce its supporting
base, including groups in transit. Normal deployment limits apply, with surplus
kept in the Motor Pool. Ground Movement requires Motor Pool.
The OPFOR REST/MCP API supports the same reserve movements and base-stock deployments
under BLUE's territory, transport and distance rules. Mobile SAM batteries with towed
units can buy faction towing trucks from their location dialog or the OPFOR API,
without replacing the battery. The total truck limit is the number of towable units
plus two, including existing and destroyed trucks so repairs cannot exceed it.
Mobile SAM/radar sites can also
relocate whole to friendly GPS positions. Each towed piece needs a surviving tractor
in the battery; fixed/unknown units and pending repairs block relocation. Radars,
jammers and weapons start packed and offline during transit, while the convoy remains
attackable. Validated Osa, HEMTT C-RAM, Tor-M2K and complete Buk-M3 configurations can
stop to engage their own detected enemies within a range/height envelope, or defend
after a hit, then pack and resume their remaining route. Native reloading
can delay recovery by several minutes. Unknown/mixed batteries, loaded weapons,
Sky Sabre and S-350 remain packed. Moving sites stay outside the IADS network.
Arrival or an explicit stop redeploys survivors in their original formation
without changing the site or unit identities. The same controls are available through
the OPFOR API with `source_kind:"sam"`.

Select units, then use **Choose on map…** in the movement dialog or Transfer Units'
GPS mode. The main map temporarily switches to destination selection without
loading a second map. Move the cursor to preview the route, distance and arrival
estimate; an X marks blocked positions. Click a valid destination to return to the dialog,
then confirm with **Dispatch**. Escape or Cancel leaves orders unchanged. The
previous map view and campaign controls are restored when selection ends.

## Interface

- **The interface has been rebuilt.** Dialogs, lists and panels were redrawn to one
  visual language.

  <img src="https://raw.githubusercontent.com/juanjux/dcs-escalation/juanjux/screenshots/airwing-redesign.png" width="760">

- **Destroyed-site filters are separate for each coalition and repairability.**
  Map layers can hide destroyed repairable sites independently from permanent losses.
  Partially damaged sites remain visible, and campaign saves retain the filter choices.

- **Coordinates anywhere on the map, in the format of choice.** A picker reads any
  point, the objective dialog gives the coordinates of every unit and building, and both
  copy to the clipboard. DMS, decimal minutes, decimal degrees and MGRS, set on the new
  General settings page.
  ([#296](https://github.com/juanjux/dcs-escalation/pull/296))

- **A point on the map can be saved into the player's aircraft**, as a waypoint or a
  markpoint, with the height of the ground under it looked up from an open elevation
  model. Mostly useful for targets: a fleet's last reported position, a power station,
  anything the flight plan does not already pass through.

  They are kept **out of the route**, so they cannot collide with the flight plan the
  mission generated. The Hornet and the Viper get them numbered after the last route
  waypoint and on route sequence 2 -- SEQ1 is still the route. The A-10, whose navigation
  computer works differently, gets them on a flight plan of its own called EXTRA, leaving
  MSN untouched.

- **A window for what you are flying this turn**, opened with *Playable aircraft* on
  the top panel: each aircraft with its squadron and package, and the points saved to it, which
  can also be typed or pasted in by hand instead of clicked on the map. They also get a kneeboard page of their own.
  ([#343](https://github.com/juanjux/dcs-escalation/pull/343),
  [#354](https://github.com/juanjux/dcs-escalation/pull/354),
  [#360](https://github.com/juanjux/dcs-escalation/pull/360),
  [#364](https://github.com/juanjux/dcs-escalation/pull/364))

  <img src="https://raw.githubusercontent.com/juanjux/dcs-escalation/juanjux/screenshots/playable-aircraft.png" width="760">

## IADS

The IADS is Retribution's: sites link up as the campaign's IADS layout describes, or
by range when it has none, and the Skynet plugin runs them in the mission.

- **Radar, missile battery and jamming sites are interchangeable.** You can buy any of
  these in the place of others. They still have distinct icons.

## Kneeboards
- **Friendly-packages list** plus a **package-targets map** page.
  ([#11](https://github.com/juanjux/dcs-escalation/pull/11))
- **DEAD/SEAD target page** — one waypoint per target with an STPT column.
  ([#18](https://github.com/juanjux/dcs-escalation/pull/18))
- **COMM2 presets** mirrored from COMM1 on twin-radio aircraft (plus an
  F/A-18-family COMM1/COMM2 fix) and clearer auto-assigned **TACAN** codes.
  Automatic presets use one channel per frequency on each radio, even when
  several support flights or airfields share that frequency.
  ([#12](https://github.com/juanjux/dcs-escalation/pull/12),
  [#20](https://github.com/juanjux/dcs-escalation/pull/20))
- The **Support Info** page spans several pages when a package has many flights, instead
  of silently pushing the AEW&C, tanker and JTAC tables off the bottom of one.
  ([#69](https://github.com/juanjux/dcs-escalation/pull/69))


## Missions, AI & tasking
- **A flight can arrive lined up with the runway.** The route ends at the airfield,
  which is a point and not a direction, so the last leg arrives on whatever heading the
  one before it left. An optional ALIGN waypoint goes on the approach course of the
  **preferred** runway -- the one the campaign selects from the wind and available
  approach aids, also shown in the kneeboard -- a settable distance out and at the
  height a three-degree slope puts it. With zero surface wind, the stored wind
  direction is ignored. DCS ATC selects independently and can assign another runway.
  On by default, under Mission Generator.

  Carriers get one on their base recovery course, at the position the ship will have
  reached by the time the flight lands: fifty miles astern by default, which is where a
  Case III approach starts. DCS exposes a runway's heading but no coordinates, so at a
  field with more than one runway the course is correct but the waypoint can be
  laterally offset. In calm air the ILS runway is preferred, which is usually the one
  the field's reference point sits on.

  The hold point works the same way at the departure end, under its own setting: the
  flight climbs out along the runway it took off from, or a carrier's recovery course,
  instead of turning straight for the target. How far out it sits is settable too.

## Campaigns
- **Syria — Invasion of the Canary Islands 2030, new campaign**, with the **Spain 2030** and
  **Morocco 2030** factions. A rework of NoGoodNews' original: both sides fly what they
  are expected to field by 2030 (so it required the Eurofighter and F35 mods, which this fork also adds support for), and both navies are built from real hulls with pinned compositions. Air defenses are about a third lighter than the original, the IADS is fully wired, and every base on a front has a motor pool holding its undeployed armor as a bombable target and Morocco has been made stronger to better balance the campaign.
  ([#98](https://github.com/juanjux/dcs-escalation/pull/98))
  
- **GPS jamming** is available in modern campaigns under **Mission Generator → GPS Jamming**.
  ([#183](https://github.com/juanjux/dcs-escalation/pull/183))

## Modding & data
- **F-15EX Eagle II, F-15C EG (Golden Eagle) and Eurofighter Typhoon** mod aircraft.
  F-15EX v3.0 includes the EX, EX with CFTs and IA variants as air-to-air fighters only; install the mod's generated external models and hooks separately.
  ([#31](https://github.com/juanjux/dcs-escalation/pull/31),
  [#32](https://github.com/juanjux/dcs-escalation/pull/32),
  [#33](https://github.com/juanjux/dcs-escalation/pull/33))
  
- **High Digit SAMs Ultimate Compilation, as a second selectable build.** The two builds
  cannot both be installed, so the New Game wizard offers them as mutually exclusive
  choices and a faction only sees the presets its chosen build ships. Campaign authors
  no longer need to define links for new sites: topology is built automatically.
  (branch [`juanjux/hds_2_1_0_and_ultimate`](https://github.com/juanjux/dcs-escalation/tree/juanjux/hds_2_1_0_and_ultimate),
  upstream [#956](https://github.com/dcs-retribution/dcs-retribution/pull/956))

## Taken and adapted From the 414Ret fork

These are adapted from the [**414Ret** fork](https://github.com/bradyccox/414Ret)
(414th Joint Fighter Group), with thanks to its authors — 414Ret bundles many
more features; listed here are the ones incorporated into this fork, each
crediting the original 414Ret author (the recent additions land via attributed
PRs on `juanjux-dev`, so any can be reverted cleanly).

414Ret moves fast, so its feature list is re-reviewed periodically and only a
part of it is taken: every feature carried here is one more thing to reconcile
on each upstream sync, so the bar is "clearly worth the maintenance", not
"interesting". The last review covered the 1087 commits between 2026-06-23 and
2026-08-22. Ports are cherry-picked with the original author preserved —
`git log --author=bradyccox` is the authoritative list of what has been taken,
and it is longer than this section.

- **Mission Impact debrief summary** — bases captured/lost, runway damage and a
  both-sides loss overview above the casualty tables.
  
- **AI routes around the ground battle** — the active front line becomes a
  navmesh routing hazard, so transit flights detour around it.
  
- **Frontline units spread along the line** instead of stacking laterally.

- **Escorts can defend themselves before the JOIN point** — an escort was generated at an
  ROE that only permits engaging *designated* targets, and the task that designates them
  attaches at JOIN. Escorts now spawn able to return fire and escalate at JOIN.  
  
- **Coastal batteries can engage ships** — land-based anti-ship sites fire on their own at
  hulls in range, the way fleets do. Off by default (a mod battery firing anti-ship
  missiles has crashed DCS).
  
- **DEAD reachability gate** — the planner no longer marks a SAM "cleared" when the
  assigned flight cannot actually reach it.
  ([#37](https://github.com/juanjux/dcs-escalation/pull/37), porting 414Ret #83)
  
- **Weapons coverage refresh** — more modern PGMs and air-to-air missiles across
  factions, without the era date-gating (our introduction years are kept).
  ([#35](https://github.com/juanjux/dcs-escalation/pull/35), porting 414Ret #82) 
  
- **Two guidance radars per SAM site** — every layout fielded exactly one engagement
  radar, so a single anti-radiation missile was a functional site kill. The Track Radar
  slot doubles across the generic layouts, SA-2, SA-3, SA-5, S-300, HQ-22, S-350, the
  mixed SA-2/SA-3 site, the reinforced SA-6, NASAMS-3 and Sky Sabre, with the second
  position 45-121 m from the first. (porting 414Ret #582)
  
- **More SAM site layouts, tighter EWR radar pool** — dedicated battery layouts
  instead of every site reusing the same handful of shapes.
  
- **Bulk flight altitude** — "apply to all" for en-route waypoint altitude, and the
  per-waypoint arrows step 1000 ft instead of 1 ft. (porting 414Ret #805)

- **Ship groups generate as task groups** — a group was N copies of one hull, so a carrier
  screen was four identical destroyers. A slot now takes one type per position, drawn from
  the lead's own class family and capped at three types. Naval layouts only; the buy menu
  still gives exactly the hull that was picked.
  ([#104](https://github.com/juanjux/dcs-escalation/pull/104), porting 414Ret #764)
  
- **Every generated mission is archived** to
  `Missions/Retribution Archive/<campaign>_turn<NN>_<timestamp>.miz`, self-pruning, with
  the fixed output path unchanged. Each turn used to overwrite the mission just flown.
  ([#103](https://github.com/juanjux/dcs-escalation/pull/103), porting 414Ret #615)
  
- **GPS jamming** — a JDAM, JSOW, JASSM or SLAM-ER released against a target inside an
  enemy jamming bubble lands off the aimpoint, further off the deeper in. Laser, TV and
  anti-radiation weapons are unaffected, and killing the jammer restores accuracy on the
  next weapon in the same mission. The jammer is an ordinary bombable ground unit and is
  not a SEAD target. Off by default.
  ([#109](https://github.com/juanjux/dcs-escalation/pull/109), porting 414Ret #778)
  
- **Finite anti-ship magazines, and a staggered weapons release** — a warship group
  carries a campaign stock of anti-ship missiles that never rearms, and a group that runs
  dry drops to return-fire. Optionally, ships spawn on return-fire and are released to
  weapons-free one group at a time. Enemy attacks release the target and nearby friendly
  groups in one hop. A configurable six-missile limit applies per group per mission;
  under attack, a group may exceed it and fire one extra salvo past an empty magazine.
  ([#106](https://github.com/juanjux/dcs-escalation/pull/106), porting 414Ret #766)
  
- **The AI buys its better ground units more often** — the ground buy rolled uniformly
  over everything affordable of the right class. The roll is weighted by price; a
  weighting, not a maximum, so the cheap end still appears.
  ([#105](https://github.com/juanjux/dcs-escalation/pull/105), porting the
  capability-weighted half of 414Ret #68)

- **Tanker, AEW&C and CAP orbits on the F10 map** — each blue tanker and AEW&C
  racetrack is drawn with its callsign, type, frequency and TACAN, as wide as the AI
  actually flies it, and each CAP station once as a thinner racetrack.
  ([#414](https://github.com/juanjux/dcs-escalation/pull/414), porting RetLab #442,
  #678 and #1032)

- **More in the player aircraft's data cartridge:**
  - the Hornet family's TACAN station list and ingress-to-split attack corridor,
    plus CAS/SEAD work areas on the Viper's HSD, when the flight plan defines one
    (adapted from [Retribution #966](https://github.com/dcs-retribution/dcs-retribution/pull/966));
  - the Hornet family's recovery-base TACAN, ICLS and Link4/ACLS, when available;
    each flight uses its arrival base, normally also its departure base. This uses
    carrier ICLS, not terrestrial ILS, and leaves unsupported cartridges unchanged;
  - every front joined into one line, the only one the Hornet's SA page shows
    ([#415](https://github.com/juanjux/dcs-escalation/pull/415), porting RetLab #1008);
  - a box round each tanker the aircraft can refuel from, nearest its target first
    ([#416](https://github.com/juanjux/dcs-escalation/pull/416), porting RetLab #1008
    and #1015);
  - optionally, the Viper's MAN 1 as flares only and MAN 6 as chaff only, both on the
    stick ([#417](https://github.com/juanjux/dcs-escalation/pull/417), porting RetLab
    #1008);
  - the Viper's ROE tab filled from the campaign: a family only one side flies is that
    side's ([#418](https://github.com/juanjux/dcs-escalation/pull/418), porting RetLab
    #992);
  - a cartridge for the Apache: the front line on its TSD and the enemy air defence as
    target points under the TSD's own symbols, its route left as the mission gives it
    ([#419](https://github.com/juanjux/dcs-escalation/pull/419), porting RetLab #992).

## Removed from upstream

- **Live Pilots, the reworked IADS and Realistic CAS with its AI AFAC missions.** The
  fork keeps Retribution's pilot levelling, IADS and Skynet plugin, campaign files and
  JTACs instead. Saves that used them still load: Live Pilots is switched off and
  AFAC flights are no longer planned.

- **Anubis' C-130J-30 Super Hercules mod**, unsupported here and by its own authors. It
  was the only aircraft that could drop paratroopers, and it did it as a carpet-bombing
  task releasing the mod's own thirty-soldier store — something the stock C-130J-30 does
  not carry. Saves, factions and campaigns that used it read the stock C-130J-30 instead.

- **Fast forward.** It never worked well enough to be worth the machinery. Take Off hands
  DCS the mission at the time it was planned for.  
  ([#176](https://github.com/juanjux/dcs-escalation/pull/176))
  
- **Four obsolete or duplicated plugins removed.** EWRS is the 2016 script BigEye EWR was rewritten from; Mbot's Call
  Artillery only answered a player flying Armed Recon. Carsten's Arty Spotter has since
  been removed as well. The C-130 cargo script is for a mod their authors don't support anymore; and the EW
  Jammer script cannot model jamming honestly without engine support.
  ([#175](https://github.com/juanjux/dcs-escalation/pull/175))
  
- **DCS: Pretense support.** A one-way export into a second, parallel game that never
  comes back to the Escalation campaign — ~5,400 lines of Python plus 590 KB of
  third-party Lua, carried through every upstream sync, for a project that is no longer
  maintained on either side. Gone with it: `game/pretense/`, the plugin resources, the
  toolbar actions, the settings page, `FlightType.PRETENSE_CARGO` and the four `*_full`
  campaigns tuned for it.

---

For installation and general usage, see the upstream
[DCS Escalation](https://github.com/dcs-retribution/dcs-retribution) documentation.
