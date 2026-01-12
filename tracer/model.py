from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Optional


TransferKind = Literal["normal", "internal", "erc20"]


@dataclass(frozen=True)
class TransferEvent:
    """
    A normalized transfer representation across Etherscan endpoints.

    Notes:
    - For ERC-20, `asset` is token symbol when present; `contract_address` identifies the token.
    - For ETH (normal/internal), `asset="ETH"` and `contract_address=None`.
    """

    kind: TransferKind
    tx_hash: str
    block_number: int
    timestamp: int
    from_address: str
    to_address: str
    value: Decimal
    asset: str = "ETH"
    contract_address: Optional[str] = None
    log_index: Optional[int] = None

    def event_key(self) -> tuple:
        """
        Stable identifier useful for de-duplication.
        """
        return (
            self.kind,
            self.tx_hash.lower(),
            self.from_address.lower(),
            self.to_address.lower(),
            int(self.log_index or 0),
        )

