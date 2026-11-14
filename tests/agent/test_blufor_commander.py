"""Two AI commanders, one per side: the token decides which side a client commands.

A client holding the red token must never read or order blue, and a client holding
the blue token must never read or order red. Both transports are covered, REST and
MCP, through the real application with its authentication.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from game.agent import commander, service, views
from game.server.dependencies import GameContext

RED_TOKEN = "red-token"
BLUE_TOKEN = "blue-token"


@pytest.fixture
def game(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    fake = SimpleNamespace(
        turn=4,
        settings=SimpleNamespace(opfor_ai_enabled=True, blufor_ai_enabled=True),
        opfor_ai_token=RED_TOKEN,
        blufor_ai_token=BLUE_TOKEN,
        stored_context={},
        blufor_stored_context={},
        opfor_ai_orders_turn=None,
        blufor_ai_orders_turn=None,
        blue=SimpleNamespace(faction=SimpleNamespace(name="USA 2005")),
        red=SimpleNamespace(
            faction=SimpleNamespace(
                name="Russia 2010", country=SimpleNamespace(name="Russia")
            )
        ),
    )
    monkeypatch.setattr(
        GameContext, "_game_model", SimpleNamespace(game=fake), raising=False
    )
    monkeypatch.setattr(service, "note_ai_activity", lambda: None)
    return fake


def _app() -> Any:
    """The AI routes and the MCP app, wired as game/server/app.py wires them. Built
    fresh for each test: an MCP session manager can only be started once."""
    import contextlib

    from fastapi import FastAPI

    from game.mcp.server import mcp
    from game.server import app as server_app
    from game.server.retributionai.routes import router
    from game.server.security import TokenAuthMiddleware

    mcp._session_manager = None
    mcp_app = mcp.streamable_http_app()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        async with mcp.session_manager.run():
            yield

    app = FastAPI(lifespan=lifespan)
    app.include_router(router)
    app.add_exception_handler(
        service.SideNotAllowedError,
        server_app._side_not_allowed,  # type: ignore[arg-type]
    )
    app.mount("/mcp", TokenAuthMiddleware(mcp_app))
    return app


@pytest.fixture
def client(game: SimpleNamespace) -> Iterator[TestClient]:
    with TestClient(_app()) as test_client:
        yield test_client


@pytest.fixture
def served_sides(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Records the side each package read was served for."""
    sides: list[str] = []

    def build_packages(_game: Any, side: str = "red") -> list[Any]:
        sides.append(side)
        return []

    monkeypatch.setattr(views, "build_packages", build_packages)
    return sides


def _rest(client: TestClient, path: str, token: str, **kwargs: Any) -> Any:
    method = kwargs.pop("method", "GET")
    return client.request(
        method, f"/retribution-ai{path}", headers={"X-API-Key": token}, **kwargs
    )


def _mcp(client: TestClient, token: str, tool: str, **arguments: Any) -> Any:
    response = client.post(
        f"/mcp/?token={token}",
        headers={"Accept": "application/json, text/event-stream"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    return result


@pytest.mark.parametrize("token, side", [(RED_TOKEN, "red"), (BLUE_TOKEN, "blue")])
def test_the_token_decides_the_side_over_rest(
    client: TestClient, served_sides: list[str], token: str, side: str
) -> None:
    assert _rest(client, "/capabilities", token).json()["side"] == side
    assert _rest(client, "/packages", token).status_code == 200
    assert served_sides == [side]


@pytest.mark.parametrize(
    "token, other", [(RED_TOKEN, "blue"), (BLUE_TOKEN, "red")], ids=["red", "blue"]
)
def test_neither_side_reads_the_other_over_rest(
    client: TestClient, served_sides: list[str], token: str, other: str
) -> None:
    response = _rest(client, f"/packages?side={other}", token)
    assert response.status_code == 403
    assert served_sides == []


def test_the_blue_token_is_refused_while_the_blufor_ai_is_off(
    client: TestClient, game: SimpleNamespace
) -> None:
    game.settings.blufor_ai_enabled = False
    assert _rest(client, "/capabilities", BLUE_TOKEN).status_code == 403
    assert _rest(client, "/capabilities", RED_TOKEN).status_code == 200


def test_an_unknown_token_is_refused(client: TestClient) -> None:
    assert _rest(client, "/capabilities", "wrong").status_code == 403
    assert client.post("/mcp/?token=wrong", json={}).status_code == 403


def test_each_side_keeps_its_own_notes(
    client: TestClient, game: SimpleNamespace
) -> None:
    _rest(client, "/stored_context", BLUE_TOKEN, method="POST", json={"plan": "north"})
    _rest(client, "/stored_context", RED_TOKEN, method="POST", json={"plan": "south"})
    assert _rest(client, "/stored_context", BLUE_TOKEN).json() == {"plan": "north"}
    assert _rest(client, "/stored_context", RED_TOKEN).json() == {"plan": "south"}
    assert game.blufor_stored_context == {"plan": "north"}
    assert game.stored_context == {"plan": "south"}


@pytest.mark.parametrize("token, side", [(RED_TOKEN, "red"), (BLUE_TOKEN, "blue")])
def test_the_token_decides_the_side_over_mcp(
    client: TestClient, served_sides: list[str], token: str, side: str
) -> None:
    capabilities = _mcp(client, token, "capabilities")
    assert json.loads(capabilities["content"][0]["text"])["side"] == side
    _mcp(client, token, "get_packages")
    assert served_sides == [side]


@pytest.mark.parametrize(
    "token, other", [(RED_TOKEN, "blue"), (BLUE_TOKEN, "red")], ids=["red", "blue"]
)
def test_neither_side_reads_the_other_over_mcp(
    client: TestClient, served_sides: list[str], token: str, other: str
) -> None:
    result = _mcp(client, token, "get_packages", side=other)
    assert result.get("isError") is True
    assert served_sides == []


def test_the_blue_briefing_says_it_commands_blue(client: TestClient) -> None:
    blue = _rest(client, "/howtoplay", BLUE_TOKEN).text
    red = _rest(client, "/howtoplay", RED_TOKEN).text
    assert blue.startswith("# You command BLUE")
    assert "(USA 2005)" in blue and "(Russia 2010)" in blue
    assert "You command BLUE" not in red


def test_successful_orders_are_recorded_for_the_side_that_gave_them(
    game: SimpleNamespace,
) -> None:
    @service.commander_order
    def order(side: str = "") -> dict[str, Any]:
        return {"ok": True}

    with commander.acting_for("blue"):
        order()
    assert game.blufor_ai_orders_turn == 4
    assert game.opfor_ai_orders_turn is None


def test_calls_without_a_token_act_for_red() -> None:
    assert commander.current_side() == "red"
