## somecryptothing: Ethereum transaction tracer (Etherscan)

This is a small **currency routing / transaction tracing** CLI that:

- pulls transfers from **Etherscan** (normal txs, internal txs, optional ERC-20 transfers)
- builds a directed graph of flows
- performs a **BFS** to a configurable depth with **dust pruning**
- can export the graph and (optionally) compute simple attribution via FIFO/LIFO/Haircut

### Setup

Create a virtualenv and install:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Set your Etherscan key:

```bash
export ETHERSCAN_API_KEY="YOUR_KEY"
```

### Trace ETH (normal + internal)

```bash
python -m tracer trace \
  --start 0x742d35Cc6634C0532925a3b844Bc454e4438f44e \
  --chain-id 1 \
  --max-depth 2 \
  --min-value-eth 0.01 \
  --include-internal
```

### Trace ERC-20 transfers

```bash
python -m tracer trace \
  --start 0x742d35Cc6634C0532925a3b844Bc454e4438f44e \
  --chain-id 1 \
  --max-depth 2 \
  --include-erc20 \
  --min-token-value 1.0
```

### Export

```bash
python -m tracer trace \
  --start 0x... \
  --chain-id 1 \
  --max-depth 2 \
  --include-internal \
  --out-graphml out.graphml \
  --out-edges-csv out_edges.csv
```

### Visualize

#### Option A: Graphviz (no extra Python deps)

```bash
python -m tracer trace --start 0x... --chain-id 1 --max-depth 2 --include-internal --out-dot out.dot
dot -Tpng out.dot -o out.png
open out.png
```

#### Option B: Interactive HTML (no extra Python deps)

```bash
python -m tracer trace --start 0x... --chain-id 1 --max-depth 2 --include-internal --out-html out.html
open out.html
```
