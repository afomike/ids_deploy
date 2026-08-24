"""
Groups the 30 selected flow features into logical categories so the manual-entry
form reads as a real analyst tool rather than a flat wall of 30 inputs.
"""

FEATURE_GROUPS = [
    {
        "label": "Packet Counts",
        "features": [
            "Total Fwd Packets",
            "Subflow Bwd Packets",
            "act_data_pkt_fwd",
        ],
    },
    {
        "label": "Packet Size",
        "features": [
            "min_seg_size_forward",
            "Fwd Packet Length Mean",
            "Fwd Packet Length Min",
            "Bwd Packet Length Mean",
            "Bwd Packet Length Std",
            "Avg Bwd Segment Size",
            "Packet Length Mean",
            "Packet Length Std",
            "Average Packet Size",
            "Fwd Header Length.1",
        ],
    },
    {
        "label": "Timing / Inter-Arrival",
        "features": [
            "Idle Max",
            "Idle Mean",
            "Idle Std",
            "Bwd IAT Mean",
            "Bwd IAT Max",
            "Bwd IAT Std",
            "Flow IAT Max",
            "Fwd IAT Total",
            "Fwd IAT Mean",
            "Active Mean",
            "Active Max",
            "Active Min",
        ],
    },
    {
        "label": "Flags",
        "features": [
            "ACK Flag Count",
            "PSH Flag Count",
        ],
    },
    {
        "label": "Rates & Ratios",
        "features": [
            "Fwd Packets/s",
            "Bwd Packets/s",
            "Down/Up Ratio",
        ],
    },
]


def grouped_features(all_features):
    """Return FEATURE_GROUPS filtered/ordered to only include known features,
    plus an 'Other' bucket for anything not explicitly categorized."""
    known = set()
    groups = []
    for g in FEATURE_GROUPS:
        feats = [f for f in g["features"] if f in all_features]
        known.update(feats)
        if feats:
            groups.append({"label": g["label"], "features": feats})

    leftover = [f for f in all_features if f not in known]
    if leftover:
        groups.append({"label": "Other", "features": leftover})

    return groups
