# Deploy SchoolSphere

SchoolSphere is a FastAPI + SQLite prototype. It seeds demo users, linked families, and class rosters at startup. Use Python 3.10+ (3.12 recommended).

## Configuration

- `PORT`: HTTP listen port; defaults to `8000` locally and is read from the platform in production.
- `SECRET`: a long, random value used to HMAC-hash bearer session tokens. Set it in the deployment environment and keep it stable across restarts. The built-in development fallback is not suitable for production.
- `SCHOOL_DB_PATH`: optional SQLite file path. For persistent data, point this into a mounted persistent volume; the default `school.db` beside `app.py` is ephemeral on many hosting services.

The app automatically initializes its schema and inserts any missing demo accounts/classes at startup. All demo logins use `demo123`; change or remove demo credentials before using this prototype with real users. This app is a demo, not a production student-record system.

## Render

1. Create a **Web Service** from the repository and set the root directory to this project if it is in a monorepo.
2. Choose the Python runtime.
3. Set the build command to `pip install -r requirements.txt`.
4. Set the start command to `uvicorn app:app --host 0.0.0.0 --port $PORT`.
5. Add a `SECRET` environment variable containing a securely generated random string. Render provides `PORT` automatically.
6. If database changes must survive deploys/restarts, attach a persistent disk and set `SCHOOL_DB_PATH` to a file on its mount (for example `/var/data/school.db`). Without a disk, SQLite data can be lost when the service is replaced.

## Railway

1. Create a Railway project from the repository (or deploy the included Dockerfile).
2. Add a `SECRET` service variable. Railway supplies `PORT`.
3. To persist SQLite, add a volume mounted at `/data` and set `SCHOOL_DB_PATH=/data/school.db`.
4. Deploy. Railway will use the Procfile for a Python build or the Dockerfile when configured for Docker.

## Docker

Build the image from this directory:

```sh
docker build -t schoolsphere .
```

Run it with an explicit secret and a persistent data directory:

```sh
mkdir -p data
docker run --name schoolsphere --rm -p 8000:8000 \
  -e PORT=8000 \
  -e SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  -e SCHOOL_DB_PATH=/data/school.db \
  -v "$PWD/data:/data" schoolsphere
```

The portal is served at the host's port `8000`; API documentation is at `/docs`. Set the container `PORT` and matching published port mapping if you choose a different port.
