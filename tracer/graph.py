from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Set, Tuple

import networkx as nx

from tracer.etherscan import EtherscanClient
from tracer.model import TransferEvent


@dataclass
class TraceConfig:
    max_depth: int = 2
    min_value_eth: Decimal = Decimal("0.01")
    min_token_value: Decimal = Decimal("0")
    include_internal: bool = False
    include_erc20: bool = False
    erc20_contract_address: Optional[str] = None
    sort: str = "desc"
    max_txs_per_address: int = 5000


def _event_id(e: TransferEvent) -> Tuple[str, str, str, str, int]:
    """
    Unique-ish identifier across different Etherscan endpoints.
    """
    return (
        e.kind,
        e.tx_hash.lower(),
        e.from_address.lower(),
        e.to_address.lower(),
        int(e.log_index or 0),
    )


def add_event_edge(g: nx.DiGraph, e: TransferEvent) -> None:
    g.add_edge(
        e.from_address,
        e.to_address,
        weight=float(e.value),
        value=str(e.value),
        asset=e.asset,
        kind=e.kind,
        hash=e.tx_hash,
        blockNumber=e.block_number,
        timeStamp=e.timestamp,
        contractAddress=e.contract_address or "",
        logIndex=int(e.log_index) if e.log_index is not None else "",
    )


def fetch_events_for_address(client: EtherscanClient, address: str, cfg: TraceConfig) -> List[TransferEvent]:
    events: List[TransferEvent] = []
    events.extend(client.get_normal_txs(address, sort=cfg.sort, max_records=cfg.max_txs_per_address))
    if cfg.include_internal:
        events.extend(client.get_internal_txs(address, sort=cfg.sort, max_records=cfg.max_txs_per_address))
    if cfg.include_erc20:
        events.extend(
            client.get_erc20_txs(
                address,
                contract_address=cfg.erc20_contract_address,
                sort=cfg.sort,
                max_records=cfg.max_txs_per_address,
            )
        )

    # Sort to give deterministic traversal
    events.sort(key=lambda e: (e.timestamp, e.block_number, e.tx_hash, e.log_index or 0))
    return events


def iter_outgoing_events(events: Iterable[TransferEvent], from_addr: str, cfg: TraceConfig) -> Iterable[TransferEvent]:
    fa = from_addr.lower()
    for e in events:
        if e.from_address.lower() != fa:
            continue
        if e.kind in {"normal", "internal"} and e.value < cfg.min_value_eth:
            continue
        if e.kind == "erc20" and e.value < cfg.min_token_value:
            continue
        yield e


def bfs_trace(
    client: EtherscanClient,
    start_address: str,
    cfg: TraceConfig,
    *,
    graph: Optional[nx.DiGraph] = None,
) -> nx.DiGraph:
    """
    BFS traversal from `start_address`, adding outgoing transfers as edges.
    """
    g = graph or nx.DiGraph()

    q: List[Tuple[str, int]] = [(start_address, 0)]
    fetched: Set[str] = set()
    seen_events: Set[Tuple[str, str, str, str, int]] = set()

    while q:
        addr, depth = q.pop(0)
        if depth >= cfg.max_depth:
            continue

        addr_l = addr.lower()
        if addr_l not in fetched:
            events = fetch_events_for_address(client, addr, cfg)
            fetched.add(addr_l)
        else:
            # We don't cache events per-address in-memory for now; this keeps memory bounded.
            events = fetch_events_for_address(client, addr, cfg)

        for e in iter_outgoing_events(events, addr, cfg):
            eid = _event_id(e)
            if eid in seen_events:
                continue
            seen_events.add(eid)
            add_event_edge(g, e)

            nxt = e.to_address
            if (nxt.lower() not in fetched) and (depth + 1 <= cfg.max_depth):
                q.append((nxt, depth + 1))

    return g


def edges_to_rows(g: nx.DiGraph) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for u, v, d in g.edges(data=True):
        rows.append(
            {
                "from": str(u),
                "to": str(v),
                "value": str(d.get("value", "")),
                "asset": str(d.get("asset", "")),
                "kind": str(d.get("kind", "")),
                "hash": str(d.get("hash", "")),
                "blockNumber": str(d.get("blockNumber", "")),
                "timeStamp": str(d.get("timeStamp", "")),
                "contractAddress": str(d.get("contractAddress", "")),
                "logIndex": str(d.get("logIndex", "")),
            }
        )
    return rows

