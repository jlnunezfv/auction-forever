"""Minimal Battle.net API client for the WoW: Forever game data endpoints.

Only the Python standard library is used so the packaged .exe stays small.
"""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .ratelimit import BudgetExceeded, RateLimiter

TOKEN_URL = "https://oauth.battle.net/token"
USER_AGENT = "AuctionForeverDownloader/0.1"


class ApiError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class BudgetError(ApiError):
    """An optional request was skipped to stay under the hourly API limit."""


class BattleNetClient:
    def __init__(self, client_id: str, client_secret: str, region: str,
                 locale: str = "en_US", timeout: float = 60.0,
                 limiter: RateLimiter | None = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.region = region
        self.locale = locale
        self.timeout = timeout
        self._token: str | None = None
        self._token_expires = 0.0
        self._token_lock = threading.Lock()  # item names are fetched in parallel
        self.limiter = limiter or RateLimiter()

    @property
    def base_url(self) -> str:
        return f"https://{self.region}.api.blizzard.com"

    @property
    def dynamic_namespace(self) -> str:
        return f"dynamic-forever-{self.region}"

    # -- auth ---------------------------------------------------------------
    def _get_token(self) -> str:
        with self._token_lock:
            return self._get_token_locked()

    def _get_token_locked(self) -> str:
        from . import preview
        if preview.active():   # delta review 24-12, P2-4: preview uses no network
            raise ApiError(f"{preview.NO_NETWORK}: preview uses no network.")
        if self._token and time.time() < self._token_expires - 60:
            return self._token
        auth = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        req = urllib.request.Request(
            TOKEN_URL,
            data=b"grant_type=client_credentials",
            headers={
                "Authorization": f"Basic {auth}",
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raise ApiError(
                f"Could not log in to Battle.net (HTTP {exc.code}). "
                "Check client_id and client_secret in config.json.", exc.code
            ) from exc
        self._token = payload["access_token"]
        self._token_expires = time.time() + float(payload.get("expires_in", 3600))
        return self._token

    # -- requests -----------------------------------------------------------
    def get(self, path_or_url: str, namespace: str | None = None,
            if_modified_since: str | None = None,
            optional: bool = False, on_bytes=None) -> tuple[dict | None, dict]:
        """GET a JSON document.

        Every attempt goes through the rate limiter and is counted. With
        optional=True the request is skipped (BudgetError) when the hourly
        budget for optional requests is used up.

        Returns (data, headers). `data` is None when the server answered
        304 Not Modified. Raises ApiError on other failures.
        """
        if path_or_url.startswith("http"):
            url = path_or_url
        else:
            url = self.base_url + path_or_url
        parts = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(parts.query))
        query.setdefault("namespace", namespace or self.dynamic_namespace)
        query.setdefault("locale", self.locale)
        url = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))

        headers = {
            "Authorization": f"Bearer {self._get_token()}",
            "Accept-Encoding": "identity",
            "User-Agent": USER_AGENT,
        }
        if if_modified_since:
            headers["If-Modified-Since"] = if_modified_since

        for attempt in range(3):
            try:
                self.limiter.acquire(optional=optional)
            except BudgetExceeded as exc:
                raise BudgetError(str(exc)) from exc
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    if on_bytes is None:
                        body = resp.read()
                    else:  # read in pieces so the progress can be shown
                        chunks = []
                        while True:
                            chunk = resp.read(1 << 20)
                            if not chunk:
                                break
                            chunks.append(chunk)
                            on_bytes(len(chunk))
                        body = b"".join(chunks)
                    return json.loads(body), dict(resp.headers)
            except urllib.error.HTTPError as exc:
                if exc.code == 304:
                    return None, dict(exc.headers)
                if exc.code == 401 and attempt == 0:
                    self._token = None  # token expired: get a new one and retry
                    headers["Authorization"] = f"Bearer {self._get_token()}"
                    continue
                if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(2 ** (attempt + 1))
                    continue
                raise ApiError(f"HTTP {exc.code} for {parts.path}", exc.code) from exc
            except urllib.error.URLError as exc:
                if attempt < 2:
                    time.sleep(2 ** (attempt + 1))
                    continue
                raise ApiError(f"Network error for {parts.path}: {exc.reason}") from exc
        raise ApiError(f"Giving up on {parts.path}")
