# MENVI FASHIONS deployment on Render

This guide prepares the existing Django project for Render. The project is in Singapore region in this Blueprint because Render's nearest listed region for an India-based owner is Singapore; it is not an India data region. Render currently provides managed TLS, HTTPS redirects, deployments, and a private network between services in the same region. Render does not provide shell access to the underlying host, so Ubuntu user, UFW, fail2ban, systemd and nginx steps do not apply. Secure your Render and Git accounts with MFA and least-privilege access instead. See [Render regions](https://render.com/docs/regions), [web services](https://render.com/docs/web-services), and [managed TLS](https://render.com/docs/tls).

## Current launch decisions and blockers

- Hosting is prepared for Render; deployment has not been run or verified.
- No domain or registrar has been selected. Use the temporary `onrender.com` address first.
- Razorpay is the intended gateway, but the merchant account is not open. Live payments and refunds cannot be tested until Razorpay activates it and issues live credentials.
- The transactional email provider is undecided. Order, password-reset and invoice email delivery is not production-ready until a real provider is configured.
- “100 logins at same time” is treated as roughly 100 concurrent browsing sessions. It is not a confirmed 100 requests per second load. The Blueprint starts with 1 vCPU / 2 GB for the web process and a 1 vCPU / 2 GB PostgreSQL instance; this is a starting point, not a capacity guarantee. Run a load test against staging and monitor CPU, memory, response time and database connections before launch or paid campaigns.
- The current delivery-policy changes add migration `store/migrations/0017_businesssettings_delivery_policy.py`. Apply it through the Render pre-deploy migration command.

## 1. What these files do

- `render.yaml` creates the web service, PostgreSQL database and nightly backup job in Singapore.
- `Dockerfile` installs the app dependencies and the Linux Pango/Cairo libraries required by the currently used WeasyPrint PDF service, then runs `collectstatic`.
- `Dockerfile.backup` supplies PostgreSQL 18 client tools and Python for scheduled database and media backups.
- Render runs migrations and the idempotent role setup command in the paid service's pre-deploy step. It does not create the Owner account automatically.
- `config/settings.py` reads Render's `DATABASE_URL`, Render's hostname, explicit allowed-host/CSRF settings, and optional S3-compatible media storage. Production has no SQLite or predictable secret-key fallback.
- The uploaded images and customer return photos must be stored in a private S3-compatible object store. This guide uses Cloudflare R2 as the suggested starting option: it speaks the S3 API and has no egress charge under its current pricing, while storage and operation charges still apply. Read the current [R2 pricing](https://developers.cloudflare.com/r2/pricing/) before creating a bucket. S3 is also supported by the settings; it has its own egress and request pricing.

## 2. Accounts and preparation

1. **On my PC:** Back up the project folder. Keep `.env` and all real credentials outside Git. Do not put payment, email or storage secrets in `render.yaml`, documentation, screenshots or support messages.
2. **On my PC:** Confirm the intended source repository and production branch are committed and pushed to GitHub/GitLab. Render deploys a connected Git branch; it does not deploy uncommitted local files.
3. **In Render Dashboard:** Create or sign in to the Render account, enable MFA, connect the Git provider, and choose the project repository. Choose the Singapore region for the services. Pricing is controlled by the plans in `render.yaml`; review the current estimate before applying the Blueprint.
4. **In Cloudflare Dashboard:** Create two private R2 buckets, one for media and one for backups. Create an R2 API token scoped to the media bucket and backup bucket: media read/list/write; backup list/read/write/delete. Keep the token secret. Copy the account endpoint shown by Cloudflare; do not guess it. Configure lifecycle/version recovery in the Cloudflare dashboard as an extra safeguard.
5. **In Render Dashboard:** Apply the Blueprint at the repository root (`render.yaml`). When prompted for `sync: false` settings, enter the private media bucket, the endpoint displayed by Cloudflare, the scoped key/secret, and the separate backup bucket. Do not enter Razorpay or email values until those accounts are ready.

The first deploy should end with the web service available at a Render `onrender.com` URL and the PostgreSQL service healthy. If the build fails, open the failed Build or Deploy log, fix the reported configuration, and redeploy. Do not upload product images until the media bucket configuration is confirmed.

## 3. First deployment and Owner account

Render's paid web service uses `preDeployCommand` for the first migration and role setup. Render's build step runs `collectstatic` before the pre-deploy step; both operations are safe in that order because collecting static assets does not depend on application rows. The Owner is created only after the service starts.

1. **In Render Dashboard:** Open the web service's Logs page. Confirm the deploy reports successful build, pre-deploy and start stages. Expect `setup_seller_roles` to complete without an exception.
2. **In Render Dashboard:** Open the web service's Shell. Run:

   ```sh
   python manage.py showmigrations store
   ```

   Expected: all listed store migrations, including `0017`, show `[X]`.

3. **In Render Dashboard:** In that Shell, run:

   ```sh
   python manage.py setup_seller_roles
   ```

   Expected: the role group names appear in the success output. It is safe to run again.

4. **In Render Dashboard:** Run:

   ```sh
   python manage.py create_seller_owner
   ```

   Enter the owner's username, real email and a temporary password when prompted. Expected: “Owner created; first login requires password change and TOTP setup.” Save the temporary password privately. First login must change it and complete 2FA.

5. Review the Render build, pre-deploy and start logs, then verify the public health-check URL responds successfully.

The Render pre-deploy step applies current migrations on each deployment. No test suite or Django check is run by the push script.

## 4. Environment variables and secrets

`.env.production.example` contains placeholders only. It is documentation, not a file to upload as-is. Render generates `DJANGO_SECRET_KEY` and injects the private database connection. Set all remaining values in **Render Dashboard → Web Service → Environment**; never commit production `.env` values.

The settings read:

- `DJANGO_DEBUG=False` and the generated `DJANGO_SECRET_KEY`.
- `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`; the Render hostname is also added automatically. After buying a domain, add the exact root and `www` hostnames/origins here.
- Render `DATABASE_URL` (private Postgres URL). The Blueprint blocks public database connections with `ipAllowList: []`; web and backup services share the private region network.
- `MEDIA_STORAGE_BACKEND=s3`, bucket, endpoint and access key values for object storage.
- Razorpay and SMTP settings only after those provider accounts and their service credentials are ready. Customer OTP login requires `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, and an approved `TWILIO_WHATSAPP_OTP_CONTENT_SID` in the Render web-service environment.

Set `ADMIN_URL` to a long, private path if the current value is known or has appeared publicly. Do not use `/admin/`. Superuser-only checks still apply.

**Secret history finding:** the repository's earlier `config/settings.py` revision in Git history contained a literal Django secret key. The current settings now require `DJANGO_SECRET_KEY` from the environment even in local development. Render's generated secret must be new and must never reuse that historical value. This was a targeted check for the old settings key, not a complete secret scan of every Git object; run a dedicated history secret scan before making the repository public. If any other credentials were committed, rotate them at their providers. Do not rewrite shared Git history until collaborators and deployment remotes are coordinated.

## 5. Domain and HTTPS

1. **In Render Dashboard:** Under the web service's Settings → Custom Domains, add the purchased root domain and `www` domain. Render's dashboard will show the records needed for the actual service.
2. **At the registrar/DNS provider:** Create the records exactly as shown by Render. Usually `www` is a CNAME to `YOUR_RENDER_SERVICE.onrender.com` from the Render Dashboard. Root-domain routing depends on registrar support: use ALIAS/ANAME/CNAME flattening if available; for providers without those features, Render currently documents an A record for `@` pointing to `216.24.57.1`. Confirm the current target in Render's domain instructions before entering it; do not use a guessed server IP. For Cloudflare DNS, Render currently documents CNAME records for both `@` and `www`, set to DNS-only while certificate verification runs. Remove conflicting `AAAA` records if Render's instructions say to.
3. **In Render Dashboard:** Click Verify for each domain. Render provisions and renews the TLS certificate and redirects HTTP to HTTPS. See [custom domain setup](https://render.com/docs/custom-domains) and [DNS guidance](https://render.com/docs/configure-other-dns).
4. **On my PC:** After verification, run:

   ```powershell
   curl.exe -I https://YOUR_DOMAIN
   ```

   Expected: an HTTPS response and headers including `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy`. Also open the `http://` URL; it should redirect to HTTPS. Replace `YOUR_DOMAIN` with the actual purchased domain.

The `SECURE_SSL_REDIRECT` and proxy settings are enabled for Render. HSTS is set to one year without `includeSubDomains` or `preload`; keep it that way until every subdomain has HTTPS.

## 6. Static files, images and PDF rendering

- Static CSS/JS/site assets are collected into `staticfiles/` in the Docker image and served by WhiteNoise with manifest-based names. Rebuilds replace static assets; no persistent disk is needed.
- Product and return-request images use the configured object storage, not Render's temporary local filesystem. Keep the media bucket private and do not enable public listing. Verify upload, thumbnail display and customer return-photo access in staging.
- The backup job makes daily media snapshots under dated keys in the separate backup bucket and keeps 30 days by default. It deletes expired backup snapshots only from its configured MENVI prefix.
- Database and media backup buckets must be separate from the live media bucket. Do not store a database dump in the public website bucket.
- The current PDF renderer imports WeasyPrint. `Dockerfile` installs its Pango, HarfBuzz, Cairo and image runtime libraries, plus fonts. Pillow wheels are installed from `requirements.txt`. The Windows `libgobject` error does not apply to this Linux image, but the actual Render build and PDF output still need your acceptance test.
- Render's ephemeral filesystem is not suitable for user uploads or SQLite production data. Do not attach a web-service disk as a substitute if you expect to scale to multiple instances; Render disks are single-instance and affect deploy behavior. See [persistent disk limitations](https://render.com/docs/disks).

## 7. Database backup and restore

The Blueprint schedules the backup cron at `20:30 UTC` daily (02:00 India time). It writes a PostgreSQL custom-format dump and a complete dated copy of current media to the private backup bucket. The script refuses retention under 14 days and defaults to 30 days. A successful cron run logs an uploaded/size-verified database dump and the media object count.

1. **In Render Dashboard:** Open the backup cron service → Environment. Confirm the database URL, both bucket names, R2 endpoint, key and secret are set. Ensure the backup token can list/read live media and list/write/delete in the private backup bucket.
2. **In Render Dashboard:** Open the cron service → Runs and click Trigger Run. Expected: the run ends successfully and reports a database dump and media snapshot. Confirm both appear in the backup bucket. Enable Render email notifications for cron failures in account/workspace notification settings; verify a test alert route before launch. A failed run must be treated as an incident, not silently ignored.
3. **In Render Dashboard:** Create a separate empty PostgreSQL database named with `restore`, `test` or `spare` in its database name. Do not use the production database for a restore test.
4. **On my PC:** Install PostgreSQL 18 command-line tools (`pg_restore`) and install this project's dependencies in its virtual environment (`python -m pip install -r requirements.txt`). Obtain the external URL of the empty spare database from its Render Info page. Do not paste it into source code or Git.
5. **On my PC:** Set the following environment variables in a private PowerShell session, using prompted input for secrets rather than putting values in command text:

   ```powershell
   $env:RESTORE_DATABASE_URL = Read-Host 'External URL for the empty spare database'
   $env:BACKUP_OBJECT_KEY = Read-Host 'Exact database dump object key from the backup bucket'
   $env:BACKUP_S3_BUCKET = Read-Host 'Private backup bucket name'
   $env:BACKUP_S3_ENDPOINT_URL = Read-Host 'R2 S3 endpoint shown in Cloudflare'
   $env:AWS_ACCESS_KEY_ID = Read-Host 'Scoped backup access key'
   $secret = Read-Host 'Scoped backup secret' -AsSecureString
   $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
   try { $env:AWS_SECRET_ACCESS_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
   finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
   $env:RESTORE_CONFIRMATION = 'I_HAVE_SELECTED_AN_EMPTY_SPARE_DATABASE'
   python scripts/restore_postgres.py
   ```

   Expected: `Restore test completed to the empty spare database: ...`. The script rejects a non-empty database and a database named exactly `menvi_fashions`; it also requires the explicit confirmation string. After checking the restored tables and sample records, clear the process secrets with `Remove-Item Env:\AWS_SECRET_ACCESS_KEY,Env:\AWS_ACCESS_KEY_ID,Env:\BACKUP_S3_ENDPOINT_URL,Env:\BACKUP_S3_BUCKET,Env:\BACKUP_OBJECT_KEY,Env:\RESTORE_DATABASE_URL,Env:\RESTORE_CONFIRMATION`.

6. **In Render Dashboard:** Delete the spare database only after you have recorded the test result. Keep the production database and backup bucket.

For a real incident, first consider Render Postgres point-in-time recovery; it creates a separate recovery instance for validation. Keep off-platform logical dumps because Render's own logical exports have a shorter retention window than the 30-day R2 snapshots. Render's current recovery windows depend on workspace plan; check [Render Postgres backup documentation](https://render.com/docs/postgresql-backups).

### Moving existing local data (optional)

The current local settings default to SQLite. If there is data to preserve, make a copy of `db.sqlite3` on your PC first. Test the transfer on a disposable PostgreSQL database before loading anything into production. A basic fixture export is:

```powershell
python manage.py dumpdata store auth.user --natural-foreign --natural-primary --exclude contenttypes --exclude auth.permission --indent 2 --output menvi-data.json
```

Upload/importing the fixture can include customer personal data and may collide with already-created role groups or sequences. Do not put it in Git, do not email it, and do not use `loaddata` against production without rehearsing and checking related records, primary keys and file storage. Product image files need their own copy into the R2 media bucket. If local data matters, export a database inventory first and have the test import reviewed before production.

## 8. Razorpay go-live

Razorpay is not yet onboarded, so no live key, webhook or refund test is possible now. Before accepting online payment:

1. **On my PC:** Finalize the live website, legal business identity, support contact, delivery and return/refund terms, privacy/terms pages, GST/HSN decisions and bank settlement account. Confirm them with your CA.
2. **In Razorpay Dashboard:** Open the merchant account using the correct legal/business type, submit the current KYC and bank details requested for that type, and wait for activation. Requirements vary by entity and account; follow Razorpay's current dashboard checklist rather than assuming a fixed document list. Review [Razorpay integration steps](https://razorpay.com/docs/server-integration/python/test-app/) and the [security checklist](https://razorpay.com/security/checklist).
3. **In Render Dashboard:** Add test credentials first, then exercise the test checkout/webhook/refund flow on staging. Keep test and live keys separate. Do not put card numbers or CVV values in MENVI logs or database.
4. **In Razorpay Dashboard:** After the account is activated, switch to Live Mode and create live API keys. Register the webhook URL as `https://YOUR_DOMAIN/payment/razorpay/webhook/`. Subscribe only to required payment and refund events. Set a separate webhook secret.
5. **In Render Dashboard:** Add `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET` as secret environment values, save and redeploy. Verify webhook HMAC against the original raw request body and check that duplicate delivery does not duplicate payment/refund actions.
6. **On the live site:** Place a small real order and confirm the server marks it paid only after provider verification. Refund that same small test order, verify refund status server-side and confirm the funds in Razorpay. Record the order ID and gateway transaction/refund IDs for reconciliation, then refund/cancel that order appropriately.

Do not enable live online checkout until this end-to-end test succeeds. COD can remain available only if that is an intentional business choice.

## 9. Email and DNS authentication

The provider is undecided. Select a transactional provider that supports authenticated SMTP or an API, deliverability reporting and bounce handling. Configure the provider's host, port, username, secret and approved sender address in Render environment settings. Do not use a personal mailbox password.

1. **In provider dashboard:** Verify the sending domain and copy its exact DNS instructions.
2. **At the registrar/DNS provider:** Add the provider's SPF TXT record, DKIM record(s) (TXT or CNAME as specified) and DMARC TXT record at `_dmarc.YOUR_DOMAIN`. There must be only one SPF record for a hostname; merge records as the provider directs. Start DMARC with the provider's monitoring policy and a real report mailbox, review reports, then tighten policy after legitimate mail passes.
3. **In Render Dashboard:** Set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS=True` and a sender address on the verified domain.
4. **On the live site:** Trigger password reset, order confirmation, invoice email and a support message. Confirm delivery, correct sender, links, attachments and inbox placement; inspect spam and provider delivery logs. Do not claim email is ready until this is tested.

The exact SPF/DKIM values cannot be supplied until you choose a provider and verify a domain; never copy generic DNS values.

## 10. Monitoring, logging and operations

- **In Render Dashboard:** Review web logs and CPU/memory metrics every day during the first week. Logs go to Render's log service; do not configure application file logs on ephemeral disk. Verify access to logs and retention on the Render plan you select.
- **In Render Dashboard:** Enable workspace/service notifications for failed deploys and failed backup cron runs. Check backup job history daily.
- **On my PC:** Add the production HTTPS URL to an uptime monitor that can send email and phone alerts. Use a simple HTTP health check; do not put private API tokens in its URL.
- **In Render Dashboard / Sentry (optional):** The app initializes Sentry only when `SENTRY_DSN` is set. Before enabling it, create a Sentry project, set its DSN in Render, keep `send_default_pii=False`, and confirm request query strings, bodies, headers, cookies and user identity are stripped by the configured callback. Do not send customer names, emails, phones, addresses, order contents, payment tokens or webhook bodies. Run a controlled test event and inspect it in Sentry before relying on the integration.
- **In Render Dashboard:** Give Render and Git access only to people who need it, turn on MFA, review deploy permissions, and rotate the generated Django key, storage token, SMTP secret and Razorpay credentials if exposed or when staff leave. Update secrets in Render first, redeploy, verify the service, then revoke old credentials with the provider.
- Keep Django's `DEBUG=False`; do not expose Django shell or database external URLs. App/DB are in the same private Render region. A database external connection is for controlled import/backup only; remove any temporary IP allowlist immediately afterward.

## 11. Deploy routine and rollback

1. **On my PC:** Commit the reviewed deployment changes and run the prepared deployment script from the repository root:

   ```powershell
   .\scripts\deploy_render.ps1
   ```

   The script asks for confirmation, then pushes the current branch to `origin`. It does not run tests or Django checks, and it does not create a commit. A push may trigger Render's automatic deployment.

2. **In Render Dashboard:** Follow Build, Pre-deploy and Deploy logs. A failed pre-deploy migration stops the rollout; fix it rather than bypassing the migration.
3. **In Render Dashboard:** If the app code fails after deploy, use the service's rollback to the prior successful deploy, then inspect logs. A code rollback does not reverse a database migration. Take/confirm a backup before schema changes and keep schema changes backward-compatible across deploys.
4. **In Render Dashboard:** Verify homepage, product listing/detail, customer login, guest cart, checkout totals, seller login/2FA, role permissions, product upload, PDF invoice/packing slip/label, email, and payment webhooks in staging before real traffic.

## 12. Launch-day checklist

- [ ] Legal business name, address, PAN/GSTIN, HSN, GST rate and product tax treatment verified with your CA.
- [ ] BusinessSettings, shipping charges, 7-day return/exchange window and all published policies are confirmed and accurate.
- [ ] Domain purchased, DNS verified, HTTPS and security headers checked.
- [ ] PostgreSQL is paid/production-grade, has private access, and an offsite backup restore test succeeded.
- [ ] R2/S3 media and backup buckets are private, credentials are scoped, uploads and media snapshots verified.
- [ ] Owner can sign in, change password, enroll TOTP, and cannot access features outside assigned roles.
- [ ] Razorpay account live activation complete; real low-value payment, webhook signature/idempotency and refund tested.
- [ ] SMTP/API provider configured; password reset, order confirmation and invoice email delivered and checked for spam.
- [ ] Render failed-deploy and backup-failure alerts reach the owner; uptime monitor sends an alert test.
- [ ] Migrations and seller roles are applied; the deployed service passes its configured health check.
- [ ] 100-session load test passed at expected request mix; CPU, memory, database connections and p95 response time are acceptable.
- [ ] Smoke flow completed: browse → account/OTP → cart → coupon → pay → email → seller order → AWB → invoice/label → return request → refund.
- [ ] No live secrets or customer export files are committed or in Docker image layers.

## 13. First week and ongoing care

Every day, check order/payment reconciliation, failed payments, returns/refunds, backup cron run, error logs, uptime, CPU, memory, disk/database storage and provider delivery failures. Check payment settlement against Razorpay; do not treat a webhook-only view as accounting reconciliation. Keep weekly exports outside the app account and test restores at least quarterly.

For package updates, create a branch, update a reviewed pin set, deploy to staging, verify PDF/media/payment/email, then merge and watch the Render rollout. Rotate each provider credential at its source and in Render; do not rotate all keys at once without an overlap/recovery plan. Keep the previous deploy and a current database backup before deploying migrations.

## What is not verified yet

I did not deploy this project to Render, create a Render/R2/Razorpay/email account, run the Render Blueprint, connect a purchased domain, execute the scheduled backup, restore into a spare database, run `check --deploy` against production settings, run a load test, or send a real email/payment/refund. These are required manual checks; no production service is claimed as working until you complete them.
