# MENVI Fashions

MENVI Fashions is an existing Django storefront with a PostgreSQL-ready data layer, product and size inventory, guest cart and checkout, Razorpay verification hooks, customer accounts, staff order management and SEO pages. The separate `frontend/` directory is a visual Next.js preview; it is not connected to Django orders or payments.

## Local Django setup

Use Python 3.12 or newer. From the repository root in PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.production.example .env
```

Set `DJANGO_DEBUG=True` and a local-only `DJANGO_SECRET_KEY` in `.env` for development, then run:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000`. Static files are served by Django during local development. Upload product images through the staff/admin area; product details such as fabric, GSM, fit and size measurements appear only when staff supply them.

## Store behavior

- Catalogue and product details come from Django models. Listings support search, category, size, colour, price and sorting filters, with pagination.
- Guest carts and wishlists use the Django session. Checkout supports guest orders and COD. Totals are recalculated on the server from current product prices, stock and configured shipping charges.
- Online payment requires active Razorpay credentials. Payment confirmation verifies the provider signature and captured payment details server-side. Card data is handled by Razorpay and is not stored by MENVI.
- Customer reviews require an eligible purchase and remain hidden until staff approval. Newsletter subscriptions record consent; an email delivery service is not configured.
- Order tracking fields and customer-facing policy pages are available. Confirmed delivery, return, exchange and cancellation terms must be configured before publishing them as business commitments.

## Environment and deployment

`.env.production.example` lists the supported environment variables. Production requires a secret `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, production `DJANGO_ALLOWED_HOSTS`, HTTPS and CSRF trusted origins. Set `DB_ENGINE=postgresql` and the `DB_*` values for PostgreSQL. Configure Razorpay key ID, secret and webhook secret before enabling online payments. Configure a real transactional email provider, and configure an approved Twilio WhatsApp sender and authentication template before enabling customer OTP login.

For static deployment, install the dependencies in `requirements.txt`, collect static files with `python manage.py collectstatic --noinput`, and serve them with the configured WhiteNoise/static host. Set up PostgreSQL backups, media storage, logging, monitoring and a deployment-specific HTTPS proxy before launch. SQLite is the default for local development; PostgreSQL deployment and live payment credentials have not been verified in this workspace.

## Production deployment

The Render Blueprint and beginner deployment steps are in [docs/DEPLOY_RENDER.md](docs/DEPLOY_RENDER.md). Production on Render uses private PostgreSQL, WhiteNoise for static files, private S3-compatible object storage for uploaded media, WeasyPrint Linux libraries for seller PDFs, and a scheduled offsite backup job. These files are configuration only; deployment, live payments, email and restore tests still need to be completed by the owner.

## Next.js preview

`frontend/` remains a separate, disconnected design preview. To run it, use Node.js 20.9 or newer:

```powershell
cd frontend
npm install
npm run dev
```

Its cart, account and checkout previews are browser-local and do not place Django orders or accept payments. Do not use that preview for live transactions.
