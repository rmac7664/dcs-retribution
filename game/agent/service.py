"""Service layer for the OPFOR-AI feature — the single source of truth.

Both transports (REST routers in ``game/server/retributionai/`` and the MCP tools in
``game/mcp/``) call these functions, so all behaviour lives here and never drifts
between transports. Functions resolve the live game lazily via ``GameContext`` so the
module stays importable without a running server (and without Qt).
"""

from __future__ import annotations

import functools
import inspect
import re
from pathlib import Path
from typing import Any, Callable, TYPE_CHECKING

from game.agent import views

if TYPE_CHECKING:
    from game import Game
    from game.agent import schemas


#: The side served when a call carries no token (in-process calls and tests).
OPFOR_SIDE = "red"


class SideNotAllowedError(PermissionError):
    """Raised when a client asks for a side it does not command."""


def commander_only(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Serve only the side the caller's token commands.

    Applied to every service function that takes ``side``. A blank ``side`` means the
    caller's own side; any other side is refused. Each AI reads its own side's picture,
    including what that side has detected of the enemy, and must never be served the
    other side's view: for the side a human plays, that is the human's private side of
    the board, and unlike every other asymmetry he has no way to tell it is being read.

    The guard lives here, not in the routers, so the REST and MCP transports cannot
    diverge on it: a rule enforced in one transport and forgotten in the other is not
    a rule.
    """
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        from game.agent import commander

        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        own = commander.current_side()
        side = str(bound.arguments.get("side") or own).lower()
        if side != own:
            raise SideNotAllowedError(
                f"this connection commands {own} only; {side!r} is the other side's "
                f"own view and is not readable through it"
            )
        bound.arguments["side"] = own
        return fn(*bound.args, **bound.kwargs)

    return wrapper


#: The old names, kept for code written against them.
opfor_only = commander_only


def _require_game() -> Game:
    # Lazy import keeps game/agent importable without the server/Qt stack.
    from game.server import GameContext

    return GameContext.require()


def _order_succeeded(result: Any) -> bool:
    if isinstance(result, list):
        return any(_order_succeeded(item) for item in result)
    if isinstance(result, dict):
        return bool(result.get("ok", not result.get("error")))
    return bool(getattr(result, "ok", False))


def commander_order(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Record successful orders separately from the presence of planned flights."""

    @commander_only
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        game = _require_game()
        result = fn(*args, **kwargs)
        if _order_succeeded(result):
            from game.agent import commander

            commander.record_orders(game, commander.current_side())
        return result

    return wrapper


#: The old name, kept for code written against it.
opfor_order = commander_order


@commander_only
def turn_context(side: str = "") -> views.TurnContextView:
    """Operational picture for ``side`` (red/blue) from the live game."""
    return views.build_turn_context(_require_game(), side)


def settings() -> views.SettingsView:
    """Campaign settings the planner reads (aggressiveness, fog, mission window)."""
    return views.build_settings(_require_game())


@commander_only
def map_image(side: str = "", bbox: str | None = None) -> bytes:
    """PNG strategic map for ``side``, drawn from the same intel as turn_context
    (plus this side's own SAM umbrellas, which the text context omits)."""
    from game.agent import mapimage

    game = _require_game()
    return mapimage.render(
        views.build_turn_context(game, side),
        bbox,
        own_sams=views.build_own_sams(game, side),
    )


@commander_only
def my_ground_objects(side: str = "") -> list[views.TargetView]:
    """``side``'s own ground objects and their ids -- what ground/options needs."""
    return views.build_own_ground_objects(_require_game(), side)


@commander_only
def iads(side: str = "") -> views.IadsView:
    """The enemy IADS as a graph: participating sites and what feeds each one."""
    return views.build_iads(_require_game(), side)


@commander_only
def aircraft_pylons(side: str = "", squadron_id: str = "") -> dict:
    """Every weapon each pylon of a squadron's airframe accepts, so the LLM can build a
    valid custom payload. Lists ALL loadable weapons (matches what /payload/validate
    accepts and what named loadouts can carry — NOT filtered by campaign availability).
    ``pylons``: pylon number -> [clsids it accepts]; ``weapons``: clsid -> name (deduped).
    """
    from game.agent import planner
    from game.data.weapons import Pylon

    game = _require_game()
    squadron = planner._resolve_squadron(game, side, squadron_id)
    aircraft = squadron.aircraft
    pylons: dict[int, list[str]] = {}
    weapons: dict[str, str] = {}
    for pylon in Pylon.iter_pylons(aircraft):
        clsids = []
        for weapon in sorted(pylon.allowed, key=lambda w: w.name):
            clsids.append(weapon.clsid)
            weapons[weapon.clsid] = weapon.name
        if clsids:
            pylons[pylon.number] = clsids
    return {"aircraft": aircraft.display_name, "pylons": pylons, "weapons": weapons}


@commander_only
def aircraft_loadouts(side: str = "", squadron_id: str = "") -> dict:
    """Named ready-made loadouts for a squadron's airframe — pick one by name in a
    FlightSpec, or build a custom payload from ``aircraft_pylons``."""
    from game.agent import planner
    from game.ato.loadouts import Loadout

    game = _require_game()
    squadron = planner._resolve_squadron(game, side, squadron_id)
    aircraft = squadron.aircraft
    names = sorted({loadout.name for loadout in Loadout.iter_for_aircraft(aircraft)})
    return {"aircraft": aircraft.display_name, "loadouts": names}


@commander_only
def validate_payload(
    side: str = "", squadron_id: str = "", payload: dict | None = None
) -> dict:
    """Check a proposed ``{pylon: clsid}`` payload against a squadron's airframe: is each
    weapon real and accepted on that pylon? Returns ``{ok, aircraft, errors:{pylon: msg}}``
    (errors omitted when valid)."""
    from game.agent import planner
    from game.data.weapons import Pylon, Weapon

    game = _require_game()
    squadron = planner._resolve_squadron(game, side, squadron_id)
    aircraft = squadron.aircraft
    pylons = {pylon.number: pylon for pylon in Pylon.iter_pylons(aircraft)}
    errors: dict[int, str] = {}
    for raw_num, clsid in (payload or {}).items():
        num = int(raw_num)
        weapon = Weapon.with_clsid(clsid)
        if weapon is None:
            errors[num] = f"unknown weapon clsid {clsid!r}"
        elif num not in pylons:
            errors[num] = f"airframe has no pylon {num}"
        elif not pylons[num].can_equip(weapon):
            errors[num] = f"pylon {num} does not accept {weapon.name}"
    return {
        "ok": not errors,
        "aircraft": aircraft.display_name,
        "errors": errors or None,
    }


@commander_only
def get_packages(side: str = "") -> list[views.PackageView]:
    """Current ATO for ``side`` — packages and their flights (with stable ids)."""
    return views.build_packages(_require_game(), side)


@commander_only
def validate_plan(side: str = ""):
    """Health-check the committed plan: per-package TOT vs the mission window + any
    uncrewed flights (no changes made)."""
    from game.agent import planner

    return planner.validate_plan(_require_game(), side)


def capabilities() -> dict:
    """A small machine-readable manifest of what this OPFOR-AI API offers (so a client
    can discover the endpoints without guessing). Full prose is in /howtoplay."""
    return {
        "name": "DCS Escalation AI commander",
        "side": _own_side(),
        "docs": "GET /retribution-ai/start and /howtoplay (full briefing)",
        "reads": [
            "turn_context",
            "settings",
            "packages",
            "map/image (rendered PNG strategic map — both sides' SAM/naval umbrellas)",
            "iads (enemy IADS graph: each site's role and what feeds it)",
            "aircraft/pylons (weapons each pylon accepts, to build a custom payload)",
            "aircraft/loadouts (named ready-made loadouts for an airframe)",
            "waypoints/{flight_id} (a flight's waypoints, to adjust its route)",
            "squadrons/{squadron_id}/pilots (rank, experience, skill, wounds, who is"
            " already flying, and who gets on with whom)",
            "flights/{flight_id}/crew (who is in each seat, which pilots are free, and"
            " how well the crew flies together)",
            "ground/mine (YOUR OWN ground objects with their ids -- turn_context.targets is the enemy's, so this is the only place to get an id to rebuild/upgrade one of yours)",
            "ground/options/{tgo_id} (what a SAM/EWR/armor/ship site can be rebuilt into + costs)",
            "ground/movement/options (own armor/SAM unit IDs and mobility, available base stock and destinations)",
            "ground/movement (own persistent reserve movements, progress and pause reasons)",
            "missiles (own land-attack launchers, engagement envelopes and assigned targets)",
            "validate",
            "prev_turns",
            "turn_status",
            "stored_context",
            "human_notes",
            "high_command (YOUR High Command: the requests it has given you, with what"
            " each asks, turns left and prize; your tickets, effects, loans and history)",
        ],
        "writes": [
            "packages (create; each flight may set squadron_id + loadout; package may set tot_minutes)",
            "packages/evaluate (dry-run a package's TOT, no commit)",
            "payload/validate (check a {pylon: clsid} loadout is valid for an airframe)",
            "waypoints/edit (move/adjust a flight waypoint — never deletes)",
            "flights/crew (put a named pilot in a seat, or empty it)",
            "pilots/leave (answer a pilot listed in turn_context.leave_requests)",
            "pilots/leave/set (rest a pilot who never asked, or call one back early)",
            "flights/loadout (re-arm a flight that already exists — ferries launch empty)",
            "flights/tot_offset (shift ONE flight's TOT off its package's — negative puts escorts over the target ahead of the strikers)",
            "packages/{index} (delete)",
            "packages/{index}/tot (set/clear a committed package's TOT — stagger multi-axis strikes)",
            "buy/aircraft",
            "sell/aircraft",
            "buy/ground",
            "ground/rebuild (replace/upgrade a SAM/EWR/armor/ship site: pick force-group + layout, override unit type/count; refunds the old group)",
            "stances",
            "squadron/relocate",
            "ground/transfer",
            "ground/movement/preview (validate an armor move, whole mobile SAM relocation or base-stock GPS deployment; returns a confirmation token)",
            "ground/movement/dispatch (confirm the preview; Ground Movement and Motor Pool required)",
            "ground/movement/stop (stop own reserve movement at its saved position; no refund or teleport)",
            "ground/towing-trucks (buy faction tractors for armor groups or mobile SAMs; options and total cap are in ground/movement/options with source_kind=armor or sam)",
            "missiles/preview and missiles/target (validate and assign a persistent enemy objective or GPS aimpoint)",
            "missiles/{source_id}/target (delete: cancel an own missile assignment)",
            "naval/move (reposition one of your ship groups or carriers, <=80nm over water)",
            "repair (pay to repair a damaged SAM/EWR unit, building, or runway)",
            "repair/cancel (cancel_building_repair: cancel pending building work and refund payments)",
            "ai/status",
            "high_command/ticket_choices (the next pick a ticket asks for, or what it"
            " gives once every pick is made)",
            "high_command/spend (spend a ticket on the picks made)",
        ],
    }


@commander_only
def high_command(side: str, history: int = 20) -> dict:
    """The side's High Command: requests, tickets, effects, loans and history."""
    from game.agent import highcommand

    return highcommand.high_command(_require_game(), side, history)


@commander_only
def ticket_choices(side: str, ticket: int, picked: list[str]) -> dict:
    """The next pick a ticket asks for, or what it gives once all are made."""
    from game.agent import highcommand

    return highcommand.ticket_choices(_require_game(), side, ticket, picked)


@commander_order
def spend_ticket(side: str, ticket: int, picked: list[str]):
    """Spend a ticket on the picks made."""
    from game.agent import highcommand

    return highcommand.spend_ticket(_require_game(), side, ticket, picked)


@commander_order
def create_packages(side, specs):
    """Plan packages from the LLM's specs (reusing the engine). Lazy-imports the
    write path so the read service stays light."""
    from game.agent import planner

    return planner.create_packages(_require_game(), side, specs)


@commander_only
def evaluate_package(side, spec):
    """Dry-run a single package (plan + TOT + window fit) without committing it."""
    from game.agent import planner

    return planner.evaluate_package(_require_game(), side, spec)


@commander_order
def set_package_shared_route(side, index, single_route_for_all_flights):
    from game.agent import planner

    return planner.set_package_shared_route(
        _require_game(), side, index, single_route_for_all_flights
    )


@commander_order
def edit_waypoint(side, flight_id, waypoint_idx, lat=None, lng=None, alt_m=None):
    """Move/adjust a flight waypoint (position and/or altitude). Never deletes."""
    from game.agent import planner

    return planner.edit_waypoint(
        _require_game(), side, flight_id, waypoint_idx, lat, lng, alt_m
    )


@commander_only
def squadron_pilots(side: str, squadron_id: str) -> dict:
    """A squadron's roster: rank, experience, skill, and who is already flying."""
    from game.agent import planner

    return planner.squadron_pilots(_require_game(), side, squadron_id)


@commander_only
def pilot_record(side: str, squadron_id: str, pilot_name: str) -> dict:
    """Everything the campaign remembers about one pilot."""
    from game.agent import planner

    return planner.pilot_record(_require_game(), side, squadron_id, pilot_name)


@commander_only
def flight_crew(side: str, flight_id: str) -> dict:
    """Who is in each seat of a flight, and which pilots are still free."""
    from game.agent import planner

    return planner.flight_crew(_require_game(), side, flight_id)


@commander_order
def answer_leave_request(
    side: str, squadron_id: str, pilot_name: str, grant: bool, turns: int = 0
):
    """Say yes or no to a pilot who asked for leave."""
    from game.agent import planner

    return planner.answer_leave_request(
        _require_game(), side, squadron_id, pilot_name, grant, turns
    )


@commander_order
def set_pilot_leave(
    side: str,
    squadron_id: str,
    pilot_name: str,
    on_leave: bool = True,
    turns: int = 0,
):
    """Rest a pilot who never asked, or call one back early."""
    from game.agent import planner

    return planner.set_pilot_leave(
        _require_game(), side, squadron_id, pilot_name, on_leave, turns
    )


@commander_order
def set_flight_crew(side: str, flight_id: str, seat: int, pilot_name):
    """Put a named pilot in a seat, or empty it."""
    from game.agent import planner

    return planner.set_flight_crew(_require_game(), side, flight_id, seat, pilot_name)


@commander_order
def set_flight_loadout(side, flight_id, loadout):
    """Re-arm an existing flight (named loadout or {pylon: clsid})."""
    from game.agent import planner

    return planner.set_flight_loadout(_require_game(), side, flight_id, loadout)


@commander_only
def get_waypoints(side: str = "", flight_id: str = "") -> dict:
    """A flight's waypoints so the LLM can adjust its route with /waypoints/edit. Returns
    ``{flight_id, waypoints:[{idx, type, pos:[lat,lng], name?, alt_m?}]}``. Waypoint 0 is
    takeoff (immovable); waypoints can never be deleted."""
    from dcs.mapping import Point as DcsPoint

    from game.agent import planner

    game = _require_game()
    # Scoped to the commanded side: db.flights is global, so an id alone would reach
    # the human player's flights and expose the route they are about to fly.
    flight = planner.flight_for_side(game, side, flight_id)
    if flight is None:
        raise ValueError(f"no flight with id {flight_id!r}")
    terrain = game.theater.terrain

    def to_ll(pos) -> list[float]:
        latlng = DcsPoint(pos.x, pos.y, terrain).latlng()
        return [round(latlng.lat, 5), round(latlng.lng, 5)]

    waypoints: list[dict] = [
        {"idx": 0, "type": "TAKEOFF", "pos": to_ll(flight.departure.position)}
    ]
    for index, waypoint in enumerate(flight.flight_plan.waypoints, 1):
        entry: dict = {
            "idx": index,
            "type": waypoint.waypoint_type.name,
            "pos": to_ll(waypoint.position),
        }
        if waypoint.name:
            entry["name"] = waypoint.name
        alt = getattr(waypoint, "alt", None)
        if alt is not None:
            entry["alt_m"] = round(alt.meters)
        waypoints.append(entry)
    return {"flight_id": str(flight_id), "waypoints": waypoints}


@commander_order
def delete_package(side, index):
    from game.agent import planner

    return planner.delete_package(_require_game(), side, index)


@commander_order
def set_package_tot(side, index, tot_minutes):
    """Set/clear a committed package's Time-On-Target (minutes into the mission; None = ASAP)."""
    from game.agent import planner

    return planner.set_package_tot(_require_game(), side, index, tot_minutes)


@commander_order
def clear_packages(side):
    from game.agent import planner

    return planner.clear_packages(_require_game(), side)


@commander_order
def buy_aircraft(side, squadron_id, quantity=1):
    from game.agent import planner

    return planner.buy_aircraft(_require_game(), side, squadron_id, quantity)


@commander_order
def sell_aircraft(side, squadron_id, quantity=1):
    from game.agent import planner

    return planner.sell_aircraft(_require_game(), side, squadron_id, quantity)


@commander_order
def buy_ground(side, cp_id, unit_name, quantity=1):
    from game.agent import planner

    return planner.buy_ground(_require_game(), side, cp_id, unit_name, quantity)


@commander_order
def set_stance(side, friendly_cp_id, enemy_cp_id, stance):
    from game.agent import planner

    return planner.set_stance(
        _require_game(), side, friendly_cp_id, enemy_cp_id, stance
    )


@commander_order
def move_ship(side, ship_id, lat=None, lng=None):
    from game.agent import planner

    return planner.move_ship(_require_game(), side, ship_id, lat, lng)


@commander_order
def repair(side, asset_id, quantity=None, unit_ids=None):
    from game.agent import planner

    return planner.repair(_require_game(), side, asset_id, quantity, unit_ids)


@commander_order
def cancel_building_repair(side, asset_id, unit_ids=None):
    from game.agent import planner

    return planner.cancel_building_repair(_require_game(), side, asset_id, unit_ids)


@commander_order
def relocate_squadron(side, squadron_id, dest_cp_id, confirm_damaged_sale=False):
    from game.agent import planner

    return planner.relocate_squadron(
        _require_game(), side, squadron_id, dest_cp_id, confirm_damaged_sale
    )


@commander_only
def workshops(side: str = "") -> list[dict]:
    """Own workshops only: numerical health, queue, forecast and mechanic capacity."""
    from game.aircraftmaintenance import workshop_view

    game = _require_game()
    player = views.player_for_side(side)
    return [
        workshop_view(game, base)
        for base in game.theater.controlpoints
        if base.captured == player
    ]


@commander_order
def hire_aircraft_mechanic(side: str, cp_id: str):
    from game.agent import planner, schemas
    from game.aircraftmaintenance import hire_mechanic

    game = _require_game()
    try:
        base = planner._resolve_cp(game, cp_id)
        if base.captured != views.player_for_side(side):
            raise ValueError("The workshop must be at your own base")
        hire_mechanic(game, base)
        return schemas.OpResult(ok=True, detail=f"One mechanic hired at {base.name}")
    except (ValueError, KeyError) as exc:
        return schemas.OpResult(ok=False, error=str(exc))


@commander_order
def sell_damaged_aircraft(side: str, squadron_id: str, repair_id: str):
    from game.agent import planner, schemas
    from game.aircraftmaintenance import sell_damaged

    game = _require_game()
    try:
        squadron = planner._resolve_squadron(game, side, squadron_id)
        value = sell_damaged(game, squadron, repair_id)
        return schemas.OpResult(
            ok=True, detail=f"Damaged aircraft sold for ${value:.3f}M"
        )
    except (ValueError, KeyError) as exc:
        return schemas.OpResult(ok=False, error=str(exc))


@commander_only
def relocation_workshop_quote(side: str, squadron_id: str) -> dict:
    from game.agent import planner
    from game.aircraftmaintenance import repairs, sale_value
    from game.highcommand.loans import LOAN_TRADE_ERROR, loan_for

    game = _require_game()
    squadron = planner._resolve_squadron(game, side, squadron_id)
    count = len(repairs(squadron))
    loaned = loan_for(squadron) is not None
    blocked = count > 0 and loaned
    return {
        "squadron_id": str(squadron.id),
        "damaged_to_sell": count,
        "operational_aircraft": squadron.owned_aircraft - count,
        "sale_price_m": 0 if blocked else count * sale_value(game, squadron),
        "requires_confirmation": count > 0 and not blocked,
        "can_sell_damaged": not loaned,
        "blocked_reason": LOAN_TRADE_ERROR if blocked else None,
    }


@commander_order
def transfer_ground(
    side, origin_cp_id, dest_cp_id, unit_name, quantity=1, by_air=False
):
    from game.agent import planner

    return planner.transfer_ground(
        _require_game(), side, origin_cp_id, dest_cp_id, unit_name, quantity, by_air
    )


@commander_only
def ground_object_options(side, tgo_id):
    from game.agent import views

    return views.build_ground_object_options(_require_game(), side, tgo_id)


def _movement_call(action: Callable[..., Any]) -> Any:
    """Serialize movement reads and writes with the live Qt campaign."""
    from game.server import GameContext

    game = _require_game()
    commands = GameContext.get_model().ground_movement_commands
    return commands.run(lambda: commands.inspect(game, lambda: action(game, commands)))


def _missile_intel(game: Game, side: str) -> set[str]:
    return {target.id for target in views.build_targets(game, side)}


@commander_only
def missile_options(side: str, source_id: str) -> dict:
    from uuid import UUID
    from game import missiletargets

    owner = views.player_for_side(side)
    return _movement_call(
        lambda game, _: missiletargets.options(
            game, UUID(source_id), owner, _missile_intel(game, side)
        )
    )


@commander_only
def missile_launchers(side: str = "") -> list[dict]:
    from game import missiletargets

    owner = views.player_for_side(side)

    def read(game: Game, _: Any) -> list[dict]:
        known = _missile_intel(game, side)
        result = []
        for cp in game.theater.controlpoints:
            if not cp.is_friendly(owner):
                continue
            for source in cp.ground_objects:
                if not missiletargets.stored(source) and (
                    source.is_dead or not missiletargets.launchers(game, source)
                ):
                    continue
                item = missiletargets.options(game, source.id, owner, known)
                item.pop("targets", None)
                result.append(item)
        return result

    return _movement_call(read)


@commander_only
def preview_missile_target(side: str, request: schemas.MissileTargetRequest) -> dict:
    from game import missiletargets

    owner = views.player_for_side(side)
    data = request.model_dump(exclude={"side", "confirm_empty"})
    return _movement_call(
        lambda game, _: missiletargets.preview(
            game, owner=owner, allowed=_missile_intel(game, side), **data
        )[1]
    )


@commander_order
def assign_missile_target(side: str, request: schemas.MissileTargetRequest) -> dict:
    from qt_ui.missiletargets import apply

    owner = views.player_for_side(side)
    data = request.model_dump(exclude={"side", "source_id"})
    return _movement_call(
        lambda game, commands: apply(
            game,
            commands,
            request.source_id,
            owner,
            {**data, "allowed": _missile_intel(game, side)},
        )
    )


@commander_order
def clear_missile_target(side: str, source_id: str) -> dict:
    from uuid import UUID
    from qt_ui.missiletargets import apply

    owner = views.player_for_side(side)
    return _movement_call(
        lambda game, commands: apply(game, commands, UUID(source_id), owner, None)
    )


@commander_only
def ground_movement_options(
    side: str, source_id: str, source_kind: str = "armor"
) -> dict:
    from uuid import UUID
    from game.agent import groundmovement

    return _movement_call(
        lambda game, _: groundmovement.options(
            game, UUID(source_id), source_kind, views.player_for_side(side)
        )
    )


@commander_only
def preview_ground_movement(side: str, request: schemas.GroundMovementRequest) -> dict:
    from game.agent import groundmovement

    return _movement_call(
        lambda game, _: groundmovement.preview_view(
            game, request, views.player_for_side(side)
        )
    )


@commander_order
def dispatch_ground_movement(
    side: str, request: schemas.GroundMovementDispatchRequest
) -> dict:
    from game.agent import groundmovement

    return _movement_call(
        lambda game, commands: groundmovement.dispatch(
            game, commands, request, views.player_for_side(side)
        )
    )


@commander_only
def ground_movements(side: str = "") -> list[dict]:
    from game.agent import groundmovement

    owner = views.player_for_side(side)
    return _movement_call(
        lambda game, _: [
            row.model_dump(exclude_none=True)
            for row in groundmovement.orders(game, owner)
        ]
    )


@commander_order
def stop_ground_movement(side: str, order_id: str) -> dict:
    from uuid import UUID
    from game.agent import groundmovement

    return _movement_call(
        lambda game, commands: groundmovement.stop(
            game, commands, UUID(order_id), views.player_for_side(side)
        )
    )


@commander_order
def buy_sam_trucks(side: str, request: schemas.BuySamTrucksRequest) -> dict:
    from dataclasses import asdict
    from game.groundmovement.samtrucks import sam_truck_options

    owner = views.player_for_side(side)

    def execute(game, commands):
        commands.buy_sam_trucks(
            game, request.source_id, owner, request.unit_type, request.quantity
        )
        result = asdict(sam_truck_options(game, request.source_id, owner))
        result["source_id"] = str(request.source_id)
        return result

    return _movement_call(execute)


@commander_order
def set_flight_tot_offset(side, flight_id, minutes):
    """Shift one flight's TOT relative to its package's (negative = ahead)."""
    from game.agent import planner

    return planner.set_flight_tot_offset(_require_game(), side, flight_id, minutes)


@commander_order
def rebuild_ground_object(side, tgo_id, force_group, layout, groups=None):
    from game.agent import planner

    return planner.rebuild_ground_object(
        _require_game(), side, tgo_id, force_group, layout, groups
    )


# --- session / Take-Off gate ---


def note_ai_activity() -> None:
    """Mark AI activity so the toolbar robot lights up. Called by every transport on
    every API call (there is no manual on/off) — the robot reads active for a few
    seconds after each call, and Take Off is gated while active."""
    from game.agent.session import AI_SESSION

    AI_SESSION.touch()


def set_ai_status(text: str) -> dict:
    """Set the one-line status shown in the robot info window. Blue's is marked as
    blue's, since both AIs share the one robot."""
    from game.agent.session import AI_SESSION

    if _own_side() == "blue":
        text = f"BLUFOR · {text}"
    AI_SESSION.set_status(text)
    return AI_SESSION.snapshot()


def turn_status() -> dict:
    """AI-session snapshot plus the current turn number."""
    from game.agent.session import AI_SESSION

    snap = AI_SESSION.snapshot()
    try:
        from game.server import GameContext

        game = GameContext.get()
    except Exception:
        game = None
    snap["turn"] = game.turn if game is not None else None
    return snap


# --- memory (persisted in the save) ---


def _own_side() -> str:
    from game.agent import commander

    return commander.current_side()


def _notes() -> dict[str, str]:
    """The calling side's own notes: each AI keeps its own."""
    from game.agent import commander

    return commander.stored_context(_require_game(), _own_side())


def get_stored_context() -> dict:
    """The AI's saved per-campaign strategy notes (key -> value)."""
    return dict(_notes())


def put_stored_context(data: dict) -> dict:
    """Replace the whole stored_context with ``data``."""
    notes = _notes()
    notes.clear()
    notes.update({str(k): str(v) for k, v in dict(data).items()})
    return dict(notes)


def post_stored_context(data: dict) -> dict:
    """Merge ``data`` into stored_context (add/update keys)."""
    notes = _notes()
    notes.update({str(k): str(v) for k, v in dict(data).items()})
    return dict(notes)


def delete_stored_context(key: str) -> dict:
    """Remove one key from stored_context."""
    notes = _notes()
    notes.pop(key, None)
    return dict(notes)


def clear_stored_context() -> dict:
    """Empty the stored_context."""
    notes = _notes()
    notes.clear()
    return dict(notes)


def human_notes() -> dict:
    """The player's campaign notes — guidance the AI reads (read-only)."""
    return {"notes": getattr(_require_game(), "notes", "") or ""}


def prev_turns(n: int = 3) -> list:
    """Force totals over the last ``n`` turns (the attrition trend)."""
    return views.build_prev_turns(_require_game(), n)


# --- autonomous wiring / scripted fallback ---


def run_fallback_if_needed(side: str) -> dict:
    """Plan missing air missions only if ``side``'s AI has issued no orders this turn.

    The AI commander may not have been connected this turn, or may have stopped part
    way. Then the scripted commander plans the side's air tasking, so the side does
    not sit out the mission.
    """
    from game.agent import commander

    game = _require_game()
    if not commander.ai_enabled(game, side):
        return {"ran": False, "reason": f"{commander.name(side)} AI disabled"}
    coalition = game.blue if side == "blue" else game.red
    if coalition.ato.packages:
        return {
            "ran": False,
            "reason": "AI already planned",
            "packages": len(coalition.ato.packages),
        }
    if commander.orders_turn(game, side) == game.turn:
        return {"ran": False, "reason": "AI already issued orders this turn"}

    # Older saves have no order marker. Even then, an air-plan fallback must not
    # replace existing ground orders with the scripted commander's chosen stance.
    from game.theater.player import Player

    owner = Player.BLUE if side == "blue" else Player.RED
    stances = [(cp, dict(cp.stances)) for cp in game.theater.control_points_for(owner)]
    try:
        coalition.plan_missions(game.conditions.start_time)
    except Exception:
        # The fallback starts with an empty ATO. A failed planning pass can leave
        # packages whose flights are reserved but whose times are still unset.
        coalition.ato.clear()
        raise
    finally:
        for cp, previous in stances:
            cp.stances.clear()
            cp.stances.update(previous)
    commander.record_orders(game, side)
    return {"ran": True, "packages": len(coalition.ato.packages)}


def run_opfor_fallback_if_needed() -> dict:
    """The fallback for red: see run_fallback_if_needed."""
    return run_fallback_if_needed("red")


def run_blufor_fallback_if_needed() -> dict:
    """The fallback for blue: see run_fallback_if_needed."""
    return run_fallback_if_needed("blue")


def _server_base() -> str:
    from game.server.settings import ServerSettings

    s = ServerSettings.get()
    host = str(s.server_bind_address)
    # Show "localhost" for any loopback/any-interface bind instead of a raw address:
    # the default "::1" renders as "[::1]", which reads as broken and trips up clients
    # that assume IPv4. localhost resolves to whatever loopback the server is on.
    if host in ("::1", "::", "0.0.0.0", "127.0.0.1", ""):
        host_disp = "localhost"
    else:
        host_disp = f"[{host}]" if ":" in host else host
    return f"http://{host_disp}:{s.server_port}"


def connect_url(side: str = "red") -> str:
    """Ready-to-paste REST connect URL+token (GET /start) — for any HTTP/REST client or
    curl. The token commands ``side``."""
    from game.server.security import ApiKeyManager

    token = ApiKeyManager.current_key(side)
    return f"{_server_base()}/retribution-ai/start?token={token}"


def mcp_url(side: str = "red") -> str:
    """Ready-to-paste MCP connector URL+token (/mcp) — for any MCP-compatible client.
    The token commands ``side``."""
    from game.server.security import ApiKeyManager

    return f"{_server_base()}/mcp?token={ApiKeyManager.current_key(side)}"


_DOCS_DIR = Path(__file__).parent / "docs"
_LEADING_COMMENT = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)


def _render_doc(name: str, subs: dict[str, str]) -> str:
    text = (_DOCS_DIR / name).read_text(encoding="utf-8")
    text = _LEADING_COMMENT.sub("", text, count=1)  # drop the editorial header
    for key, value in subs.items():
        text = text.replace("{" + key + "}", value)
    return text


def _loaded_game() -> Game | None:
    try:
        from game.server import GameContext

        return GameContext.get()
    except Exception:
        return None


def _blue_preface() -> str:
    """The note that tells a BLUE commander how to read the red-written guides."""
    game = _loaded_game()
    subs = {"BLUE_FACTION_NOTE": "", "RED_FACTION_NOTE": ""}
    if game is not None:
        subs["BLUE_FACTION_NOTE"] = f" ({game.blue.faction.name})"
        subs["RED_FACTION_NOTE"] = f" ({game.red.faction.name})"
    return _render_doc("blufor.md", subs)


def _for_side(text: str) -> str:
    if _own_side() == "blue":
        return _blue_preface() + text
    return text


def start_doc(base_url: str) -> str:
    """The /start welcome doc, with {BASE_URL} filled in (read once per session)."""
    return _for_side(_render_doc("start.md", {"BASE_URL": base_url.rstrip("/")}))


def howtoplay_doc() -> str:
    """The commander's briefing; fills in the red faction when a game is loaded."""
    subs: dict[str, str] = {}
    game = _loaded_game()
    if game is not None:
        faction = game.red.faction
        subs["RED_FACTION"] = faction.name or "the RED faction"
        subs["RED_COUNTRY"] = faction.country.name
    return _for_side(_render_doc("howtoplay.md", subs))
