# InfraTrack Pro — Complete Infrastructure Progress Intelligence Prototype

A multi-module Streamlit + SQLite academic project for bridging infrastructure project planning and field execution.

## Included functionality
- Login and demo role profiles (Admin, Project Manager, Site Engineer, Viewer)
- Project selector and project creation
- Schedule activity creation, editing and deletion
- Daily site quantity capture linked to scheduled activity IDs
- Site evidence/document upload and download
- Activity dependencies and interactive Gantt chart
- Planned vs actual progress dashboard and activity health indicators
- Transparent schedule variance and delay warning logic
- Simple completion-time projection from captured production history
- CSV schedule import, progress/update CSV export and generated PDF report
- Local SQLite persistence with demo project and sample data

## Run
1. Extract ZIP and open the folder in VS Code.
2. Open a terminal in the project folder.
3. Run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open `http://localhost:8501`.

## Demo accounts
| Role | Username | Password |
|---|---|---|
| Admin | admin | Admin123! |
| Project Manager | manager | Manager123! |
| Site Engineer | engineer | Engineer123! |
| Viewer | viewer | Viewer123! |

These credentials are for local demonstration only. Change them before deployment.

## Architecture
- `app.py`: Streamlit user interface and workflows
- `infra/db.py`: SQLite schema, database access and demo seed
- `infra/logic.py`: schedule-to-execution calculations and risk indicators
- `infra/auth.py`: demo authentication
- `infra/reports.py`: PDF report generator
- `evidence/`: uploaded field evidence
- `tests/`: basic automated logic tests

## Calculation rules
- Actual progress % = cumulative accepted reported quantity / planned quantity × 100 (capped at 100% for progress display).
- Planned progress % = elapsed time / planned duration × 100, bounded from 0% to 100%.
- Variance = actual % − planned % in percentage points.
- More than 10 pp behind = Delayed; 3–10 pp behind = At Risk; after planned finish and incomplete = Overdue.
- Completion-time estimate divides remaining quantity by average recorded daily production rate when at least two updates span more than one day.

## Important honest scope statement
This is a functional local prototype. It does not currently connect to live IoT devices, GPS, drones, Primavera P6, MS Project, BIM, ERP, or a cloud database. Evidence is uploaded by users, and the risk logic is rule-based rather than a trained predictive AI model. These are possible next-stage integrations and require real data, credentials, and deployment infrastructure.
