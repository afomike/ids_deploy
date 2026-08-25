# NetSentry — AI-Powered Intrusion Detection System

A Flask web application that deploys your trained **TabNet-selected + DNN classifier**
(trained on CICIDS2017) for real-time network-traffic threat classification, matching
the architecture described in your report: CSV upload or manual feature entry → preprocessing →
DNN prediction → result displayed in the browser.

## What's included

```
ids_deploy/
├── app.py               # Flask routes (auth, UI, dashboard, alerts, JSON API)
├── models.py             # SQLAlchemy models: User, Submission, Alert, SystemLog
├── init_db.py             # Creates the SQLite DB + a default admin user
├── inference.py            # Loads model artifacts, runs predictions
├── model_def.py             # PyTorch DNN architecture (matches dnn_model.pt)
├── feature_groups.py         # Groups the 30 features into categories for the UI
├── model/
│   ├── dnn_model.pt              # Trained DNN weights (state_dict)
│   ├── scaler.joblib              # StandardScaler fit on the 30 selected features
│   ├── label_encoder.joblib       # Maps class index -> class name
│   ├── selected_features.json     # The 30 TabNet-selected feature names, in order
│   └── metadata.json              # input_dim, num_classes, class names
├── templates/
│   ├── login.html         # Sign-in page
│   ├── index.html          # Manual entry + CSV upload UI (grouped feature fields)
│   ├── result.html          # Prediction result / verdict page
│   ├── dashboard.html        # Submission/alert stats overview
│   └── alerts.html            # Alert list with severity filter + acknowledge
├── static/style.css
├── requirements.txt
├── Dockerfile
└── netsentry.db          # SQLite database (created by init_db.py, not included in this zip)
```

Note: the TabNet model itself (`tabnet_feature_selector.zip`) was only used **offline**
during training to pick the 30 most informative features out of the original CICIDS2017
feature set. It isn't needed at inference time — the DNN takes those 30 features directly,
which is why it's not included in this deployment package.

## Run it locally

This project requires **Python 3.11**. Do not use the system's default `python`
command until you have verified that it points to Python 3.11. The pinned
`torch==2.3.1` dependency may not install on newer Python versions.

### Windows (PowerShell)

Install Python 3.11 first, making sure the Python launcher (`py`) is installed.
Then create a fresh virtual environment explicitly with 3.11:

```powershell
cd ids_deploy
py -3.11 -m venv venv311
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv311\Scripts\Activate.ps1

# Both checks must report Python 3.11.x and the venv311 path.
python --version
python -c "import sys; print(sys.executable)"

python -m pip install --upgrade pip
python -m pip install --timeout 300 -r requirements.txt

# Creates netsentry.db and a default admin account (admin / changeme123)
python init_db.py
python app.py
```

If `py -3.11` cannot be found, install Python 3.11 and reopen PowerShell. You
can see all Python installations detected by the launcher with:

```powershell
py --list
```

Always use `python -m pip` after activating the environment. It guarantees that
packages are installed into the same Python 3.11 interpreter that runs the app.

### macOS or Linux

Install Python 3.11, then call it by version when creating the environment:

```bash
cd ids_deploy
python3.11 -m venv venv311
source venv311/bin/activate

# Both checks must report Python 3.11.x and the venv311 path.
python --version
python -c 'import sys; print(sys.executable)'

python -m pip install --upgrade pip
python -m pip install --timeout 300 -r requirements.txt
python init_db.py
python app.py
```

If `python3.11` is unavailable, install Python 3.11 through your operating
system package manager, then repeat these commands. Do not reuse a virtual
environment created with another Python version; delete it and recreate it with
`py -3.11` or `python3.11`.

Alternatively, run the included Docker image, which is based on Python 3.11.

Open **http://localhost:5000** — you'll land on the login page. New analysts can
click **Register** to create their own account (username + password, 8-char minimum);
there's also a default admin account (`admin` / `changeme123` — **change this
password**) created by `init_db.py`.

Every prediction route — manual entry, CSV upload, the dashboard, alerts, and the
`/api/predict` JSON endpoint — requires an authenticated session. There is no
anonymous/public prediction path.

Once signed in you can:
- Fill in the 30 feature fields (grouped into Packet Counts, Packet Size, Timing,
  Flags, and Rates) manually and click **Classify Flow**
- Upload a CSV where each row is a traffic flow (columns named after the feature list)
- Check the **Dashboard** for submission volume and a breakdown of traffic classes
- Check **Alerts** for every non-benign detection, filterable by severity, with an
  acknowledge action
- POST JSON directly to `/api/predict` **while authenticated** (reuse the session
  cookie from `/login`, or call it from a browser session already signed in):

```bash
curl -X POST http://localhost:5000/api/predict \
  -H "Content-Type: application/json" \
  -d '{"features": {"min_seg_size_forward": 20, "Fwd Packet Length Mean": 88.4, ...}}'
```

or for batches:

```json
{"rows": [{"feature1": 1.2, "...": "..."}, {"feature1": 3.4, "...": "..."}]}
```

Any features you omit default to `0.0` — for real evaluation, provide all 30 columns
listed in `model/selected_features.json`.

## Running in production (not the dev server)

The built-in Flask dev server (`python3 app.py`) is fine for testing, but for anything
real-world, use gunicorn (already in `requirements.txt`):

```bash
gunicorn --bind 0.0.0.0:5000 --workers 2 --timeout 60 app:app
```

## Deploy with Docker

```bash
docker build -t netsentry-ids .
docker run -p 5000:5000 netsentry-ids
```

## Deploy to a cloud platform

This app is a standard Flask + gunicorn service, so it works on most PaaS providers
with minimal changes:

- **Render / Railway**: connect your repo, set the start command to
  `gunicorn --bind 0.0.0.0:$PORT app:app`, and it will build from `requirements.txt`.
- **Fly.io / any Docker host**: use the included `Dockerfile` directly
  (`fly launch`, then `fly deploy`).
- **AWS/GCP/Azure**: the Dockerfile can be pushed to ECR/Artifact Registry/ACR and run
  on ECS Fargate, Cloud Run, or App Service respectively. Cloud Run is the simplest of
  these — it builds directly from the Dockerfile and only charges for active requests.

Wherever you deploy, make sure the platform allows a **~250MB** container image size
(PyTorch is the largest dependency) and gives the container at least 512MB RAM.

## Database

SQLite (via Flask-SQLAlchemy) stores everything the report's "Database Management
System" section called for:

| Table | Purpose |
|---|---|
| `users` | Analyst accounts (hashed passwords, role) |
| `submissions` | Every flow submitted (manual, CSV row, or API call), its raw features, and the model's prediction |
| `alerts` | One row per non-benign detection, with a severity tier (critical/high/medium/low) and an acknowledged flag |
| `system_logs` | Login/logout, registration, submissions, and alert-acknowledgment events, each timestamped |

### Severity is confidence-adjusted

Each attack class has a base severity (e.g. `DDoS` → high, `Heartbleed` → critical).
A prediction's actual alert severity is that base tier, adjusted down if the model
wasn't very confident:

- **≥ 75% confidence** — base severity as-is
- **50–75% confidence** — dropped one tier (e.g. high → medium)
- **< 50% confidence** — dropped two tiers (e.g. high → low)

Nothing drops below `low` — a non-benign call always raises *some* alert so a low-confidence
edge case doesn't silently disappear, but it's deprioritized under confident detections
in triage. See `confidence_adjusted_severity()` in `models.py` if you want to tune the thresholds.

The DB file (`netsentry.db`) is created by `init_db.py` and lives next to `app.py` —
back it up or swap the `SQLALCHEMY_DATABASE_URI` in `app.py` for Postgres/MySQL if you
outgrow SQLite (the report also lists MySQL as an option; the model code doesn't change,
only that connection string would).

## Important notes on the current model

- The 15 classes include a garbled character in three attack names
  (`Web Attack � Brute Force/Sql Injection/XSS`) — this comes from an encoding issue in the
  original CICIDS2017 label file, carried through into `label_encoder.joblib`. It's cosmetic
  and doesn't affect classification, but you may want to re-fit the label encoder with
  clean strings if you want tidy labels shown to end users.
- The scaler expects features in **exactly** the order in `selected_features.json`.
  If your traffic-capture pipeline (e.g. CICFlowMeter output) uses different column names,
  map them to this list before calling `/api/predict`.
- This is a research/demo-grade deployment (single process, no auth, no rate limiting,
  no persistent logging/database). Before exposing it beyond a lab environment, add
  authentication, input validation limits, and a proper logging/alerting layer — the kind
  of "operationalization" work your literature review notes is still an open challenge
  for AI-based NIDS in general.
