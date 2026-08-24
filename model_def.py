"""
DNN architecture definition — must match the layer structure of dnn_model.pt exactly
(reconstructed from the saved state_dict: Linear/BatchNorm/ReLU/Dropout blocks).
"""
import torch.nn as nn


class IDS_DNN(nn.Module):
    def __init__(self, input_dim: int, num_classes: int, dropout: float = 0.3):
        super().__init__()
        self.network = nn.Sequential(
            nn.Linear(input_dim, 256),   # 0
            nn.BatchNorm1d(256),         # 1
            nn.ReLU(),                   # 2
            nn.Dropout(dropout),         # 3
            nn.Linear(256, 128),         # 4
            nn.BatchNorm1d(128),         # 5
            nn.ReLU(),                   # 6
            nn.Dropout(dropout),         # 7
            nn.Linear(128, 64),          # 8
            nn.ReLU(),                   # 9
            nn.Dropout(dropout),         # 10
            nn.Linear(64, num_classes),  # 11
        )

    def forward(self, x):
        return self.network(x)
