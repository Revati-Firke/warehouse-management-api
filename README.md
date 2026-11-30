# Warehouse Management API

A Django REST Framework backend for a 5×5 warehouse map, pallet loading and unloading, role-based access, shuttle status, and occupancy reporting. The API is intended for a React client and uses SQLite by default for local evaluation.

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

## Hosted deployment configuration

Use the hosting provider's environment-variable/secret settings for production. Do not commit a secret or hosted database URL.

Required hosted variables:

- `DJANGO_SECRET_KEY`: private persistent Django secret key.
- `DJANGO_DEBUG=False`
- `DJANGO_ALLOWED_HOSTS`: comma-separated HTTPS API hostnames, for example `your-api-host.example`.
- `CORS_ALLOWED_ORIGINS`: comma-separated exact HTTPS UI origins, for example `https://your-ui-host.example`.
- `DATABASE_URL`: persistent PostgreSQL connection URL supplied by the hosting provider.
- `DJANGO_SECURE_SSL_REDIRECT=True` (the default when `DATABASE_URL` is set and debug is false).
- `DJANGO_SECURE_HSTS_SECONDS`: optional HSTS seconds (default `31536000` when hosted with debug disabled).
- `EVAL_*`: the six demo account username/password variables.

The hosted database must be persistent relational storage. SQLite and `SQLITE_PATH` are for local evaluation only; an ephemeral hosted filesystem is not durable.

Before starting the production process:

```text
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py collectstatic --noinput
```

`seed_demo` is idempotent and preserves unrelated records. It is safe to run repeatedly with private `EVAL_*` values.

Production start command:

```text
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120
```

The process must receive `PORT` from the hosting provider. Django's `/api/health/` endpoint is unauthenticated and should be usable as the readiness check.

When `DATABASE_URL` is present, settings require `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and `CORS_ALLOWED_ORIGINS`. Missing values raise a clear Django configuration error rather than silently using broad/local defaults.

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
