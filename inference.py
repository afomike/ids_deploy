"""
Loads the trained scaler, DNN classifier, and label encoder once at startup,
and exposes a predict() function used by the Flask app.
"""
import json
import os

import joblib
import numpy as np
import torch
import torch.nn.functional as F

from model_def import IDS_DNN

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(BASE_DIR, "model")

# ---- Load metadata & feature order ----
with open(os.path.join(MODEL_DIR, "metadata.json")) as f:
    METADATA = json.load(f)

with open(os.path.join(MODEL_DIR, "selected_features.json")) as f:
    SELECTED_FEATURES = json.load(f)

INPUT_DIM = METADATA["input_dim"]
NUM_CLASSES = METADATA["num_classes"]

# ---- Load scaler & label encoder ----
SCALER = joblib.load(os.path.join(MODEL_DIR, "scaler.joblib"))
LABEL_ENCODER = joblib.load(os.path.join(MODEL_DIR, "label_encoder.joblib"))

# ---- Load DNN model ----
_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
MODEL = IDS_DNN(input_dim=INPUT_DIM, num_classes=NUM_CLASSES)
state_dict = torch.load(
    os.path.join(MODEL_DIR, "dnn_model.pt"), map_location=_device
)
MODEL.load_state_dict(state_dict)
MODEL.to(_device)
MODEL.eval()


def get_feature_list():
    """Return the ordered list of feature names the model expects."""
    return SELECTED_FEATURES


def predict_batch(rows: list[dict]):
    """
    rows: list of dicts, each mapping feature_name -> value.
    Missing features are filled with 0.0.
    Returns a list of result dicts: {predicted_class, confidence, probabilities}
    """
    X = np.zeros((len(rows), INPUT_DIM), dtype=np.float32)
    for i, row in enumerate(rows):
        for j, feat in enumerate(SELECTED_FEATURES):
            try:
                X[i, j] = float(row.get(feat, 0.0))
            except (TypeError, ValueError):
                X[i, j] = 0.0

    X_scaled = SCALER.transform(X)
    X_tensor = torch.tensor(X_scaled, dtype=torch.float32).to(_device)

    with torch.no_grad():
        logits = MODEL(X_tensor)
        probs = F.softmax(logits, dim=1).cpu().numpy()

    pred_idx = probs.argmax(axis=1)
    pred_labels = LABEL_ENCODER.inverse_transform(pred_idx)
    class_names = list(LABEL_ENCODER.classes_)

    results = []
    for i in range(len(rows)):
        results.append({
            "predicted_class": str(pred_labels[i]),
            "confidence": float(probs[i][pred_idx[i]]),
            "probabilities": {
                class_names[k]: float(probs[i][k]) for k in range(len(class_names))
            },
        })
    return results


def predict_single(feature_dict: dict):
    return predict_batch([feature_dict])[0]
