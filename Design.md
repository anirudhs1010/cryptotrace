# Design: Etherscan-based Currency Routing / Transaction Tracer

## Goal

Build a **currency routing tool (transaction tracer)** that treats Ethereum transfers as a graph traversal problem.

- **Nodes**: addresses
- **Edges**: directed transfers (from -> to) with **weights** (amount) and metadata (tx hash, block/time, type)
- **Traversal**: breadth-first search (BFS) across multiple hops with pruning to avoid explosion

Primary data source is **Etherscan API** (free tier: ~5 requests/sec).

## Data Sources (Etherscan)

Base URL (API v2): `https://api.etherscan.io/v2/api`

API v2 requires a `chainid` parameter (default used here is `chainid=1` for Ethereum mainnet).

### Normal Transactions (ETH)

- `module=account`
- `action=txlist`

Parameters (core):
- `address`
- `chainid=1`
- `startblock=0`
- `endblock=99999999`
- `sort=asc`
- `apikey`

### Internal Transactions (contract-triggered ETH)

- `module=account`
- `action=txlistinternal`

Used to avoid losing trails through smart contracts (e.g. swaps).

### ERC-20 Token Transfers

- `module=account`
- `action=tokentx`

Optional filters:
- `contractaddress`

## Graph / Traversal

Graph is a directed graph (`networkx.DiGraph`) where each transfer produces an edge with attributes:
- `value` (ETH or token amount)
- `hash` (tx hash)
- `blockNumber`, `timeStamp`
- `kind` (normal | internal | erc20)
- token metadata for ERC-20 (symbol/contract/decimals) when applicable

### BFS tracing

Queue items:
- `(address, depth)`

Traversal rules:
- Only follow **outgoing** transfers from the current address.
- **Depth-limited** (`max_depth`) to control exploration.
- **Visited** keys include tx identifiers (e.g. `(from, tx_hash, to, kind, logIndex)`), to reduce duplicate work.

### Pruning (Dust / Fanout control)

To prevent exponential growth:
- A configurable **minimum value threshold** (e.g. `min_value_eth=0.01`) is applied to edges.
- Optional cap on number of outgoing edges per address (top-N by value) can be added.

### Etherscan pagination constraints

Etherscan enforces a **result window cap** for paging (e.g. PageNo x Offset <= 10000). The tracer therefore:
- uses smaller page sizes by default
- caps per-address fetches via a configurable `max_txs_per_address`

## Attribution Heuristics ("Which incoming funds paid for which outgoing funds?")

Wallets aggregate funds; to attribute outflows to inflows, provide common heuristics:

- **FIFO** (first-in first-out): earliest deposits are assumed spent first (tax/common).
- **LIFO** (last-in first-out): most recent deposits spent first (edge forensic cases).
- **Haircut / Pro-rata taint**: if wallet is X% tainted, every outgoing is X% tainted (mixing/high-volume).

These are implemented as ledger-like attribution over chronological transfer events for a single address (per-asset).

## Professional considerations / extension hooks

- **Visualization / export**: export graphs as GraphML (e.g. open in Gephi), DOT (render with Graphviz), and optional interactive HTML (pyvis).
- **Labeling**: if destination is an exchange/mixer, traces often end. Provide hook points to attach labels (e.g., from Etherscan label APIs or local mapping).
- **Caching**: memoize address fetches to reduce API calls.
- **Rate limiting**: enforce <= 5 req/s (free tier).
- **Pagination**: Etherscan endpoints may paginate; client should iterate pages when needed.

