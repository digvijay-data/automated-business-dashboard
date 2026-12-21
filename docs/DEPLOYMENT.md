# Deployment

Pick one way to run the morning job. All of them call the same command:
`bizpulse daily` (pull the last `lookback_days`, rebuild marts, run checks, send the report).

## Option A: Docker Compose (recommended for a client server / VPS)

```bash
cp .env.example .env          # fill credentials, set POSTGRES_PASSWORD
docker compose up -d          # Postgres + scheduler + dashboard on :8501
docker compose run --rm scheduler bizpulse backfill --start 2026-01-01 --end 2026-12-20
```

The `scheduler` service runs `bizpulse schedule`, which fires every day at the time in
`config.yaml` (`schedule.hour` / `minute`, in `timezone`). Power BI connects to port 5432
with a read-only user (see `powerbi/README.md`).

## Option B: cron or systemd on any Linux box

```bash
python -m venv /opt/bizpulse/.venv
/opt/bizpulse/.venv/bin/pip install -r requirements.txt && /opt/bizpulse/.venv/bin/pip install -e . --no-deps
```

- cron: copy the line in `deploy/crontab.example`
- systemd: copy `deploy/bizpulse.service` and `deploy/bizpulse.timer` to `/etc/systemd/system/`, then
  `systemctl enable --now bizpulse.timer`

## Option C: GitHub Actions (no server)

`.github/workflows/daily-report.yml` runs `bizpulse daily` on demand. Add the `.env`
values as repository secrets, use a hosted PostgreSQL (Neon, Supabase, RDS) for
`DATABASE_URL`, then uncomment the `schedule:` block.

## Dashboard

- Streamlit Community Cloud: New app > this repo > `app/streamlit_app.py`, Python 3.12.
  With no secrets it runs in demo mode. For a client, add `DATABASE_URL` as a secret and
  protect the app with Streamlit's viewer authentication.
- Or the `dashboard` service in Docker Compose behind a reverse proxy with basic auth.

## Monitoring

Every run is written to `etl_runs` and its checks to `dq_results` (visible on the
Pipeline health page). If a run fails a check, the email starts with a data warning.
