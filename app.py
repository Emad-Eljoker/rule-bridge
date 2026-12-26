"""Root ASGI entrypoint for Vercel FastAPI deployment (RULE BRIDGE 4.1)."""

from api.app import app

__all__ = ["app"]
