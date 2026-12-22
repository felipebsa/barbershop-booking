# Barbershop Booking

[Português](README.pt-BR.md)

Booking website for a barbershop: a weekly calendar, a slot that is only confirmed after payment with Pix (Brazil's instant payment), and an owner dashboard. The demo brand, Quinta Navalha, is made up.

FastAPI and PostgreSQL in the back, Astro and Tailwind CSS in the front. In production it is a single service: FastAPI also serves the pages.

**Status:** tested with a simulated Pix. The Mercado Pago integration follows their documentation and has not been tested with a real account yet.

## Run it on your computer

```bash
docker compose up -d

cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # fill in ADMIN_PASSWORD and SESSION_SECRET
alembic upgrade head
uvicorn app.main:app --reload

cd ../frontend              # in another terminal
npm install
npm run dev                 # http://localhost:4321 and http://localhost:4321/painel
```

Tests: run `pytest` inside `backend`.

## First steps in the dashboard

1. **Serviços** (services): name, price and how many slots in a row each one takes.
2. **Montar horários** (build the schedule): days, opening, closing, lunch and minutes per slot.
3. **Repetir semana** (repeat week): copy to the next weeks, then adjust days off.
4. Regular customer: tap a free slot and choose to repeat it weekly.

Shop name, WhatsApp, address, photos and the cancellation rules are in `frontend/src/barbearia.ts`.

## How a booking works

| Moment | What happens |
|---|---|
| Tapped a slot | Held for 2 minutes while the customer types a nickname |
| Pix generated | 5 more minutes to pay |
| Paid | The system checks with Mercado Pago and confirms |
| Not paid | The charge is cancelled and the slot is free again |
| Paid late | Takes the slot back if still free, otherwise the Pix is refunded |

The hold is done in PostgreSQL (`SELECT ... FOR UPDATE`), so two clicks at the same instant have a single winner. The rules are in `backend/app/booking.py`.

## Publishing on Railway

1. Create a project from this repository and add a PostgreSQL.
2. In the site service, under Variables:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`
   - `ADMIN_PASSWORD` = dashboard password, 8 characters or more
   - `SESSION_SECRET` = output of `openssl rand -hex 32`
   - `PAYMENT_PROVIDER` = `simulated` for testing
3. Generate the domain under Settings, Networking. Keep a single replica.

**With `simulated`, anyone can confirm a booking without paying.** Don't share the link before switching.

## Turning on real Pix

Everything is in the shop owner's Mercado Pago account, which needs a registered Pix key:

1. Create an application (Checkout API, Orders).
2. Under Webhooks, point to `https://YOUR-DOMAIN/api/webhooks/mercadopago`, event **Order**, and copy the secret signature.
3. On Railway: `PAYMENT_PROVIDER=mercadopago`, `MP_ACCESS_TOKEN`, `MP_WEBHOOK_SECRET`, `MP_PAYER_EMAIL`.
4. To test first, use the test token with `MP_TEST=true`. Cancelling a charge does not work with a test token, so an unpaid booking takes 2 more minutes to be released.
5. Make a real low-value booking, check the balance and cancel it from the dashboard to test the refund.

## Static demo on Netlify

The `demo/` folder has a version of the site and dashboard that runs with no server or database. `netlify.toml` already points Netlify to it. It is a snapshot, so it does not update when `frontend/` changes.
