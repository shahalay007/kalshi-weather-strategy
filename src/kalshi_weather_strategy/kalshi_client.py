from __future__ import annotations

import base64
import random
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


class KalshiError(RuntimeError):
    pass


class KalshiClient:
    def __init__(
        self,
        base_url: str,
        api_key_id: str = "",
        private_key_path: Path | None = None,
        timeout_seconds: int = 20,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key_id = api_key_id
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()

        self.private_key = None
        if private_key_path is not None:
            pem_bytes = private_key_path.read_bytes()
            self.private_key = serialization.load_pem_private_key(pem_bytes, password=None)

    @staticmethod
    def to_float(value: Any) -> float:
        if value is None:
            return float("nan")
        return float(Decimal(str(value)))

    @staticmethod
    def parse_count_fp(value: str | int | float | None) -> int:
        if value is None:
            return 0
        return int(Decimal(str(value)))

    @staticmethod
    def format_price_dollars(value: float) -> str:
        return f"{value:.4f}"

    def _auth_headers(self, method: str, path: str) -> Dict[str, str]:
        if not self.api_key_id or self.private_key is None:
            raise KalshiError("Authenticated request requires API key and private key")

        path_without_query = path.split("?", 1)[0]
        timestamp_ms = str(int(time.time() * 1000))
        message = f"{timestamp_ms}{method.upper()}{path_without_query}".encode("utf-8")

        signature = self.private_key.sign(
            message,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )

        return {
            "KALSHI-ACCESS-KEY": self.api_key_id,
            "KALSHI-ACCESS-TIMESTAMP": timestamp_ms,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode("utf-8"),
        }

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Dict[str, Any] | None = None,
        json_body: Dict[str, Any] | None = None,
        auth: bool,
    ) -> Dict[str, Any]:
        if not path.startswith("/"):
            raise ValueError("path must start with '/'")

        headers: Dict[str, str] = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if auth:
            headers.update(self._auth_headers(method, path))

        response = None
        for attempt in range(5):
            response = self.session.request(
                method=method.upper(),
                url=f"{self.base_url}{path}",
                params=params,
                json=json_body,
                headers=headers,
                timeout=self.timeout_seconds,
            )
            if response.status_code not in {429, 500, 502, 503, 504}:
                break

            if attempt == 4:
                break

            backoff = (0.5 * (2**attempt)) + random.uniform(0.0, 0.2)
            time.sleep(backoff)

        if response is None:
            raise KalshiError(f"Kalshi {method} {path} failed: no response")

        if response.status_code >= 400:
            raise KalshiError(f"Kalshi {method} {path} failed ({response.status_code}): {response.text}")

        if not response.content:
            return {}
        return response.json()

    def get(self, path: str, *, params: Dict[str, Any] | None = None, auth: bool = False) -> Dict[str, Any]:
        return self._request("GET", path, params=params, auth=auth)

    def post(self, path: str, *, payload: Dict[str, Any], auth: bool = True) -> Dict[str, Any]:
        return self._request("POST", path, json_body=payload, auth=auth)

    def get_markets_for_series(self, series_ticker: str, status: str = "open") -> List[Dict[str, Any]]:
        markets: List[Dict[str, Any]] = []
        cursor = ""
        while True:
            params = {
                "series_ticker": series_ticker,
                "status": status,
                "limit": 1000,
            }
            if cursor:
                params["cursor"] = cursor
            payload = self.get("/markets", params=params, auth=False)
            batch = payload.get("markets", [])
            markets.extend(batch)
            cursor = payload.get("cursor", "") or ""
            if not cursor:
                break
        return markets

    def create_order(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.post("/portfolio/orders", payload=payload, auth=True)

    def get_positions(self) -> List[Dict[str, Any]]:
        positions: List[Dict[str, Any]] = []
        cursor = ""
        while True:
            params: Dict[str, Any] = {"limit": 1000, "count_filter": "position"}
            if cursor:
                params["cursor"] = cursor
            payload = self.get("/portfolio/positions", params=params, auth=True)
            batch = payload.get("market_positions", [])
            positions.extend(batch)
            cursor = payload.get("cursor", "") or ""
            if not cursor:
                break
        return positions
