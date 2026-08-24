"""
SQLite-backed models: users, flow submissions, detected-threat alerts, and a
system event log — matching the "Database Management System" requirement
from the project report (users, network events, detected threats, alerts,
system records).
"""
import json
from datetime import datetime

from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

# Non-benign classes get an alert row + a severity tier for the dashboard.
SEVERITY_MAP = {
    "BENIGN": None,
    "Heartbleed": "critical",
    "Infiltration": "critical",
    "DDoS": "high",
    "DoS Hulk": "high",
    "DoS GoldenEye": "high",
    "DoS Slowhttptest": "high",
    "DoS slowloris": "high",
    "Bot": "high",
    "SSH-Patator": "medium",
    "FTP-Patator": "medium",
    "PortScan": "medium",
    "Web Attack \ufffd Sql Injection": "critical",
    "Web Attack \ufffd Brute Force": "medium",
    "Web Attack \ufffd XSS": "medium",
}

# Tiers ordered worst -> least severe. A low-confidence prediction gets
# downgraded so analysts can triage high-confidence hits first.
SEVERITY_TIERS = ["critical", "high", "medium", "low"]


def confidence_adjusted_severity(base_severity, confidence):
    """Downgrade a class's base severity when the model isn't very sure.

    >= 0.75 confidence: keep the base severity as-is.
    0.50-0.75 confidence: drop one tier (e.g. high -> medium).
    < 0.50 confidence: drop two tiers (e.g. high -> low).
    Never drops below 'low' — a non-benign call always raises *some* alert.
    """
    if base_severity is None:
        return None

    idx = SEVERITY_TIERS.index(base_severity)
    if confidence < 0.50:
        idx += 2
    elif confidence < 0.75:
        idx += 1

    idx = min(idx, len(SEVERITY_TIERS) - 1)
    return SEVERITY_TIERS[idx]


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="analyst")  # analyst | admin
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    submissions = db.relationship("Submission", backref="user", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Submission(db.Model):
    __tablename__ = "submissions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    mode = db.Column(db.String(10))  # manual | csv | api
    features_json = db.Column(db.Text)  # raw feature values submitted
    predicted_class = db.Column(db.String(80))
    confidence = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    alert = db.relationship("Alert", backref="submission", uselist=False)

    def features(self):
        return json.loads(self.features_json) if self.features_json else {}


class Alert(db.Model):
    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey("submissions.id"), nullable=False)
    class_name = db.Column(db.String(80))
    confidence = db.Column(db.Float)
    severity = db.Column(db.String(20))
    acknowledged = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class SystemLog(db.Model):
    __tablename__ = "system_logs"

    id = db.Column(db.Integer, primary_key=True)
    event_type = db.Column(db.String(40))  # login | logout | submission | error | acknowledge
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    details = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def log_event(event_type, user_id=None, details=""):
    entry = SystemLog(event_type=event_type, user_id=user_id, details=details)
    db.session.add(entry)
    db.session.commit()


def record_submission(mode, feature_dict, result, user_id=None):
    """Persist a submission and, if non-benign, create an alert row."""
    submission = Submission(
        user_id=user_id,
        mode=mode,
        features_json=json.dumps(feature_dict),
        predicted_class=result["predicted_class"],
        confidence=result["confidence"],
    )
    db.session.add(submission)
    db.session.flush()  # get submission.id before commit

    severity = SEVERITY_MAP.get(result["predicted_class"])
    severity = confidence_adjusted_severity(severity, result["confidence"])
    if severity:
        alert = Alert(
            submission_id=submission.id,
            class_name=result["predicted_class"],
            confidence=result["confidence"],
            severity=severity,
        )
        db.session.add(alert)

    db.session.commit()
    return submission
