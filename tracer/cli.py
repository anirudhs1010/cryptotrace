from __future__ import annotations

import argparse
import os
import sys
from decimal import Decimal
from typing import Optional

import networkx as nx
import pandas as pd

from tracer.etherscan import EtherscanClient, EtherscanError
from tracer.graph import TraceConfig, bfs_trace, edges_to_rows
from tracer.viz import write_dot, write_html_simple


def _get_api_key(explicit: Optional[str]) -> str:
    if explicit:
        return explicit
    env = os.getenv("ETHERSCAN_API_KEY")
    if env:
        return env
    raise SystemExit("Missing Etherscan API key. Pass --api-key or set ETHERSCAN_API_KEY.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tracer", description="Etherscan-based Ethereum transaction tracer")
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("trace", help="BFS trace outgoing transfers from a starting address")
    t.add_argument("--start", required=True, help="Starting address")
    t.add_argument("--api-key", default=None, help="Etherscan API key (or set ETHERSCAN_API_KEY)")
    t.add_argument("--chain-id", type=int, default=1, help="Etherscan API v2 chain id (default: 1 = Ethereum mainnet)")
    t.add_argument("--max-depth", type=int, default=2)
    t.add_argument("--sort", choices=["asc", "desc"], default="desc", help="Transaction sort order for API fetches")
    t.add_argument(
        "--max-txs-per-address",
        type=int,
        default=5000,
        help="Limit number of transactions fetched per address per endpoint (helps on high-volume wallets)",
    )
    t.add_argument("--include-internal", action="store_true", help="Include internal transactions (txlistinternal)")
    t.add_argument("--include-erc20", action="store_true", help="Include ERC-20 token transfers (tokentx)")
    t.add_argument("--erc20-contract", default=None, help="Optional ERC-20 contract address filter")
    t.add_argument("--min-value-eth", type=Decimal, default=Decimal("0.01"))
    t.add_argument("--min-token-value", type=Decimal, default=Decimal("0"))
    t.add_argument("--rate-limit", type=float, default=5.0, help="Max Etherscan calls per second")

    t.add_argument("--out-graphml", default=None, help="Write graph as GraphML")
    t.add_argument("--out-edges-csv", default=None, help="Write edges as CSV")
    t.add_argument("--out-dot", default=None, help="Write Graphviz DOT (render with: dot -Tpng out.dot -o out.png)")
    t.add_argument("--out-html", default=None, help="Write interactive HTML (no extra deps; uses a JS CDN)")
    t.add_argument("--print-stats", action="store_true", help="Print nodes/edges summary")

    return p


def cmd_trace(args: argparse.Namespace) -> int:
    api_key = _get_api_key(args.api_key)
    client = EtherscanClient(api_key=api_key, chain_id=int(args.chain_id), max_per_second=float(args.rate_limit))
    cfg = TraceConfig(
        max_depth=int(args.max_depth),
        min_value_eth=Decimal(args.min_value_eth),
        min_token_value=Decimal(args.min_token_value),
        include_internal=bool(args.include_internal),
        include_erc20=bool(args.include_erc20),
        erc20_contract_address=args.erc20_contract,
        sort=str(args.sort),
        max_txs_per_address=int(args.max_txs_per_address),
    )

    try:
        g: nx.DiGraph = bfs_trace(client, args.start, cfg)
    except EtherscanError as e:
        print(str(e), file=sys.stderr)
        return 2

    if args.print_stats:
        print(f"nodes={g.number_of_nodes()} edges={g.number_of_edges()}")

    if args.out_graphml:
        nx.write_graphml(g, args.out_graphml)

    if args.out_edges_csv:
        df = pd.DataFrame(edges_to_rows(g))
        df.to_csv(args.out_edges_csv, index=False)

    if args.out_dot:
        write_dot(g, args.out_dot, title=f"trace:{args.start}")

    if args.out_html:
        write_html_simple(g, args.out_html, title=f"trace:{args.start}")

    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.cmd == "trace":
        return cmd_trace(args)

    raise SystemExit(f"Unknown command: {args.cmd}")

