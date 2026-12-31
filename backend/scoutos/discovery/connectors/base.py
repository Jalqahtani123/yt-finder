"""The interface every extra platform implements. Adding one means one class and one registry line."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

import httpx

from ...db.models import Workspace
from ..source import ChannelData, VideoData


class ConnectorError(RuntimeError):
    """A platform refused or failed. The message is safe to show."""


@dataclass
class Profile:
    channel: ChannelData
    videos: list[VideoData] = field(default_factory=list)


class PlatformConnector(ABC):
    id: ClassVar[str]
    name: ClassVar[str]
    token_url: ClassVar[str]

    def __init__(self, credentials: dict[str, Any], http: httpx.Client) -> None:
        self.credentials, self.http = credentials, http
        self._token = ""

    @abstractmethod
    def discover(self, workspace: Workspace, limit: int = 10) -> list[Profile]:
        """Public profiles that fit the workspace's keywords and languages."""

    def client_fields(self) -> dict[str, str]:
        return {"client_id": self.credentials["client_id"], "client_secret": self.credentials["client_secret"]}

    def token(self) -> str:
        """App-only access: ScoutOS reads public data and never signs a creator in."""
        if not self._token:
            data = self._json(
                self.http.post(self.token_url, data={**self.client_fields(), "grant_type": "client_credentials"})
            )
            self._token = data.get("access_token", "")
            if not self._token:
                raise ConnectorError(f"{self.name} did not issue a token. Check the client ID and secret.")
        return self._token

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token()}"}

    def get(self, url: str, params: Any = None) -> dict[str, Any]:
        return self._json(self.http.get(url, params=params, headers=self.headers()))

    def _json(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code in (400, 401, 403):
            raise ConnectorError(f"{self.name} refused the request ({response.status_code}). Check your credentials.")
        if response.status_code == 429:
            raise ConnectorError(f"{self.name} is rate limiting requests. ScoutOS will try again later.")
        if response.status_code >= 400:
            raise ConnectorError(f"{self.name} returned an error ({response.status_code})")
        try:
            return response.json()
        except ValueError as exc:
            raise ConnectorError(f"{self.name} sent an unreadable reply") from exc


def topics(workspace: Workspace, limit: int = 3) -> list[str]:
    """A different few keywords each day, so repeated runs widen the net."""
    from ...core.clock import utcnow

    words = workspace.keywords or [workspace.niche_description or workspace.name]
    start = utcnow().timetuple().tm_yday * limit % len(words)
    return [words[(start + i) % len(words)] for i in range(min(limit, len(words)))]
