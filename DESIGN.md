# Design

## Architecture

The project is a single Django application composed of two focused apps:

- `accounts`: custom user model, token login/current-user endpoints, role permission, and administrator-only user management.
- `warehouse`: location and pallet domain models, shuttle and occupancy snapshots, API serializers/views, and the idempotent demo seed command.

The API is stateless from the frontend's perspective: DRF token authentication identifies each request, while Django's ORM persists application state. SQLite is the local default; database configuration can be changed without changing domain endpoints.

## Data model

- `User` extends Django's `AbstractUser` and has a constrained `role` (`admin`, `auditor`, or `technician`).
- `WarehouseLocation` has a unique code and a transfer-point flag. The grid consists of A1–E5; only A1 is a transfer point.
- `Pallet` stores a unique pallet number and barcode, product name, positive quantity, and a one-to-one relationship with its current storage location. The one-to-one constraint prevents two current pallets occupying one location.
- `Shuttle` stores an identifier, status, and battery percentage.
- `OccupancyHistory` stores a unique daily date and occupied/free counts.
- DRF's `Token` model stores login tokens.

Database checks constrain location codes to A1–E5, require A1 to be the transfer point, constrain roles and positive pallet quantities, and require each historical occupied/free pair to total 24.

Unloading deletes the current-stock pallet record: this small system tracks current warehouse stock, not individual movement/audit events. Occupancy snapshots are separate and remain intact.

## Authentication and permissions

`POST /api/auth/login/` verifies username/password with Django's authentication backend and returns a DRF token plus the user's ID, username, and role. Passwords use Django's configured password hashers. Inactive users cannot log in, and token authentication rejects inactive accounts. Password resets and seed-driven password changes revoke existing tokens.

All non-health endpoints require authentication except login. Backend permission classes enforce:

- Admin: all API capabilities.
- Auditor: read-only warehouse, pallet, shuttle, current dashboard, and seven-day history.
- Technician: warehouse/pallet/shuttle/current dashboard reads and load/unload; no history or user administration.

Only an Admin can list/create/update/deactivate users or change their passwords. User creation and role changes only allow `auditor` or `technician`; admins cannot create another admin through this API.

## Load and unload

Loading validates required values, positive quantity, unique identifiers, and a real, non-transfer, currently vacant location. The operation runs in a database transaction and persists the pallet in the selected location. The database enforces unique pallet number, barcode, and location occupancy; a uniqueness race is returned as HTTP 409.

Unloading validates that the location exists and has a pallet, then deletes that pallet inside a transaction. The location becomes available immediately. No physical shuttle movement or hardware integration is represented.

## Validation and integrity

- Codes are limited to the generated A1–E5 map. A1 is explicitly marked as the transfer point and is rejected as a pallet destination.
- The database enforces valid grid codes, location-code, pallet-number, and barcode uniqueness, one pallet per location, positive quantity, valid roles, historical totals, and shuttle battery bounds.
- API validation returns field-specific HTTP 400 responses. Occupied locations, duplicate pallet identifiers, and attempts to unload an empty location return HTTP 409. Unknown resources return HTTP 404.
- `select_for_update()` is used where supported; SQLite does not provide effective row-level `SELECT FOR UPDATE`, so database unique constraints remain the final concurrency guard. This design handles competing inserts without relying on client-side checks.

## Dashboard and history

Current counts are calculated from the 24 non-transfer locations and current pallet relations. Historical daily values are end-of-day occupancy snapshots by definition. The seed command writes a deterministic, varied set of seven dated snapshots ending yesterday, making demo charts reproducible. It does not fabricate a scheduler or rewrite historical snapshots as users load/unload items.

## Assumptions and trade-offs

- One warehouse grid and one shuttle are sufficient for the take-home scope.
- Shuttle status is seeded and read-only; there is no battery simulation or hardware connection.
- Token authentication is intentionally simple for a React SPA. Tokens do not expire automatically; an administrator deactivating an account blocks its token on subsequent requests.
- The readiness endpoint checks connectivity to the database and presence of the core application tables; it returns 503 when they are unavailable.
- The seed command updates only the explicitly named demo accounts, fixed demo pallet identifiers, fixed map locations, one shuttle, and the seven seed-history dates. It does not clear arbitrary warehouse or account data.
- SQLite is suitable for local evaluation. On a database with row-level locking, the location lock additionally serializes concurrent loads; SQLite's uniqueness constraints protect occupancy, but its write-lock behavior is less capable under heavy concurrent traffic.
- This API does not include refresh tokens, password-reset email flows, movement audit history, pagination, or multi-warehouse support.

## Deployment configuration

Local evaluation uses SQLite through `SQLITE_PATH`, including the default repository `db.sqlite3` when no path is supplied. Hosted Render deployment uses a persistent PostgreSQL database selected by `DATABASE_URL`; it does not depend on the Web Service's ephemeral filesystem.

The deployment flow is browser → HTTPS Render Static Site (React UI) → HTTPS Render Web Service (Django REST API) → Render PostgreSQL. The UI's `VITE_API_BASE_URL` is supplied at static build time. The API accepts only configured `CORS_ALLOWED_ORIGINS`. `DJANGO_ALLOWED_HOSTS` accepts explicit hosts and Render's `RENDER_EXTERNAL_HOSTNAME`; hosted database configuration requires a private secret, a known API host, and explicit UI origins.

Gunicorn serves the WSGI application, while WhiteNoise serves admin static assets collected to `staticfiles/`. The deployment build applies migrations, runs the idempotent demo seed with provider-protected `EVAL_*` values, and collects static assets. The unauthenticated `/api/health/` endpoint checks database connectivity and required application tables.

Render Free Web Services spin down after inactivity and have ephemeral local filesystems. Free PostgreSQL has a limited lifetime and storage cap, so the hosted setup is a reproducible assignment demo, not permanent or production-grade availability. HSTS applies to the API hostname only; it is not extended to shared hosting subdomains.
