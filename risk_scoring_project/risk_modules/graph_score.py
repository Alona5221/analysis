from __future__ import annotations

from collections import defaultdict


def compute_graph_scores(nodes_df, edges_df, config):
    ew = config["scoring"]["edge_weights"]
    factor = config["scoring"]["graph_neighbor_factor"]
    single_max = config["scoring"]["single_neighbor_max_contribution"]
    type_caps = {"ResolvesTo":15, "SslCertSan":15, "Subdomain":10, "PlatformRecommend":8}
    base_map = dict(zip(nodes_df["Id"], nodes_df["BaseRiskScore"]))
    by_node = defaultdict(lambda: defaultdict(float))
    for _, e in edges_df.iterrows():
        rt = e.get("RelationType")
        if rt not in ew:
            continue
        for a,b in [(e.get("FromNodeId"), e.get("ToNodeId")), (e.get("ToNodeId"), e.get("FromNodeId"))]:
            nbs = float(base_map.get(b,0) or 0)
            c = min(nbs * ew[rt] * factor, single_max)
            by_node[a][rt] += c
    graph = {}
    for nid, d in by_node.items():
        s = sum(min(v, type_caps.get(k, 0)) for k,v in d.items())
        graph[nid] = min(s, config["scoring"].get("max_graph_score",25))
    return graph
