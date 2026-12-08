# Hosting and PostgreSQL setup

This deployment keeps the Vue frontend on Cloudflare Pages, the FastAPI
backend on Render, and application data in Render PostgreSQL. The backend
connects to PostgreSQL using `DATABASE_URL`; the database is not stored in the
frontend or the backend container.

## 1. Prepare and protect the existing database

Back up the existing PostgreSQL database before changing or migrating it.
Do not overwrite the source database. The migration below only adds missing
objects and does not delete application data.

From PowerShell, set the source URL and export a portable backup. This command
purpose is to preserve the current records for transfer:

```powershell
$env:LOCAL_DATABASE_URL = Read-Host "Local PostgreSQL connection URL"
pg_dump --format=custom --no-owner --file .\purchase_order.backup --dbname $env:LOCAL_DATABASE_URL
```

Rotate any credentials that were previously used or shared. Do not commit
`.env` files or paste secrets into source files.

For a backup of the deployed Render database, use the included PowerShell
script from the repository root:

```powershell
.\scripts\backup-postgres.ps1
```

It securely prompts for Render's **External Database URL**, uses `pg_dump`,
and saves a timestamped backup under
`$HOME\PurchaseOrderBackups` (outside the repository). Install PostgreSQL
command-line tools if `pg_dump` is unavailable. The script checks that a
non-empty archive is created and removes its temporary database credentials
from the PowerShell environment. Run it regularly and before the free database
expires. Keep the backup private and copy it to a second safe location; a copy
only on this computer is not an off-site backup.

## 2. Apply the PostgreSQL migration

The canonical schema is in
[`backend/migrations/001_initial_schema.sql`](./backend/migrations/001_initial_schema.sql).
It creates each table once, adds the two supported legacy columns (`address2`
and `cost_price`), and records its version in `app_schema_migrations`.
The app no longer creates tables when it starts.

For a new empty database, paste and run the complete migration file in
pgAdmin's Query Tool. For an existing database, run it against a backup copy
first and confirm the application can read the preserved data.

Alternatively, run the migration from PowerShell. This command purpose is to
connect to the database selected by `DATABASE_URL`/local `DB_*` settings and
apply only migrations that are not recorded as applied:

```powershell
python -m backend.migrate
```

The free Render Blueprint runs this command before starting the API. It takes
a PostgreSQL advisory lock, skips recorded migrations, and records successful
migrations. Do not add `CREATE TABLE` statements to request handlers.

To check the schema ledger from pgAdmin:

```sql
SELECT version, applied_at
FROM app_schema_migrations
ORDER BY applied_at;
```

If an existing supplier-bill database contains duplicate supplier/invoice
pairs, the unique index migration will stop rather than discard records.
Review duplicates before applying the migration:

```sql
SELECT LOWER(TRIM(supplier_name)) AS supplier,
       LOWER(TRIM(invoice_number)) AS invoice,
       COUNT(*) AS duplicate_count
FROM supplier_bills
GROUP BY 1, 2
HAVING COUNT(*) > 1;
```

## 3. Create the Render services

1. Push the intended source changes to the Git branch you want to deploy.
2. In Render, choose **New → Blueprint** and select this repository.
3. Review the services in `render.yaml`. The API and database are both in
   Singapore, and both are configured on Render's free plans for a demo.
   Understand the limits before continuing:
   - The API has 512 MB RAM, spins down after 15 minutes without traffic, and
     can take about a minute to wake. PaddleOCR may exceed this memory limit
     during a scan, so OCR is not guaranteed to work on this plan.
   - Render's free PostgreSQL has 1 GB storage, no backups, and expires after
     30 days. Export any data you want to keep before it expires.
   - Render blocks outbound SMTP ports 25, 465, and 587 on free web services,
     so invoice and low-stock emails will not send from this deployment.
   - These free services are for demos, not real customer data or production.
4. Enter fresh values for the prompted secrets and configuration:
   `ADMIN_PASSWORD`, `AUTHORIZED_PASSWORD`, `ADMIN_SESSION_SECRET`, `FRONTEND_ORIGINS`,
   `GROQ_API_KEY`, `SENDER_EMAIL`, `SENDER_PASSWORD`, and `OWNER_EMAIL`.
   Keep the database connection string private; Render supplies
   `DATABASE_URL` from the database service.
   Generate `ADMIN_SESSION_SECRET` locally with
   `python -c "import secrets; print(secrets.token_urlsafe(48))"` and enter it
   directly in Render. Do not commit or share the generated value. Admin
   passwords are exchanged for signed bearer sessions that expire after
   30 minutes; the frontend clears its session when it expires or is locked.
   Deploy the updated API and frontend together because the old password-header
   authentication has been replaced. For local development, add the same
   three values to `backend/.env`; keep that file untracked.
5. Let the first Render deployment start. The API start command runs the
   migration before launching FastAPI, creating the schema in the new, empty
   hosted database. If you are importing data for a demo, do so before using
   the application:
   In Render, copy the **External Database URL** for this one-time laptop
   transfer; the running API uses Render's private internal database URL. The
   purpose of this command is to import records without reapplying table/index
   definitions or changing ownership to local PostgreSQL roles:

   ```powershell
   $env:DATABASE_URL = Read-Host "Render external PostgreSQL URL"
   pg_restore --data-only --no-owner --no-acl --exclude-table-data=app_schema_migrations --dbname $env:DATABASE_URL .\purchase_order.backup
   ```

   The data-only option prevents the backup's table definitions from colliding
   with the schema already created by the migration. Confirm the restore
   completes without errors and compare important record counts. On every API
   start, the migration runner safely skips versions already recorded; do not
   restore a full backup over the deployed schema.
   When finished, clear the external URL from this PowerShell session:

   ```powershell
   Remove-Item Env:DATABASE_URL
   ```
6. Wait for the Render API health check at `/healthz` to pass. Use the
   Render-provided API hostname for the frontend until you configure a custom
   domain.

If starting with a new empty database instead of restoring a backup, the API
start command creates the schema automatically. The inventory catalog will
still need to be populated through the existing admin workflow or imported
from the local database.

## 4. Protect and restore PostgreSQL backups

The Render Free database does not provide managed backups. The manual
`scripts/backup-postgres.ps1` export is a PostgreSQL custom-format archive.
To restore it, use `pg_restore` against a separate, empty PostgreSQL database
first; verify the restored tables and important record counts before using
that database. Never test a restore over the only copy of your production
data. Backup archives can contain customer and sales information, so keep
them encrypted or in access-controlled storage and outside GitHub.

## 5. Deploy the frontend to Cloudflare Pages

Create a Pages project from the same Git repository with:

- **Root directory:** `frontend`
- **Build command:** `npm ci && npm run build`
- **Build output directory:** `dist`
- **Build environment variable:** `VITE_API_BASE_URL=https://<your-render-api-host>`

The API helper removes the local `/api` proxy prefix only in production.
During local development, the existing Vite proxy continues to forward `/api`
requests to `127.0.0.1:8000`.

After Pages gives you its `*.pages.dev` hostname, set Render's
`FRONTEND_ORIGINS` to that exact origin, without a trailing slash. If you add
a custom Cloudflare domain later, add that origin too and update
`VITE_API_BASE_URL` if the API gets a custom hostname. Rebuild/redeploy Pages
after changing its `VITE_*` setting.

## 6. Verify the deployment

Run the backend tests and production frontend build locally before deploying.
After deployment, verify the following using test records first:

1. Open the Pages URL and confirm customer registration/catalog loading works.
2. Sign in as an admin and confirm inventory, audit logs, and reports are
   accessible only after authorization.
3. Scan a test order slip; review matches and manually resolve uncertain lines.
4. Complete a test order and confirm the invoice and stock deduction in
   PostgreSQL.
5. Scan and confirm a supplier bill; verify its stock and supplier records.
6. Check Render logs, email delivery, database backups, and the restore
   procedure before using real customer transactions.

The customer catalog route returns selling prices needed by the kiosk. The
admin inventory route (which includes purchase cost) and audit-log route require
admin headers. Use HTTPS for all public traffic.
