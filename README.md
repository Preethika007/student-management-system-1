# EduTrack — Student Management System

Flask-based student & staff portal with real-time database persistence (Railway PostgreSQL or local SQLite), live Server-Sent Events (SSE) updates, and Docker deployment configuration.

## Deploy on Railway (Docker + PostgreSQL)

1. Push this repository to GitHub.
2. In [Railway](https://railway.app), create a **New Project** -> **Deploy from GitHub repo** (Railway will automatically detect `Dockerfile` and `railway.toml`).
3. Click **+ New** -> **Database** -> **Add PostgreSQL** in the same Railway project.
4. In your web service **Variables** tab, add:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (reference variable from the PostgreSQL service)
   - `SECRET_KEY` = a strong random string
   - `STAFF_CODE` = your private staff registration code (default: `EDU-STAFF-2026`)
5. Railway builds the Docker container, initializes all PostgreSQL tables automatically on startup, stores uploaded certificates/documents/photos in PostgreSQL (`stored_files`), and checks `/health`.

## Local Development

```bash
pip install -r requirements.txt
python app.py
```

By default without `DATABASE_URL`, the app uses local `edutrack.db` (SQLite) and listens on `http://127.0.0.1:5000` (or `http://0.0.0.0:$PORT`).

### Default Starter Accounts

- **Staff:** `staff@edutrack.com` / `staff123`
- **Student:** `student@edutrack.com` / `student123`
