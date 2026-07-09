"""Thin REST client for the Kalshi trade API (v2).

Auth per docs.kalshi.com/getting_started/api_keys: every request is signed
with RSA-PSS(SHA256) over `timestamp_ms + METHOD + path`, where `path`
includes the `/trade-api/v2` prefix and excludes the query string.

`create_order` is the only write endpoint here. Nothing in this module or
`agent/analyst.py` calls it — it is only ever invoked from the interactive
`klash execute` CLI command, which requires a typed confirmation. See
`agency.py` for the automation choke point.
"""

from __future__ import annotations

import base64
import time
import uuid
from pathlib import Path
from typing import Any

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from klash.config import Config

API_PREFIX = "/trade-api/v2"


class KalshiClient:
    def __init__(self, config: Config):
        self._base_url = config.kalshi_base_url
        self._key_id = config.kalshi_key_id
        self._private_key = self._load_private_key(config.kalshi_private_key_path)
        self._session = requests.Session()

    @staticmethod
    def _load_private_key(path: Path):
        data = Path(path).read_bytes()
        return serialization.load_pem_private_key(data, password=None)

    def sign(self, timestamp_ms: str, method: str, path: str) -> str:
        """Exposed as a standalone method so it can be unit tested without a
        network call."""
        message = f"{timestamp_ms}{method.upper()}{path}".encode("utf-8")
        signature = self._private_key.sign(
            message,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=hashes.SHA256().digest_size,
            ),
            hashes.SHA256(),
        )
        return base64.b64encode(signature).decode("utf-8")

    def _headers(self, method: str, api_path: str) -> dict:
        timestamp_ms = str(int(time.time() * 1000))
        return {
            "KALSHI-ACCESS-KEY": self._key_id,
            "KALSHI-ACCESS-TIMESTAMP": timestamp_ms,
            "KALSHI-ACCESS-SIGNATURE": self.sign(timestamp_ms, method, api_path),
            "Content-Type": "application/json",
        }

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        api_path = f"{API_PREFIX}{path}"
        headers = self._headers(method, api_path)
        url = f"{self._base_url}{path}"
        resp = self._session.request(
            method, url, headers=headers, params=params, json=json_body, timeout=30
        )
        resp.raise_for_status()
        return resp.json() if resp.content else None

    # --- Market data (read-only) ---

    def get_markets(
        self,
        status: str = "open",
        series_ticker: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {"status": status, "limit": limit}
        if series_ticker:
            params["series_ticker"] = series_ticker
            params["mve_filter"] = "exclude"
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/markets", params=params)

    def get_market(self, ticker: str) -> dict:
        return self._request("GET", f"/markets/{ticker}")

    def get_orderbook(self, ticker: str, depth: int | None = None) -> dict:
        params = {"depth": depth} if depth else None
        return self._request("GET", f"/markets/{ticker}/orderbook", params=params)

    # --- Portfolio (read-only) ---

    def get_balance(self) -> dict:
        return self._request("GET", "/portfolio/balance")

    def get_positions(
        self, ticker: str | None = None, limit: int = 100, cursor: str | None = None
    ) -> dict:
        params: dict[str, Any] = {"limit": limit}
        if ticker:
            params["ticker"] = ticker
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/portfolio/positions", params=params)

    def get_fills(
        self, ticker: str | None = None, limit: int = 100, cursor: str | None = None
    ) -> dict:
        params: dict[str, Any] = {"limit": limit}
        if ticker:
            params["ticker"] = ticker
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/portfolio/fills", params=params)

    def get_orders(
        self,
        ticker: str | None = None,
        status: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {"limit": limit}
        if ticker:
            params["ticker"] = ticker
        if status:
            params["status"] = status
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", "/portfolio/orders", params=params)

    # --- Order placement — the only write path in this client ---

    def create_order(
        self,
        ticker: str,
        side: str,
        count: str,
        price: str,
        time_in_force: str = "good_till_canceled",
        self_trade_prevention_type: str = "taker_at_cross",
        client_order_id: str | None = None,
    ) -> dict:
        """Places a real (or demo) order. `side` is 'bid' (buy) or 'ask'
        (sell) per Kalshi's V2 single-book order schema; `count` and `price`
        are fixed-point strings (price in dollars, e.g. "0.5500"). Callers
        are responsible for confirming with the user before calling this —
        nothing here does that."""
        if side not in ("bid", "ask"):
            raise ValueError("side must be 'bid' or 'ask'")
        body = {
            "ticker": ticker,
            "side": side,
            "count": count,
            "price": price,
            "time_in_force": time_in_force,
            "self_trade_prevention_type": self_trade_prevention_type,
            "client_order_id": client_order_id or str(uuid.uuid4()),
        }
        return self._request("POST", "/portfolio/events/orders", json_body=body)
