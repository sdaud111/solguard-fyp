"""Defines optional PyTorch Geometric architectures and their graph pooling operations."""

from __future__ import annotations


def build_pyg_models():
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    from torch_geometric.nn import GATv2Conv, RGCNConv, global_max_pool, global_mean_pool

    def _pool_target_and_graph(h, batch, anchor_mask):
        g_mean = global_mean_pool(h, batch)
        g_max = global_max_pool(h, batch)
        if anchor_mask is not None and torch.any(anchor_mask):
            masked = h * anchor_mask.unsqueeze(-1).float()
            counts = global_mean_pool(anchor_mask.unsqueeze(-1).float(), batch) * (
                torch.bincount(batch, minlength=g_mean.size(0)).unsqueeze(-1).float().clamp(min=1.0)
            )
            summed = global_mean_pool(masked, batch) * (
                torch.bincount(batch, minlength=g_mean.size(0)).unsqueeze(-1).float().clamp(min=1.0)
            )
            a_pool = torch.where(counts > 0, summed / counts.clamp(min=1.0), g_mean)
        else:
            a_pool = g_mean
        return torch.cat([a_pool, g_mean, g_max], dim=-1)

    class HomogeneousGATv2(nn.Module):
        def __init__(
            self, in_dim: int = 4, hidden_dim: int = 64, heads: int = 4, dropout: float = 0.2
        ):
            super().__init__()
            self.conv1 = GATv2Conv(in_dim, hidden_dim // heads, heads=heads, dropout=dropout)
            self.conv2 = GATv2Conv(hidden_dim, hidden_dim // heads, heads=heads, dropout=dropout)
            self.head = nn.Sequential(
                nn.Linear(hidden_dim * 3, hidden_dim),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(hidden_dim, 1),
            )

        def forward(self, data, emb_table=None):
            x = F.gelu(self.conv1(data.x[:, :4], data.edge_index))
            x = F.gelu(self.conv2(x, data.edge_index))
            pooled = _pool_target_and_graph(x, data.batch, getattr(data, "anchor_mask", None))
            return self.head(pooled).squeeze(-1)

    class RelationalRGCN(nn.Module):
        def __init__(
            self,
            in_dim: int = 4,
            hidden_dim: int = 64,
            num_relations: int = 7,
            num_layers: int = 3,
            dropout: float = 0.2,
        ):
            super().__init__()
            self.proj = nn.Linear(in_dim, hidden_dim)
            self.convs = nn.ModuleList(
                [
                    RGCNConv(hidden_dim, hidden_dim, num_relations, num_bases=4)
                    for _ in range(num_layers)
                ]
            )
            self.norms = nn.ModuleList([nn.LayerNorm(hidden_dim) for _ in range(num_layers)])
            self.dropout = nn.Dropout(dropout)
            self.head = nn.Sequential(
                nn.Linear(hidden_dim * 3, hidden_dim),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(hidden_dim, 1),
            )

        def forward(self, data, emb_table=None):
            x = F.gelu(self.proj(data.x[:, :4]))
            for conv, norm in zip(self.convs, self.norms):
                res = x
                x = conv(x, data.edge_index, data.edge_type)
                x = self.dropout(F.gelu(norm(x))) + res
            pooled = _pool_target_and_graph(x, data.batch, getattr(data, "anchor_mask", None))
            return self.head(pooled).squeeze(-1)

    class SolGuardHybridRGCN(nn.Module):
        def __init__(
            self,
            semantic_dim: int = 768,
            struct_dim: int = 4,
            hidden_dim: int = 128,
            num_relations: int = 7,
            num_layers: int = 3,
            dropout: float = 0.25,
        ):
            super().__init__()
            self.sem_proj = nn.Sequential(nn.Linear(semantic_dim, hidden_dim - 16), nn.GELU())
            self.struct_proj = nn.Linear(struct_dim, 16)
            self.convs = nn.ModuleList(
                [
                    RGCNConv(hidden_dim, hidden_dim, num_relations, num_bases=4)
                    for _ in range(num_layers)
                ]
            )
            self.norms = nn.ModuleList([nn.LayerNorm(hidden_dim) for _ in range(num_layers)])
            self.dropout = nn.Dropout(dropout)
            self.head = nn.Sequential(
                nn.Linear(hidden_dim * 3, hidden_dim),
                nn.GELU(),
                nn.Dropout(dropout),
                nn.Linear(hidden_dim, 1),
            )

        def forward(self, data, emb_table=None):
            struct_x = data.x[:, :4]
            if emb_table is not None and hasattr(data, "node_text_id"):
                sem_x = emb_table[data.node_text_id].float()
            else:
                sem_x = data.x[:, 4:]
            x = torch.cat([self.struct_proj(struct_x), self.sem_proj(sem_x)], dim=-1)
            for conv, norm in zip(self.convs, self.norms):
                res = x
                x = conv(x, data.edge_index, data.edge_type)
                x = self.dropout(F.gelu(norm(x))) + res
            pooled = _pool_target_and_graph(x, data.batch, getattr(data, "anchor_mask", None))
            return self.head(pooled).squeeze(-1)

    return {
        "HomogeneousGATv2": HomogeneousGATv2,
        "RelationalRGCN": RelationalRGCN,
        "SolGuardHybridRGCN": SolGuardHybridRGCN,
    }
