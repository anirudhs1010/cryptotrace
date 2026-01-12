from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Iterable, List, Literal, Optional, Tuple

from tracer.model import TransferEvent


AttributionMethod = Literal["fifo", "lifo", "haircut"]


@dataclass
class Lot:
    """
    Represents an attributed incoming amount (optionally tainted) that can be spent by outgoing transfers.
    """

    tx_hash: str
    timestamp: int
    source: str
    amount: Decimal
    taint_fraction: Decimal = Decimal("0")  # 0..1


@dataclass
class Contribution:
    inflow_tx: str
    amount: Decimal
    taint_fraction: Decimal


def build_lots_for_address(
    events: Iterable[TransferEvent],
    address: str,
    *,
    asset: str = "ETH",
    initial_taint_fraction: Decimal = Decimal("1"),
    tainted_sources: Optional[Iterable[str]] = None,
) -> List[Lot]:
    """
    Converts incoming transfers into lots for a given address+asset.
    If `tainted_sources` is provided, only inflows from those sources are tainted; otherwise all inflows are tainted.
    """
    addr_l = address.lower()
    tainted_set = {s.lower() for s in (tainted_sources or [])}

    lots: List[Lot] = []
    for e in events:
        if e.asset != asset:
            continue
        if e.to_address.lower() != addr_l:
            continue
        if e.value <= 0:
            continue

        if tainted_sources is None:
            tf = initial_taint_fraction
        else:
            tf = initial_taint_fraction if e.from_address.lower() in tainted_set else Decimal("0")

        lots.append(
            Lot(
                tx_hash=e.tx_hash,
                timestamp=e.timestamp,
                source=e.from_address,
                amount=e.value,
                taint_fraction=tf,
            )
        )
    lots.sort(key=lambda l: (l.timestamp, l.tx_hash))
    return lots


def attribute_outflows(
    events: Iterable[TransferEvent],
    address: str,
    *,
    asset: str = "ETH",
    method: AttributionMethod = "fifo",
    initial_taint_fraction: Decimal = Decimal("1"),
    tainted_sources: Optional[Iterable[str]] = None,
) -> Dict[str, List[Contribution]]:
    """
    Attribute each outgoing transfer (by tx_hash) to prior incoming lots using FIFO/LIFO,
    or apply Haircut taint propagation.

    Returns a mapping: out_tx_hash -> list of contributions (inflow_tx, amount, taint_fraction).
    """
    addr_l = address.lower()
    evs = [e for e in events if e.asset == asset]
    evs.sort(key=lambda e: (e.timestamp, e.block_number, e.tx_hash, e.log_index or 0))

    # Build inflow lots (track remaining balance per lot)
    lots = build_lots_for_address(
        evs,
        address,
        asset=asset,
        initial_taint_fraction=initial_taint_fraction,
        tainted_sources=tainted_sources,
    )
    remaining = [Lot(**vars(l)) for l in lots]  # shallow copy

    out_map: Dict[str, List[Contribution]] = {}

    def current_taint_fraction() -> Decimal:
        total = sum((l.amount for l in remaining), Decimal("0"))
        if total <= 0:
            return Decimal("0")
        tainted = sum((l.amount * l.taint_fraction for l in remaining), Decimal("0"))
        return tainted / total

    for e in evs:
        if e.from_address.lower() != addr_l:
            continue
        if e.value <= 0:
            continue

        if method == "haircut":
            tf = current_taint_fraction()
            out_map.setdefault(e.tx_hash, []).append(
                Contribution(inflow_tx="haircut", amount=e.value, taint_fraction=tf)
            )
            # Reduce balances pro-rata across all remaining lots (like haircut spending)
            total = sum((l.amount for l in remaining), Decimal("0"))
            if total > 0:
                spend = e.value
                for l in remaining:
                    if spend <= 0:
                        break
                    portion = (l.amount / total) * e.value
                    dec = min(l.amount, portion)
                    l.amount -= dec
                    spend -= dec
            continue

        # FIFO / LIFO lot consumption
        order = range(len(remaining)) if method == "fifo" else range(len(remaining) - 1, -1, -1)
        need = e.value
        contribs: List[Contribution] = []

        for idx in list(order):
            if need <= 0:
                break
            lot = remaining[idx]
            if lot.amount <= 0:
                continue
            take = min(lot.amount, need)
            lot.amount -= take
            need -= take
            contribs.append(Contribution(inflow_tx=lot.tx_hash, amount=take, taint_fraction=lot.taint_fraction))

        if contribs:
            out_map.setdefault(e.tx_hash, []).extend(contribs)

    return out_map

