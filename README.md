# EduTrack — Student Management System

Flask-based student & staff portal with live Server-Sent Events (SSE) updates and Docker deployment configuration for Railway.

## Deploy on Railway (Docker, No External DB — Fresh Data on Restart)

By default, the Docker container runs with an embedded SQLite database at `/tmp/edutrack.db` (`RESET_DB_ON_START=true`) — similar to an H2 database. **No external PostgreSQL service is required**, and every time the server restarts or redeploys, the database resets to a fresh state with the default starter accounts.

1. In [Railway](https://railway.app), create a **New Project** -> **Deploy from GitHub repo** (`Preethika007/student-management-system-1`).
2. Railway detects `Dockerfile` and `railway.toml` automatically.
3. *(Optional)* In **Variables**, set:
   - `SECRET_KEY` = a strong random string
   - `STAFF_CODE` = your private staff registration code (default: `EDU-STAFF-2026`)
4. Railway builds and starts the container and checks `/health`.

> If you ever want persistent data across restarts later, just attach a Railway PostgreSQL database and set `DATABASE_URL=${{Postgres.DATABASE_URL}}` (and remove `RESET_DB_ON_START`).

## Local Development

```bash
pip install -r requirements.txt
python app.py
```

By default without `DATABASE_URL`, the app uses local `edutrack.db` (SQLite) and listens on `http://127.0.0.1:5000` (or `http://0.0.0.0:$PORT`).

### Default Starter Accounts

- **Staff:** `staff@edutrack.com` / `staff123`
- **Student:** `student@edutrack.com` / `student123`
