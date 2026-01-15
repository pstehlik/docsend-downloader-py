"""Session manager for persisting Playwright browser contexts."""

import asyncio
import uuid
from typing import Optional

from playwright.async_api import BrowserContext

from app.config import settings


class SessionManager:
    """Manages browser contexts for multi-step authentication."""

    def __init__(self, ttl_seconds: Optional[int] = None):
        self._sessions: dict[str, BrowserContext] = {}
        self._urls: dict[str, str] = {}  # Store URL for each session
        self._ttl = ttl_seconds or settings.session_ttl_seconds

    async def create_session(self, context: BrowserContext, url: str) -> str:
        """
        Store a browser context and return a session ID.

        Args:
            context: Playwright browser context to store
            url: The DocSend URL being accessed

        Returns:
            A unique session ID
        """
        session_id = str(uuid.uuid4())
        self._sessions[session_id] = context
        self._urls[session_id] = url

        # Schedule cleanup after TTL
        asyncio.create_task(self._cleanup_after_ttl(session_id))

        return session_id

    async def get_session(self, session_id: str) -> Optional[BrowserContext]:
        """
        Retrieve a stored browser context.

        Args:
            session_id: The session ID returned from create_session

        Returns:
            The browser context if found, None otherwise
        """
        return self._sessions.get(session_id)

    def get_url(self, session_id: str) -> Optional[str]:
        """Get the URL associated with a session."""
        return self._urls.get(session_id)

    async def remove_session(self, session_id: str) -> None:
        """
        Remove and close a browser context.

        Args:
            session_id: The session ID to remove
        """
        if session_id in self._sessions:
            try:
                await self._sessions[session_id].close()
            except Exception:
                pass  # Context may already be closed
            del self._sessions[session_id]

        if session_id in self._urls:
            del self._urls[session_id]

    async def _cleanup_after_ttl(self, session_id: str) -> None:
        """Clean up session after TTL expires."""
        await asyncio.sleep(self._ttl)
        await self.remove_session(session_id)

    async def close_all(self) -> None:
        """Close all active sessions."""
        for session_id in list(self._sessions.keys()):
            await self.remove_session(session_id)
