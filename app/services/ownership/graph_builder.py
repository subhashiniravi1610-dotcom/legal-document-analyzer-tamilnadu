"""
Ownership Relationship Graph Builder (Phase 6).
Constructs a NetworkX MultiDiGraph representing people/entities, property parcels,
ownership transactions, supporting records, and missing parent links, and renders
an interactive Plotly visualization.

NOTE: A graph connection documents recorded/extracted relationships only and MUST NOT
be interpreted as proof of legally valid title.
"""

from typing import Any, Dict, List, Optional
import networkx as nx
import plotly.graph_objects as go


NODE_COLORS = {
    "PERSON": "#2563EB",         # Blue
    "PARCEL": "#059669",         # Emerald
    "EVENT_TRANSFER": "#7C3AED", # Purple
    "EVENT_SUPPORT": "#64748B",  # Slate
    "MISSING_PARENT": "#DC2626", # Red
}


class OwnershipGraphBuilder:
    """Builds and serializes NetworkX ownership graphs and Plotly visualizations."""

    @classmethod
    def build_graph(
        cls,
        events: List[Dict[str, Any]],
        parent_links: List[Dict[str, Any]],
        missing_links: List[Dict[str, Any]],
        property_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build NetworkX graph and return serialized nodes, edges, and summary metrics."""
        G = nx.MultiDiGraph()

        # Default parcel node from property profile
        default_survey = (property_info or {}).get("survey_number") or "Unknown"
        default_subdiv = (property_info or {}).get("subdivision_number")
        default_parcel_label = f"Survey {default_survey}/{default_subdiv}" if default_subdiv else f"Survey {default_survey}"

        # Track event nodes by document_id
        doc_to_node: Dict[int, str] = {}

        for ev in events:
            doc_id = ev.get("document_id")
            ev_node = f"event_doc_{doc_id}"
            doc_to_node[doc_id] = ev_node

            is_transfer = bool(ev.get("is_ownership_transfer"))
            tx_type = ev.get("transaction_type", "DOCUMENT")
            reg_no = ev.get("registration_number") or ev.get("document_name")
            tx_date = ev.get("transaction_date") or "Undated"

            G.add_node(
                ev_node,
                node_type="EVENT_TRANSFER" if is_transfer else "EVENT_SUPPORT",
                label=f"{tx_type.replace('_', ' ').title()}\n({reg_no})",
                title=(
                    f"Document: {ev.get('document_name')}<br>"
                    f"Type: {tx_type}<br>"
                    f"Reg No: {reg_no}<br>"
                    f"Date: {tx_date}<br>"
                    f"Source Page: P.{ev.get('source_page') or 1}"
                ),
            )

            # Parcel node
            ev_survey = ev.get("survey_number") or default_survey
            parcel_key = f"parcel_{ev_survey}"
            parcel_label = f"Parcel: S.No {ev_survey}" if ev_survey != "Unknown" else default_parcel_label
            if not G.has_node(parcel_key):
                G.add_node(
                    parcel_key,
                    node_type="PARCEL",
                    label=parcel_label,
                    title=f"Property Parcel<br>Survey: {ev_survey}<br>Extent: {ev.get('extent') or 'N/A'}",
                )

            parcel_edge_type = "AFFECTS_PARCEL" if is_transfer else "SUPPORTS_RECORD_FOR"
            G.add_edge(ev_node, parcel_key, relation=parcel_edge_type)

            # Transferor / Previous Party nodes
            for name in ev.get("transferor_names") or []:
                p_node = f"person_{name.strip()}"
                if not G.has_node(p_node):
                    G.add_node(
                        p_node,
                        node_type="PERSON",
                        label=name.strip(),
                        title=f"Party: {name.strip()}",
                    )
                rel_label = "TRANSFEROR_OF" if is_transfer else "PARTY_IN"
                G.add_edge(p_node, ev_node, relation=rel_label)

            # Transferee / Holder nodes
            for name in ev.get("transferee_names") or []:
                p_node = f"person_{name.strip()}"
                if not G.has_node(p_node):
                    G.add_node(
                        p_node,
                        node_type="PERSON",
                        label=name.strip(),
                        title=f"Party: {name.strip()}",
                    )
                rel_label = "TRANSFEREE_TO" if is_transfer else "RECORDED_HOLDER_IN"
                G.add_edge(ev_node, p_node, relation=rel_label)

            # Other parties (e.g., Partition co-sharers, prior owners)
            for name in ev.get("other_party_names") or []:
                p_node = f"person_{name.strip()}"
                if not G.has_node(p_node):
                    G.add_node(
                        p_node,
                        node_type="PERSON",
                        label=name.strip(),
                        title=f"Other / Prior Party: {name.strip()}",
                    )
                G.add_edge(p_node, ev_node, relation="REFERENCED_IN")

        # Connected parent links
        for link in parent_links:
            p_id = link.get("parent_document_id")
            c_id = link.get("child_document_id")
            if p_id in doc_to_node and c_id in doc_to_node:
                G.add_edge(doc_to_node[p_id], doc_to_node[c_id], relation="PARENT_DEED_OF")

        # Missing parent links
        for ml in missing_links:
            if ml.get("issue_type") == "MISSING_PARENT_DOCUMENT":
                ref_no = ml.get("referenced_doc_number") or "Unknown"
                m_node = f"missing_{ref_no}"
                if not G.has_node(m_node):
                    G.add_node(
                        m_node,
                        node_type="MISSING_PARENT",
                        label=f"MISSING PARENT\nDoc {ref_no}",
                        title=f"Missing Parent Document: {ref_no}<br>Referenced in: {ml.get('source_document')} (P.{ml.get('source_page')})",
                    )
                c_id = ml.get("document_id")
                if c_id in doc_to_node:
                    G.add_edge(m_node, doc_to_node[c_id], relation="MISSING_PARENT_LINK")

        # Compute deterministic layout coordinates
        pos = nx.spring_layout(G, seed=42, k=1.6) if G.number_of_nodes() > 0 else {}

        nodes_out = []
        for nid, attrs in G.nodes(data=True):
            x, y = pos.get(nid, (0.0, 0.0))
            nodes_out.append({
                "id": nid,
                "node_type": attrs.get("node_type", "PERSON"),
                "label": attrs.get("label", nid),
                "title": attrs.get("title", nid),
                "x": float(x),
                "y": float(y),
            })

        edges_out = []
        for u, v, attrs in G.edges(data=True):
            edges_out.append({
                "source": u,
                "target": v,
                "relation": attrs.get("relation", "RELATED"),
            })

        return {
            "nodes": nodes_out,
            "edges": edges_out,
            "stats": {
                "total_nodes": G.number_of_nodes(),
                "total_edges": G.number_of_edges(),
                "person_nodes": sum(1 for n in nodes_out if n["node_type"] == "PERSON"),
                "parcel_nodes": sum(1 for n in nodes_out if n["node_type"] == "PARCEL"),
                "event_nodes": sum(1 for n in nodes_out if n["node_type"].startswith("EVENT_")),
                "missing_parent_nodes": sum(1 for n in nodes_out if n["node_type"] == "MISSING_PARENT"),
            },
            "legal_disclaimer": "Graph connections represent document-extracted relationships only and do NOT constitute proof of legally valid title.",
        }

    @classmethod
    def build_plotly_figure(cls, graph_data: Dict[str, Any]) -> go.Figure:
        """Render serialized graph_data into an interactive Plotly network figure."""
        nodes = graph_data.get("nodes") or []
        edges = graph_data.get("edges") or []
        node_pos = {n["id"]: (n["x"], n["y"]) for n in nodes}

        fig = go.Figure()

        # Edge traces
        edge_x: List[Optional[float]] = []
        edge_y: List[Optional[float]] = []
        mid_x: List[float] = []
        mid_y: List[float] = []
        mid_text: List[str] = []

        for e in edges:
            src, dst = e["source"], e["target"]
            if src in node_pos and dst in node_pos:
                x0, y0 = node_pos[src]
                x1, y1 = node_pos[dst]
                edge_x.extend([x0, x1, None])
                edge_y.extend([y0, y1, None])
                mid_x.append((x0 + x1) / 2.0)
                mid_y.append((y0 + y1) / 2.0)
                mid_text.append(e.get("relation", ""))

        fig.add_trace(
            go.Scatter(
                x=edge_x,
                y=edge_y,
                line=dict(width=1.5, color="#94A3B8"),
                hoverinfo="none",
                mode="lines",
                showlegend=False,
            )
        )

        # Edge label hover points
        if mid_x:
            fig.add_trace(
                go.Scatter(
                    x=mid_x,
                    y=mid_y,
                    mode="markers",
                    marker=dict(size=6, color="#CBD5E1", opacity=0.5),
                    text=mid_text,
                    hoverinfo="text",
                    showlegend=False,
                )
            )

        # Node traces grouped by node_type for clean legend
        legend_labels = {
            "PERSON": "Party / Person",
            "PARCEL": "Property Parcel",
            "EVENT_TRANSFER": "Ownership Transfer Deed",
            "EVENT_SUPPORT": "Supporting / Revenue Record",
            "MISSING_PARENT": "Missing Parent Document",
        }

        for ntype, legend_name in legend_labels.items():
            sub_nodes = [n for n in nodes if n["node_type"] == ntype]
            if not sub_nodes:
                continue
            fig.add_trace(
                go.Scatter(
                    x=[n["x"] for n in sub_nodes],
                    y=[n["y"] for n in sub_nodes],
                    mode="markers+text",
                    name=legend_name,
                    text=[n["label"] for n in sub_nodes],
                    textposition="top center",
                    hovertext=[n["title"] for n in sub_nodes],
                    hoverinfo="text",
                    marker=dict(
                        size=24 if ntype != "PERSON" else 20,
                        color=NODE_COLORS.get(ntype, "#475569"),
                        line=dict(width=2, color="#FFFFFF"),
                    ),
                )
            )

        fig.update_layout(
            title="Ownership Relationship & Transaction Graph (Document-Derived)",
            showlegend=True,
            hovermode="closest",
            margin=dict(b=20, l=20, r=20, t=50),
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            plot_bgcolor="#F8FAFC",
            height=540,
        )
        return fig
