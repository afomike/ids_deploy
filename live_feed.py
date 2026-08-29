"""
Live traffic simulator for the /live demo view.

IMPORTANT — what this actually does: NetSentry's model classifies pre-extracted
flow features (30 numeric columns), the same as the CSV-upload and manual-entry
paths. This module does NOT sniff real packets off the network. It generates
synthetic flow-feature vectors sampled around the distribution the model was
trained on (using the fitted scaler's mean/std per feature), so the /live page
can demonstrate the classification pipeline running continuously on a stream of
flows — data "coming in" and "going out" — the way it would against a real
flow-capture feed (e.g. CICFlowMeter output) piped into the same predict_batch()
function. Swap generate_flow() for a real capture source later without touching
the rest of the pipeline.
"""
import csv
import os
import random
import time
from itertools import cycle

import numpy as np

from inference import SELECTED_FEATURES, SCALER

_MEAN = SCALER.mean_
_SCALE = SCALER.scale_
_rng = np.random.default_rng()
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPLAY_FILES = ("test_cases_7.csv", "sample_flows.csv")

# Cosmetic only — gives each simulated flow a plausible-looking endpoint pair
# so the live table reads like real traffic. Not derived from any real capture.
_LOCAL_HOSTS = [f"192.168.1.{n}" for n in (10, 12, 14, 21, 30, 42)]
_REMOTE_HOSTS = [
    "104.18.32.7", "172.217.170.78", "13.107.42.14", "151.101.65.69",
    "203.0.113.44", "198.51.100.23", "192.0.2.88", "34.117.59.81",
]
_PORTS = [443, 443, 443, 80, 22, 21, 3389, 8080, 53]


def _load_recorded_flows():
    """Load captured flow features once, preserving the model feature names."""
    recorded = []
    for filename in _REPLAY_FILES:
        replay_file = os.path.join(_BASE_DIR, filename)
        if not os.path.exists(replay_file):
            continue
        with open(replay_file, newline="", encoding="utf-8") as flow_file:
            rows = csv.DictReader(flow_file)
            recorded.extend(
                (
                    {feature: row.get(feature, "0") for feature in SELECTED_FEATURES},
                    filename,
                )
                for row in rows
            )
    return recorded


_RECORDED_FLOWS = _load_recorded_flows()


class RecordedFlowSource:
    """Replay bundled flow records as a continuous, inspectable feed."""

    def __init__(self):
        self._flows = cycle(_RECORDED_FLOWS)

    def next_flow(self):
        feature_dict, filename = next(self._flows)
        direction = random.choice(["inbound", "outbound"])
        src = random.choice(_REMOTE_HOSTS if direction == "inbound" else _LOCAL_HOSTS)
        dst = random.choice(_LOCAL_HOSTS if direction == "inbound" else _REMOTE_HOSTS)
        return feature_dict, {
            "direction": direction,
            "src": f"{src}:{random.choice(_PORTS)}",
            "dst": f"{dst}:{random.choice(_PORTS)}",
            "ts": time.time(),
            "source": filename,
        }


def generate_flow(spike_prob: float = 0.30):
    """Return (feature_dict, meta) for one synthetic flow.

    spike_prob controls how often we generate an out-of-distribution flow
    (higher packet rates / longer idle times / larger payloads) — these are
    the ones the model is more likely to flag as non-benign, so the demo
    isn't 100% BENIGN the whole time.
    """
    spiky = _rng.random() < spike_prob
    factor = _rng.uniform(1.5, 4.0) if spiky else _rng.uniform(0.15, 0.6)
    vals = _MEAN + _rng.normal(0, 1, len(_MEAN)) * _SCALE * factor
    vals = np.clip(vals, 0, None)
    feature_dict = dict(zip(SELECTED_FEATURES, vals.tolist()))

    direction = random.choice(["inbound", "outbound"])
    src = random.choice(_REMOTE_HOSTS if direction == "inbound" else _LOCAL_HOSTS)
    dst = random.choice(_LOCAL_HOSTS if direction == "inbound" else _REMOTE_HOSTS)

    meta = {
        "direction": direction,
        "src": f"{src}:{random.choice(_PORTS)}",
        "dst": f"{dst}:{random.choice(_PORTS)}",
        "ts": time.time(),
        "source": "synthetic flow generator",
    }
    return feature_dict, meta
