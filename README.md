# Barbershop Booking

[Português](README.pt-BR.md)

Booking website for a barbershop: a weekly calendar, slots that two people can't take at once, optional payment with Pix (Brazil's instant payment), and an owner dashboard with JWT login. The demo brand, Quinta Navalha, is made up.

FastAPI and PostgreSQL in the back, Astro and Tailwind CSS in the front. In production it is a single service: FastAPI also serves the pages.

**Status:** tested without payment and with a simulated Pix. The Mercado Pago integration follows their documentation and has not been tested with a real account yet.

## Run it on your computer

```bash
docker compose up -d

cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # fill in ADMIN_PASSWORD and SECRET_KEY
alembic upgrade head
uvicorn main:app --reload

cd ../frontend              # in another terminal
npm install
npm run dev                 # http://localhost:4321 and http://localhost:4321/painel
```

Tests: run `pytest` inside `backend`.

## First steps in the dashboard

1. **Serviços** (services): name, price and how many slots in a row each one takes.
2. **Horários** (hours): the schedule comes ready (Monday to Saturday, 8am to 8pm, every 45 minutes, with lunch). Change days, hours, lunch, interval (30 min, 45 min or 1 hour), days off and how many weeks customers see (1 to 4).
3. **Agenda > Abrir e fechar** (open and close): one-off exceptions.
4. Regular customer: tap a free slot and choose to repeat it weekly.

Shop name, WhatsApp, address, photos and the cancellation rules are in `frontend/src/barbearia.ts`.

**Serviços** also counts the services done. A booking is counted once its time is over; tap it and choose **Não veio** for a no-show, or tap a past free slot to record a walk-in.

## How the schedule is built

The settings become slots for the next 13 weeks, and the server checks this every minute. Changing the settings only replaces free slots: existing bookings stay, and the dashboard lists the ones left outside the new hours. Slots opened or closed by hand are kept too, except on days marked as off. The rules are in `backend/schedule.py`.

## Backend layout

| Where | What |
|---|---|
| `models/`, `schemas/`, `routes/` | Tables, data formats and routes, one file per subject |
| `booking.py` | Booking rules |
| `schedule.py` | Settings turned into slots |
| `pix.py` | Simulated Pix and Mercado Pago |

## Payment modes

`PAYMENT_PROVIDER` picks one, and the texts on the site follow it. Changing it needs only a restart.

| Value | How it works |
|---|---|
| `none` | The booking is confirmed right after the nickname. The customer pays at the shop. Each connection can have up to 3 upcoming bookings |
| `simulated` | Fake Pix, for testing |
| `mercadopago` | Real Pix, confirmed automatically |

## Dashboard login

The owner account is created from `ADMIN_USERNAME` and `ADMIN_PASSWORD` when the server starts, and the password is stored as a bcrypt hash. `POST /api/auth/login` returns a JWT that goes in the `Authorization: Bearer` header and lasts `TOKEN_EXPIRE_DAYS`. To change the password, change the variable and restart: old tokens stop working.

## How a booking with Pix works

| Moment | What happens |
|---|---|
| Tapped a slot | Held for 2 minutes while the customer types a nickname |
| Pix generated | 5 more minutes to pay |
| Paid | The system checks with Mercado Pago and confirms |
| Not paid | The charge is cancelled and the slot is free again |
| Paid late | Takes the slot back if still free, otherwise the Pix is refunded |

The hold is done in PostgreSQL (`SELECT ... FOR UPDATE`), so two clicks at the same instant have a single winner. The rules are in `backend/booking.py`.

## Publishing on Railway

1. Create a project from this repository and add a PostgreSQL.
2. In the site service, under Variables:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`
   - `ADMIN_USERNAME` and `ADMIN_PASSWORD` = dashboard login, password with 8 characters or more
   - `SECRET_KEY` = output of `openssl rand -hex 32`
   - `PAYMENT_PROVIDER` = `none` to start without online payment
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
