"""Which side an AI commander client commands.

An LLM can command RED (the OPFOR AI) and, when the BLUFOR AI option is on, BLUE as
well. Each side has its own token, and the token a client connects with decides the
side it commands: a client holding the red token can never read or order blue, and
the reverse. The REST and MCP transports set the side for each request from the token;
calls made in-process (tests, the scripted fallback) have no token and act for red.
"""

from __future__ import annotations

import contextlib
import secrets
from contextvars import ContextVar
from typing import Any, Iterator, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from game import Game

RED = "red"
BLUE = "blue"
SIDES = (RED, BLUE)

_current: ContextVar[Optional[str]] = ContextVar("ai_commander_side", default=None)


def current_side() -> str:
    """The side the client making this call commands (red without a token)."""
    return _current.get() or RED


def set_side(side: str) -> None:
    """Set the side for the rest of this request."""
    _current.set(side)


@contextlib.contextmanager
def acting_for(side: str) -> Iterator[None]:
    """Run a block as the given side's commander."""
    token = _current.set(side)
    try:
        yield
    finally:
        _current.reset(token)


def ai_enabled(game: Any, side: str) -> bool:
    """True when an LLM commands ``side`` in this campaign."""
    settings = getattr(game, "settings", None)
    if side == BLUE:
        return bool(getattr(settings, "blufor_ai_enabled", False))
    return bool(getattr(settings, "opfor_ai_enabled", False))


def token_for(game: Any, side: str) -> Optional[str]:
    """The side's token, kept in the save so the connect URL stays the same for the
    life of the campaign. None when the game has none (fakes in tests)."""
    if game is None:
        return None
    attr = "blufor_ai_token" if side == BLUE else "opfor_ai_token"
    token = getattr(game, attr, None)
    return str(token) if token else None


def _same(a: str, b: str) -> bool:
    return bool(b) and secrets.compare_digest(a.encode(), b.encode())


def side_for_token(game: Any, token: Optional[str], fallback: str) -> Optional[str]:
    """The side ``token`` commands, or None if it commands neither.

    ``fallback`` is the key accepted for red when no campaign is loaded. The blue
    token is only accepted while the BLUFOR AI option is on, so turning the option off
    locks a connected blue client out at once.
    """
    if not token:
        return None
    if game is None:
        return RED if _same(token, fallback) else None
    if _same(token, token_for(game, RED) or fallback):
        return RED
    if ai_enabled(game, BLUE) and _same(token, token_for(game, BLUE) or ""):
        return BLUE
    return None


def orders_turn(game: Game, side: str) -> Optional[int]:
    """The last turn this side's AI issued an order that succeeded."""
    attr = "blufor_ai_orders_turn" if side == BLUE else "opfor_ai_orders_turn"
    return getattr(game, attr, None)


def record_orders(game: Game, side: str) -> None:
    attr = "blufor_ai_orders_turn" if side == BLUE else "opfor_ai_orders_turn"
    setattr(game, attr, game.turn)


def stored_context(game: Game, side: str) -> dict[str, str]:
    """The side's own strategy notes. Each AI keeps its own, so neither reads the
    other's plans."""
    attr = "blufor_stored_context" if side == BLUE else "stored_context"
    notes = getattr(game, attr, None)
    if notes is None:
        notes = {}
        setattr(game, attr, notes)
    return notes


def name(side: str) -> str:
    return "BLUFOR" if side == BLUE else "OPFOR"
