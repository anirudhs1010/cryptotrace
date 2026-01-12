from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Optional

import networkx as nx


def write_dot(g: nx.DiGraph, path: str, *, title: str = "trace") -> None:
    """
    Write a Graphviz DOT file without requiring pydot.
    Render with:
      dot -Tpng out.dot -o out.png
      dot -Tsvg out.dot -o out.svg
    """
    p = Path(path)
    lines: list[str] = []
    lines.append(f'digraph "{_dot_escape(title)}" {{')
    lines.append("  rankdir=LR;")
    lines.append('  node [shape=box, style="rounded,filled", fillcolor="#f7f7f7"];')
    lines.append('  edge [color="#4c78a8"];')

    # Nodes
    for n in g.nodes():
        lines.append(f'  "{_dot_escape(str(n))}";')

    # Edges with label
    for u, v, d in g.edges(data=True):
        asset = str(d.get("asset", ""))
        value = str(d.get("value", ""))
        kind = str(d.get("kind", ""))
        label = f"{value} {asset}".strip()
        if kind:
            label = f"{label}\\n{kind}"
        lines.append(
            f'  "{_dot_escape(str(u))}" -> "{_dot_escape(str(v))}" [label="{_dot_escape(label)}"];'
        )

    lines.append("}")
    p.write_text("\n".join(lines), encoding="utf-8")


def write_html_simple(g: nx.DiGraph, path: str, *, title: str = "trace") -> None:
    """
    Write an interactive HTML visualization using vis-network via CDN (no Python deps).
    """
    nodes = [{"id": str(n), "label": str(n)} for n in g.nodes()]
    edges = []
    for u, v, d in g.edges(data=True):
        asset = str(d.get("asset", ""))
        value = str(d.get("value", ""))
        kind = str(d.get("kind", ""))
        label = f"{value} {asset}".strip()
        edges.append(
            {
                "from": str(u),
                "to": str(v),
                "label": label,
                "title": f"{label} ({kind})".strip(),
                "arrows": "to",
            }
        )

    # Use CDN for vis-network; when offline, the HTML will load but won't render until JS is available.
    html_doc = f"""<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <title>{html.escape(title)}</title>
    <style>
      body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial; margin: 0; }}
      #mynetwork {{ width: 100vw; height: 100vh; border: 1px solid #eee; }}
    </style>
    <script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
  </head>
  <body>
    <div id="mynetwork"></div>
    <script>
      const nodes = new vis.DataSet({json.dumps(nodes)});
      const edges = new vis.DataSet({json.dumps(edges)});
      const container = document.getElementById("mynetwork");
      const data = {{ nodes, edges }};
      const options = {{
        layout: {{ improvedLayout: true }},
        physics: {{ stabilization: true }},
        edges: {{ smooth: false }},
      }};
      new vis.Network(container, data, options);
    </script>
  </body>
</html>
"""
    Path(path).write_text(html_doc, encoding="utf-8")


def write_html_pyvis(g: nx.DiGraph, path: str, *, notebook: bool = False) -> None:
    """
    Write an interactive HTML visualization using pyvis (optional dependency).
    Install: pip install pyvis
    """
    try:
        from pyvis.network import Network  # type: ignore
    except Exception as e:  # pragma: no cover
        raise RuntimeError("pyvis is not installed. Run: pip install pyvis") from e

    net = Network(height="800px", width="100%", directed=True, notebook=notebook)
    net.barnes_hut()

    for n in g.nodes():
        net.add_node(str(n), label=str(n))

    for u, v, d in g.edges(data=True):
        asset = str(d.get("asset", ""))
        value = str(d.get("value", ""))
        kind = str(d.get("kind", ""))
        title = html.escape(f"{value} {asset} ({kind})".strip())
        net.add_edge(str(u), str(v), title=title, label=f"{value} {asset}".strip())

    # `Network.show()` sometimes forces notebook=True internally; write_html is more reliable for CLI usage.
    net.write_html(path, open_browser=False, notebook=False)


def _dot_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')

