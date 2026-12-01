# Warehouse Management API

A Django REST Framework backend for a 5×5 warehouse map, pallet loading and unloading, role-based access, shuttle status, and occupancy reporting. The API is intended for a React client and uses SQLite by default for local evaluation.

## Submission documentation

- API design: [DESIGN.md](DESIGN.md)
- AI usage disclosure: [AI_USAGE.md at the submitted UI revision](https://github.com/Revati-Firke/warehouse-management-ui/blob/decceedd8f5bad31097853cba25ed26e91bfb414/AI_USAGE.md)
- API setup instructions: [Local setup](#local-setup)

## Requirements

- Python 3.12 or newer
- pip

## Local setup

From the repository root, create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set environment variables in the current shell or your local environment. Django does not automatically load `.env`; `.env.example` documents the variables to configure. If `DJANGO_SECRET_KEY` is omitted, the process generates a random key for local use; set a persistent private value for deployments.

Run database migrations:

```powershell
python manage.py migrate --noinput
```

Set the three demo usernames and passwords in the environment, then seed data:

```powershell
$env:EVAL_ADMIN_USERNAME = "admin"
$env:EVAL_ADMIN_PASSWORD = "choose-a-local-password"
$env:EVAL_AUDITOR_USERNAME = "auditor"
$env:EVAL_AUDITOR_PASSWORD = "choose-a-local-password"
$env:EVAL_TECHNICIAN_USERNAME = "technician"
$env:EVAL_TECHNICIAN_PASSWORD = "choose-a-local-password"
python manage.py seed_demo
```

All six `EVAL_*` variables are required by `seed_demo`. It creates or updates the named demo accounts, the 25 map locations, one shuttle, reproducible demo pallets, and seven dated occupancy snapshots. It does not delete unrelated records.

Start the API:

```powershell
python manage.py runserver 127.0.0.1:8000 --noreload
```

API base URL: `http://127.0.0.1:8000/api/`
Health/readiness: `http://127.0.0.1:8000/api/health/`

## Render deployment

The UI and API are separate repositories and should be created as separate Render services. Create a Render PostgreSQL database and a free Python Web Service for this repository. Use the database's **internal** connection URL and place the database and API in the same Render region. Do not use SQLite on the hosted service: Render Web Service filesystems are ephemeral.

### API Web Service settings

- **Root Directory:** leave blank (repository root).
- **Runtime:** Python.
- **Plan:** Free.
- **Python version:** set `PYTHON_VERSION=3.12.10` (a version supported by this project).
- **Build Command:**

  ```text
  pip install -r requirements.txt && python manage.py migrate --noinput && python manage.py seed_demo && python manage.py collectstatic --no-input
  ```

- **Start Command:**

  ```text
  python -m gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120
  ```

- **Health Check Path:** `/api/health/`

Set these in the service's environment settings. Generate `DJANGO_SECRET_KEY` using Render's secret generator; do not copy it into Git:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Render PostgreSQL **internal** connection URL |
| `DJANGO_SECRET_KEY` | Generated private secret |
| `DJANGO_DEBUG` | `False` |
| `DJANGO_ALLOWED_HOSTS` | The API service hostname, e.g. `<api-service>.onrender.com`; `RENDER_EXTERNAL_HOSTNAME` is also accepted automatically |
| `CORS_ALLOWED_ORIGINS` | Exact UI origin, e.g. `https://<ui-site>.onrender.com` |
| `DJANGO_SECURE_SSL_REDIRECT` | `True` |
| `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD` | Private demo Admin credentials |
| `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD` | Private demo Auditor credentials |
| `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD` | Private demo Technician credentials |

Render supplies `PORT`. The build command applies migrations, seeds the demo, and collects static files on each deploy. `seed_demo` is idempotent, updates the configured demo accounts, and does not clear unrelated records. Keep all `EVAL_*` credentials in the provider's private environment settings.

The existing unauthenticated readiness endpoint is `/api/health/`; it checks the database and required application tables. WhiteNoise serves Django admin static assets collected to `staticfiles/`.

The settings also accept Render's `RENDER_EXTERNAL_HOSTNAME` as an allowed host. `DJANGO_ALLOWED_HOSTS` can still be set explicitly, and is listed above so the intended API hostname is clear at deploy time.

### UI Static Site settings

Configure the separate UI repository as a **Static Site**, with repository root as the root directory:

- **Build Command:** `npm ci && npm run build`
- **Publish Directory:** `dist`
- **Environment Variable:** `VITE_API_BASE_URL=https://<api-service>.onrender.com`

Set `VITE_API_BASE_URL` before the build; Vite embeds it in the static bundle. Add a Render rewrite `/*` → `/index.html` (Rewrite, not Redirect) so React Router routes work on direct navigation.

### Free-tier limitations

Render Free Web Services spin down after 15 minutes without inbound traffic and can take about a minute to start again. Their local filesystem is ephemeral. Free Render PostgreSQL has a 30-day lifetime and a 1 GB limit; it is not permanent production storage and its data must be recreated or migrated before expiry. Free-tier services may also restart or be temporarily unavailable. This setup is for the hosted assignment demo, not a production availability guarantee.

No `render.yaml` is included: the two repositories deploy independently, and dashboard configuration avoids coupling the UI service to a cross-repository Blueprint.

## Configuration

See [.env.example](.env.example). Important values:

- `SQLITE_PATH`: SQLite database filename (default: `db.sqlite3` in the repository root).
- `DJANGO_SECRET_KEY`: Django secret key; set a private value outside local development.
- `DJANGO_DEBUG`: Django debug flag (default: `false`).
- `DJANGO_ALLOWED_HOSTS`: comma-separated allowed hosts.
- `CORS_ALLOWED_ORIGINS`: comma-separated frontend origins, for example `http://localhost:5173`.
- `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD`, `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD`, `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD`: required by `seed_demo`.

## API outline

Authentication uses DRF token authentication. Send `Authorization: Token <key>` on authenticated requests.

| Method | Endpoint | Access |
| --- | --- | --- |
| GET | `/api/health/` | Public |
| POST | `/api/auth/login/` | Public |
| GET | `/api/auth/me/` | Any authenticated role |
| GET | `/api/warehouse/locations/` | Any authenticated role |
| GET | `/api/pallets/`, `/api/pallets/<id>/` | Any authenticated role |
| POST | `/api/pallets/load/`, `/api/pallets/unload/` | Admin, Technician |
| GET | `/api/shuttle/` | Any authenticated role |
| GET | `/api/dashboard/` | Any authenticated role |
| GET | `/api/dashboard/history/` | Admin, Auditor |
| GET, POST | `/api/users/` | Admin |
| GET, PATCH | `/api/users/<id>/` | Admin |
| POST | `/api/users/<id>/password/` | Admin |
| POST | `/api/users/<id>/deactivate/` | Admin |

Load requires `pallet_number`, `barcode`, `product_name`, `quantity`, and `location_code`. Unload requires an occupied `location_code`. Business-rule conflicts return HTTP 409; request validation errors return HTTP 400.

## Tests

```powershell
python manage.py test
```

See [DESIGN.md](DESIGN.md) for the architecture, data integrity, role boundaries, and historical-data assumptions.
