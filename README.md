# HomeMart Secure — Backend API

Security-hardened Flask + SQLite/SQLAlchemy REST backend for managing a Home Mart, built for a university Information Security project.

## Tech Stack

- Python 3.10+
- Flask + Flask-SQLAlchemy (SQLite) + Flask-WTF (CSRF)
- `argon2-cffi` (Argon2id password hashing)
- `pyotp` + `qrcode` + `Pillow` (mandatory TOTP MFA enrollment & verification)
- `cryptography` (AES-256-GCM field & backup encryption, RSA-PSS with SHA-256 signatures)
- `pytest` (security and API test suite)

## Security Features Implemented

1. **Authentication & Account Lockout**: Argon2id password hashing, mandatory TOTP MFA setup/verification, automatic 15-minute lockout after 5 failed logins (HTTP `423`).
2. **Session & Cookie Security**: `HttpOnly`, `SameSite=Lax`, `Secure` (off only when `LOCAL_HTTP=1`), 30-minute server-side idle timeout, and session rotation after login and MFA verification.
3. **RBAC & Document Clearances**: Server-side role checks (`cashier`, `manager`, `it_admin`) and hierarchical clearance checks (`Public` < `Confidential` < `Secret`) on every route.
4. **Field Encryption (AES-256-GCM)**: Customer phone numbers, customer addresses, and TOTP secrets are encrypted at rest with fresh 96-bit nonces; API responses return masked phone numbers.
5. **Digital Signatures (RSA-PSS + SHA-256)**: Purchase orders (including order ID and UTC timestamp) are signed with the server's RSA private key and verifiable via `/api/orders/verify`; supplier price list CSVs are verified against the supplier's registered RSA public key prior to import.
6. **Document Integrity & Upload Hardening**: SHA-256 digest calculation and verification (`/api/documents/{id}/check`), extension allowlist, size limits, and UUID-isolated safe storage filenames.
7. **Server-Side Billing Integrity**: Totals are always computed server-side from authoritative DB prices and stock; client-supplied prices are ignored; stock updates atomically and restores on void.
8. **Validated CSV Import & Formula Neutralization**: Header, column count, type, and range validation plus spreadsheet formula-injection neutralization (`=`, `+`, `-`, `@`, `\t`, `\r`).
9. **Tamper-Evident Hash-Chained Audit Log**: Every login, failure, change, and security event is SHA-256 chained and verifiable via `GET /api/audit/verify`.
10. **WAF Input Filter & IP Blocklist**: Blocks listed IPs (`403`) and obvious SQL injection, XSS, and path traversal payloads (`400`) alongside parameterized SQLAlchemy ORM queries.
11. **SQLite-Backed Rate Limiting**: Sliding-window rate limiting stored in SQLite (`429`).
12. **Security Alerts**: Alerts raised for failed logins, forbidden access, filtered requests, rate limits, discounts > 20%, voided bills, and invalid signatures.
13. **Encrypted Backups**: AES-256-GCM compressed backup export and authenticated restore (`POST /api/backup`, `POST /api/backup/restore`).
14. **Secrets & Headers**: All cryptographic keys come exclusively from environment variables (never in code or backups), debug mode is disabled in production, and security headers include a CSP allowing `https://cdn.jsdelivr.net`.

## Local Setup & Run

1. **Create and activate a virtual environment**:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**:
   ```bash
   cp .env.example .env
   python scripts/generate_env_keys.py
   ```
   Copy the generated `SECRET_KEY`, `DATA_ENCRYPTION_KEY`, `BACKUP_ENCRYPTION_KEY`, and `ORDER_SIGNING_PRIVATE_KEY_PEM` into `.env`, and set demo passwords for `SEED_CASHIER_PASSWORD`, `SEED_MANAGER_PASSWORD`, and `SEED_ADMIN_PASSWORD`.

4. **Seed demo users (and optional demo products/customers)**:
   ```bash
   python seed.py --with-demo-data
   ```
   Seeded users (`cashier` / `Public`, `manager` / `Secret`, `admin` / `Confidential`) enroll their TOTP authenticator on first login (`mfa_setup`).

5. **Run locally**:
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000/` (remember to ensure `static/js/api.js` has `USE_MOCK = false` when connecting the separately developed frontend).

## Demo External Data

- `data/demo_products.csv`: 100 demo home mart products (`sku,name,price,stock`).
- `scripts/generate_supplier_demo.py`: Generates a demo RSA-2048 supplier key pair and signs `data/demo_supplier_price_list.csv` using RSA-PSS + SHA-256 (`data/demo_supplier_price_list.sig` in base64).

## Running Tests

```bash
pytest -v
```

## PythonAnywhere Deployment (WSGI)

1. **Upload / clone** the repository to `/home/<username>/homemart`.
2. **Create a virtualenv** on PythonAnywhere (Python 3.10+):
   ```bash
   mkvirtualenv --python=/usr/bin/python3.10 homemart-env
   pip install -r /home/<username>/homemart/requirements.txt
   ```
3. **Configure environment variables** in `/home/<username>/homemart/.env` (or in the WSGI file before importing `wsgi`):
   ```env
   APP_ENV=production
   LOCAL_HTTP=0
   FLASK_DEBUG=0
   BEHIND_PROXY=1
   SECRET_KEY=...
   DATA_ENCRYPTION_KEY=...
   BACKUP_ENCRYPTION_KEY=...
   ORDER_SIGNING_PRIVATE_KEY_PEM=...
   ```
4. **Seed the database**:
   ```bash
   cd /home/<username>/homemart
   python seed.py --with-demo-data
   ```
5. **Configure the PythonAnywhere Web tab**:
   - Set **Virtualenv** to `/home/<username>/.virtualenvs/homemart-env`.
   - Set **Source code** to `/home/<username>/homemart`.
   - Edit the **WSGI configuration file** to contain:
     ```python
     import os
     import sys

     path = "/home/<username>/homemart"
     if path not in sys.path:
         sys.path.insert(0, path)

     from dotenv import load_dotenv
     load_dotenv(os.path.join(path, ".env"))

     from wsgi import application
     ```
   - Enable **Force HTTPS** in PythonAnywhere Web settings (since `SESSION_COOKIE_SECURE=True` in production).
   - Reload the web app.

## Deploying to Vercel (Demo Hosting)

This repository includes [api/index.py](api/index.py), [vercel.json](vercel.json), and [.vercelignore](.vercelignore) for deploying the Flask app as a Vercel Python Serverless Function.

> **Important SQLite Caveat on Vercel:** Vercel serverless functions have a read-only bundle filesystem (only `/tmp` is writable, and `/tmp` is ephemeral per container). When `VERCEL=1` is detected, HomeMart automatically stores SQLite and uploads in `/tmp/homemart_instance` and `/tmp/homemart_uploads`. Setting `AUTO_SEED_DEMO=1` automatically populates the 3 demo users and full synthetic dataset on each cold start for demo evaluation, though changes made at runtime do not persist across cold starts or separate serverless instances (use PythonAnywhere for persistent SQLite, or configure `DATABASE_URL` with an external database if full persistence is needed).

### Vercel Deployment Steps

1. **Connect frontend to live API** (in your frontend build): in `static/js/api.js`, make sure `USE_MOCK` is set to `false` before deploying so requests go to `/api/*` instead of the browser mock.
2. **Generate fresh environment secrets locally**:
   ```bash
   python scripts/generate_env_keys.py
   ```
3. **Import the project on Vercel** (or run `vercel --prod` from the Vercel CLI) and add these **Environment Variables** in Vercel Project Settings:
   - `APP_ENV=production`
   - `LOCAL_HTTP=0`
   - `FLASK_DEBUG=0`
   - `AUTO_SEED_DEMO=1`
   - `SECRET_KEY` *(generated above)*
   - `DATA_ENCRYPTION_KEY` *(generated above)*
   - `BACKUP_ENCRYPTION_KEY` *(generated above)*
   - `ORDER_SIGNING_PRIVATE_KEY_PEM` *(base64 string generated above)*
   - `SEED_CASHIER_PASSWORD` *(your chosen demo password, >= 8 chars with letter + digit/symbol)*
   - `SEED_MANAGER_PASSWORD` *(your chosen demo password)*
   - `SEED_ADMIN_PASSWORD` *(your chosen demo password)*
4. **Deploy / Redeploy** on Vercel. On first request, `AUTO_SEED_DEMO=1` populates:
   - 3 demo users (`cashier`, `manager`, `admin`)
   - 100 products from `data/demo_products.csv`
   - 5 AES-256-GCM encrypted customers
   - 2 suppliers (including `Chenab Traders` with `data/demo_supplier_public.pem`)
   - 3 bills (paid, >20% discount, and voided)
   - 2 RSA-PSS signed purchase orders
   - 3 documents (`Public`, `Confidential`, `Secret`) with SHA-256 hashes
   - Sample blocked IPs, security alerts, and a valid hash-chained audit log
