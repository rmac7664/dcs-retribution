import secrets
from typing import Any, Optional

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader, APIKeyQuery

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)
API_KEY_QUERY = APIKeyQuery(name="token", auto_error=False)


def _game() -> Any:
    try:
        from game.server.dependencies import GameContext

        return GameContext.get()
    except Exception:
        return None


class ApiKeyManager:
    # Per-process fallback used before any campaign is loaded (server up, no game yet).
    KEY = secrets.token_urlsafe()

    @classmethod
    def current_key(cls, side: str = "red") -> str:
        """The active campaign's persisted token for ``side``, so the connect URL stays
        the same across restarts of the same save. Falls back to the per-process key
        when no game is loaded (or in headless/test contexts without a GameModel)."""
        from game.agent import commander

        game = _game()
        token = commander.token_for(game, side) if game is not None else None
        return token or cls.KEY

    @classmethod
    def side_for(cls, token: Optional[str]) -> Optional[str]:
        """The side a token commands: red, blue, or None for neither."""
        from game.agent import commander

        return commander.side_for_token(_game(), token, cls.KEY)

    @classmethod
    async def verify(
        cls,
        api_key_header: str | None = Security(API_KEY_HEADER),
        api_key_query: str | None = Security(API_KEY_QUERY),
    ) -> None:
        # Accept the campaign token via the X-API-Key header OR a ?token= query param,
        # so an LLM agent can authenticate with nothing but a pasted URL. The token
        # decides which side the request commands. This is async so the side it sets
        # is seen by the route, which runs in a worker thread with a copy of this
        # request's context.
        from game.agent import commander

        side = cls.side_for(api_key_header) or cls.side_for(api_key_query)
        if side is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
        commander.set_side(side)


class TokenAuthMiddleware:
    """ASGI middleware gating a mounted sub-app (e.g. the MCP app) on a commander
    token, supplied as ``?token=`` or the ``X-API-Key`` header. The token decides which
    side the request commands. Non-HTTP scopes (lifespan) pass through untouched."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            from urllib.parse import parse_qs

            from game.agent import commander

            params = parse_qs(scope.get("query_string", b"").decode())
            token = params.get("token", [None])[0]
            if token is None:
                headers = dict(scope.get("headers") or [])
                raw = headers.get(b"x-api-key")
                token = raw.decode() if raw else None
            side = ApiKeyManager.side_for(token)
            if side is None:
                await send(
                    {
                        "type": "http.response.start",
                        "status": status.HTTP_403_FORBIDDEN,
                        "headers": [(b"content-type", b"text/plain")],
                    }
                )
                await send({"type": "http.response.body", "body": b"Forbidden"})
                return
            with commander.acting_for(side):
                await self.app(scope, receive, send)
            return
        await self.app(scope, receive, send)
