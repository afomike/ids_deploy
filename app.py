import io
import json
import os
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import pandas as pd
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, Response
from flask_login import (
    LoginManager, login_user, logout_user, login_required, current_user,
)

from inference import get_feature_list, predict_batch, predict_single
from feature_groups import grouped_features
from live_feed import RecordedFlowSource, _RECORDED_FLOWS, generate_flow
from models import db, User, Submission, Alert, log_event, record_submission

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "netsentry.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"


@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/"):
        return jsonify({"error": "Authentication required. Log in and reuse the session cookie."}), 401
    return redirect(url_for("login"))


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


FEATURES = get_feature_list()
FEATURE_GROUPS = grouped_features(FEATURES)


# ---------------------------------------------------------------- Auth ----

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not username or not password:
            flash("Username and password are required.", "error")
        elif password != confirm:
            flash("Passwords do not match.", "error")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
        elif User.query.filter_by(username=username).first():
            flash("That username is already taken.", "error")
        else:
            user = User(username=username, role="analyst")
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            log_event("register", user_id=user.id, details=f"new account '{username}' registered")
            flash("Account created — sign in below.", "success")
            return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            login_user(user)
            log_event("login", user_id=user.id, details=f"user '{username}' logged in")
            return redirect(url_for("index"))

        log_event("login_failed", details=f"failed login attempt for '{username}'")
        flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    log_event("logout", user_id=current_user.id, details=f"user '{current_user.username}' logged out")
    logout_user()
    return redirect(url_for("login"))


# ------------------------------------------------------------- Classify ----

@app.route("/", methods=["GET"])
@login_required
def index():
    return render_template("index.html", feature_groups=FEATURE_GROUPS, active="classify")


@app.route("/predict/manual", methods=["POST"])
@login_required
def predict_manual():
    feature_dict = {feat: request.form.get(feat, "0") for feat in FEATURES}
    result = predict_single(feature_dict)
    record_submission("manual", feature_dict, result, user_id=current_user.id)
    log_event("submission", user_id=current_user.id,
              details=f"manual submission -> {result['predicted_class']}")
    return render_template("result.html", results=[result], mode="manual", active="classify")


@app.route("/predict/csv", methods=["POST"])
@login_required
def predict_csv():
    file = request.files.get("csv_file")
    if not file or file.filename == "":
        return render_template("index.html", feature_groups=FEATURE_GROUPS, error="No file selected.", active="classify")

    try:
        df = pd.read_csv(io.BytesIO(file.read()))
    except Exception as e:
        return render_template("index.html", feature_groups=FEATURE_GROUPS, error=f"Could not read CSV: {e}", active="classify")

    missing = [f for f in FEATURES if f not in df.columns]
    rows = df.to_dict(orient="records")
    results = predict_batch(rows)

    for row, result in zip(rows, results):
        record_submission("csv", row, result, user_id=current_user.id)

    log_event("submission", user_id=current_user.id,
              details=f"CSV upload ({len(rows)} rows) from '{file.filename}'")

    return render_template(
        "result.html", results=results, mode="csv",
        row_count=len(rows), missing_features=missing, active="classify",
    )


@app.route("/api/predict", methods=["POST"])
@login_required
def api_predict():
    """JSON API endpoint: POST {"features": {...}} or {"rows": [{...}, ...]}.
    Requires an authenticated session (e.g. a logged-in browser, or a client
    that first calls /login and reuses the session cookie)."""
    data = request.get_json(force=True, silent=True) or {}

    if "rows" in data:
        results = predict_batch(data["rows"])
        for row, result in zip(data["rows"], results):
            record_submission("api", row, result, user_id=current_user.id)
    elif "features" in data:
        results = [predict_single(data["features"])]
        record_submission("api", data["features"], results[0], user_id=current_user.id)
    else:
        return jsonify({"error": "Provide 'features' (single row) or 'rows' (list of rows)."}), 400

    log_event("submission", user_id=current_user.id, details=f"API submission ({len(results)} row(s))")
    return jsonify({"results": results})


# ----------------------------------------------------------- Live Feed ----

@app.route("/live")
@login_required
def live():
    return render_template("live.html", active="live")


@app.route("/live/stream")
@login_required
def live_stream():
    """Server-Sent Events endpoint: pushes one classified flow every ~1.5-2.5s.

    Recorded mode replays bundled flow records through the exact same
    predict_single() used by the manual-entry and CSV paths. Synthetic mode
    remains available when no replay data is present or for stress demos.
    """
    persist = request.args.get("persist") == "1"
    source_mode = request.args.get("source", "recorded")
    user_id = current_user.id
    replay = RecordedFlowSource() if source_mode == "recorded" and _RECORDED_FLOWS else None

    def event_stream():
        while True:
            feature_dict, meta = replay.next_flow() if replay else generate_flow()
            result = predict_single(feature_dict)

            if persist:
                with app.app_context():
                    record_submission("live", feature_dict, result, user_id=user_id)

            payload = {
                "direction": meta["direction"],
                "src": meta["src"],
                "dst": meta["dst"],
                "ts": meta["ts"],
                "predicted_class": result["predicted_class"],
                "confidence": result["confidence"],
                "source": meta["source"],
            }
            yield f"data: {json.dumps(payload)}\n\n"
            time.sleep(random_interval())

    response = Response(event_stream(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response


def random_interval():
    import random
    return random.uniform(1.2, 2.4)


# ------------------------------------------------------------ Dashboard ----

@app.route("/dashboard")
@login_required
def dashboard():
    total_submissions = Submission.query.count()
    total_alerts = Alert.query.count()
    unacknowledged = Alert.query.filter_by(acknowledged=False).count()

    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)
    recent_submissions = Submission.query.filter(Submission.created_at >= since).count()

    class_counts = Counter(s.predicted_class for s in Submission.query.all())
    top_classes = class_counts.most_common(8)

    recent_alerts = Alert.query.order_by(Alert.created_at.desc()).limit(10).all()

    return render_template(
        "dashboard.html",
        total_submissions=total_submissions,
        total_alerts=total_alerts,
        unacknowledged=unacknowledged,
        recent_submissions=recent_submissions,
        top_classes=top_classes,
        recent_alerts=recent_alerts,
        active="dashboard",
    )


@app.route("/alerts")
@login_required
def alerts():
    severity_filter = request.args.get("severity")
    query = Alert.query
    if severity_filter:
        query = query.filter_by(severity=severity_filter)
    all_alerts = query.order_by(Alert.created_at.desc()).limit(200).all()
    return render_template("alerts.html", alerts=all_alerts, severity_filter=severity_filter, active="alerts")


@app.route("/alerts/<int:alert_id>/acknowledge", methods=["POST"])
@login_required
def acknowledge_alert(alert_id):
    alert = db.session.get(Alert, alert_id)
    if alert:
        alert.acknowledged = True
        db.session.commit()
        log_event("acknowledge", user_id=current_user.id,
                  details=f"acknowledged alert #{alert_id} ({alert.class_name})")
    return redirect(url_for("alerts"))


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "num_features": len(FEATURES)})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    # threaded=True so the /live SSE connection doesn't block other requests
    # (gunicorn workers handle this fine already; this only matters for the
    # built-in dev server used here).
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
