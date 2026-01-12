from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional

import requests

from tracer.model import TransferEvent


class EtherscanError(RuntimeError):
    pass


@dataclass
class EtherscanClient:
    api_key: str
    # Etherscan migrated many users to API v2. The v2 base URL requires a `chainid` parameter.
    # See: https://docs.etherscan.io/v2-migration
    base_url: str = "https://api.etherscan.io/v2/api"
    chain_id: int = 1
    max_per_second: float = 5.0
    timeout_seconds: int = 30
    max_result_window: int = 10000  # Etherscan constraint: page * offset <= 10000

    def __post_init__(self) -> None:
        self._session = requests.Session()
        self._last_call_ts = 0.0

    def _rate_limit(self) -> None:
        if self.max_per_second <= 0:
            return
        min_interval = 1.0 / self.max_per_second
        now = time.time()
        sleep_for = (self._last_call_ts + min_interval) - now
        if sleep_for > 0:
            time.sleep(sleep_for)
        self._last_call_ts = time.time()

    def _get(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute a single Etherscan API request.

        Notes on Etherscan error semantics:
        - Many failures return: {"status":"0","message":"NOTOK","result":"Error! ..."}
        - No-data is often: {"status":"0","message":"No transactions found","result":[]}
        """
        p = dict(params)
        p["apikey"] = self.api_key
        # API v2 uses /v2/api and expects chainid. If users override base_url to v1, this is ignored by Etherscan.
        if "chainid" not in p and "/v2/" in self.base_url:
            p["chainid"] = int(self.chain_id)

        def is_rate_limit(payload: Dict[str, Any]) -> bool:
            msg = str(payload.get("message", "")).lower()
            res = payload.get("result", "")
            res_s = str(res).lower()
            return ("rate limit" in msg) or ("rate limit" in res_s) or ("max rate limit" in res_s)

        attempts = 0
        backoff = 0.5
        while True:
            attempts += 1
            self._rate_limit()

            resp = self._session.get(self.base_url, params=p, timeout=self.timeout_seconds)
            resp.raise_for_status()
            data = resp.json()

            status = str(data.get("status", ""))
            message = str(data.get("message", ""))
            result = data.get("result", "")

            # Treat "no data" as success (empty result list).
            if status == "0" and message.lower() == "no transactions found":
                return data

            # Retry a few times on rate-limit style errors.
            if status == "0" and is_rate_limit(data) and attempts < 4:
                time.sleep(backoff)
                backoff *= 2
                continue

            # Other status=0 outcomes are real errors; include the 'result' field for actionable detail.
            if status == "0":
                module = p.get("module", "")
                action = p.get("action", "")
                address = p.get("address", "")
                raise EtherscanError(
                    f"Etherscan error: module={module} action={action} address={address} message={message} result={result}"
                )

            return data

    def _iter_results_paged(
        self,
        *,
        module: str,
        action: str,
        address: str,
        startblock: int = 0,
        endblock: int = 99999999,
        sort: str = "desc",
        page: int = 1,
        offset: int = 1000,
        max_records: int = 5000,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Iterable[Dict[str, Any]]:
        """
        Iterate results using Etherscan paging params (page/offset) where supported.
        Many account endpoints support this; if not, Etherscan will just ignore it.
        """
        emitted = 0
        offset = max(1, min(int(offset), int(self.max_result_window)))
        # Etherscan enforces: PageNo x Offset <= 10000
        max_pages = max(1, int(self.max_result_window) // offset)
        while True:
            if page > max_pages:
                break
            params: Dict[str, Any] = {
                "module": module,
                "action": action,
                "address": address,
                "startblock": startblock,
                "endblock": endblock,
                "sort": sort,
                "page": page,
                "offset": offset,
            }
            if extra:
                params.update(extra)

            data = self._get(params)
            result = data.get("result", [])
            if not isinstance(result, list) or not result:
                break

            for item in result:
                if isinstance(item, dict):
                    yield item
                    emitted += 1
                    if emitted >= max_records:
                        return

            if len(result) < offset:
                break
            page += 1

    def get_normal_txs(self, address: str, *, sort: str = "desc", max_records: int = 5000) -> List[TransferEvent]:
        out: List[TransferEvent] = []
        for r in self._iter_results_paged(module="account", action="txlist", address=address, sort=sort, max_records=max_records):
            # normal txlist includes contract creations etc; ignore zero-value transfers
            value_wei = int(r.get("value", "0") or "0")
            if value_wei <= 0:
                continue
            out.append(
                TransferEvent(
                    kind="normal",
                    tx_hash=str(r.get("hash")),
                    block_number=int(r.get("blockNumber", "0") or "0"),
                    timestamp=int(r.get("timeStamp", "0") or "0"),
                    from_address=str(r.get("from")),
                    to_address=str(r.get("to")),
                    value=Decimal(value_wei) / Decimal(10**18),
                    asset="ETH",
                    contract_address=None,
                    log_index=None,
                )
            )
        return out

    def get_internal_txs(self, address: str, *, sort: str = "desc", max_records: int = 5000) -> List[TransferEvent]:
        out: List[TransferEvent] = []
        for r in self._iter_results_paged(
            module="account", action="txlistinternal", address=address, sort=sort, max_records=max_records
        ):
            value_wei = int(r.get("value", "0") or "0")
            if value_wei <= 0:
                continue
            out.append(
                TransferEvent(
                    kind="internal",
                    tx_hash=str(r.get("hash")),
                    block_number=int(r.get("blockNumber", "0") or "0"),
                    timestamp=int(r.get("timeStamp", "0") or "0"),
                    from_address=str(r.get("from")),
                    to_address=str(r.get("to")),
                    value=Decimal(value_wei) / Decimal(10**18),
                    asset="ETH",
                    contract_address=None,
                    log_index=None,
                )
            )
        return out

    def get_erc20_txs(
        self,
        address: str,
        contract_address: Optional[str] = None,
        *,
        sort: str = "desc",
        max_records: int = 5000,
    ) -> List[TransferEvent]:
        out: List[TransferEvent] = []
        extra: Dict[str, Any] = {}
        if contract_address:
            extra["contractaddress"] = contract_address
        for r in self._iter_results_paged(
            module="account", action="tokentx", address=address, extra=extra, sort=sort, max_records=max_records
        ):
            # value is raw token units; decimals provided
            decimals = int(r.get("tokenDecimal", "0") or "0")
            raw = int(r.get("value", "0") or "0")
            if raw <= 0:
                continue
            symbol = str(r.get("tokenSymbol") or "TOKEN")
            out.append(
                TransferEvent(
                    kind="erc20",
                    tx_hash=str(r.get("hash")),
                    block_number=int(r.get("blockNumber", "0") or "0"),
                    timestamp=int(r.get("timeStamp", "0") or "0"),
                    from_address=str(r.get("from")),
                    to_address=str(r.get("to")),
                    value=Decimal(raw) / (Decimal(10) ** Decimal(decimals)),
                    asset=symbol,
                    contract_address=str(r.get("contractAddress") or contract_address or ""),
                    log_index=int(r.get("logIndex")) if r.get("logIndex") is not None else None,
                )
            )
        return out

