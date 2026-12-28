# Barbershop Booking

[Português](README.pt-BR.md)

Booking website for a barbershop: a weekly calendar, slots that two people can't take at once, optional payment with Pix (Brazil's instant payment), and an owner dashboard with JWT login. The demo brand, Quinta Navalha, is made up.

FastAPI and PostgreSQL in the back, Astro and Tailwind CSS in the front. In production it is a single service: FastAPI also serves the pages.

**Status:** tested without payment and with a simulated Pix. The Mercado Pago integration follows their documentation and has not been tested with a real account yet.

**Demo:** [website](https://barbearia-production-c437e2b9.up.railway.app) and [dashboard](https://barbearia-production-c437e2b9.up.railway.app/painel/), which asks for the owner's login. To look around the dashboard, use the [static copy](https://felipebsa.com.br/clientes/barbearia/painel.html) (any password works). It may be behind this code.

## Screenshots

The interface is in Portuguese, and the customers are made up. The first screen is the owner dashboard, with the bookings of the week.

![Owner dashboard with the week of bookings](.github/assets/screenshots/dashboard.png)

| Website | Choosing a service and a time |
|---|---|
| ![Website](.github/assets/screenshots/site.png) | ![Choosing a service and a time](.github/assets/screenshots/booking.png) |

## Run it on your computer

With Docker open:

```bash
docker compose up --build -d
docker compose exec site python demo.py    # optional: made-up customers
```

The site is at http://localhost:4000 and the dashboard at http://localhost:4000/painel (user `dono`, password `navalha123`). `docker compose down` stops it and keeps the data; `docker compose down -v` deletes everything.

### To write code

```bash
docker compose up -d db     # PostgreSQL on port 5434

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
2. **Ajustes** (settings): the usual week comes ready (Monday to Saturday, 8am to 8pm, every 45 minutes, with lunch). Change the hours and break of each weekday, the interval (30 min, 45 min or 1 hour), days off and vacations, and how many weeks customers see (1 to 4).
3. **Agenda > Ajustar dia** (adjust day): changes a single date. Take it off, work different hours or open one more slot. It can be undone.
4. Regular customer: tap a free slot and choose every week or every 2 weeks under **Repetir**. The bookings go on until the owner stops them.
5. **Colocar na tela do celular** (add to home screen): the dashboard becomes an icon and opens like an app.

Shop name, WhatsApp, address, photos and the cancellation rules are in `frontend/src/barbearia.ts`.

**Serviços** also counts the services done. A booking is counted once its time is over; tap it and choose **Não veio** for a no-show, or tap a past free slot to record a walk-in.

**Clientes** (customers) searches by nickname or WhatsApp and shows upcoming bookings and past visits. Tap a booking to fix the name or WhatsApp, book the same customer again, or cancel it, with an undo button.

If the customer decides to add something on the spot, tap the booking and **Adicionar serviço** (add service). Prices add up and the dashboard shows what is left to charge at the shop. The site does not charge again.

## Reminders

The day before, the Agenda shows **Lembrar clientes de amanhã** (remind tomorrow's customers). Each name opens the owner's WhatsApp with the message ready, at no cost. At 6pm, owners who turned alerts on get a notification about it.

## How the schedule is built

The settings become slots for the next 13 weeks, and the server checks this every minute. Changing the settings only replaces free slots: existing bookings stay, and the dashboard lists the ones left outside the new hours. Slots opened or closed by hand are kept too, except on days marked as off or given different hours. A day off wins over the hours of a single date, which win over the usual week. The rules are in `backend/schedule.py`.

## Backend layout

| Where | What |
|---|---|
| `models/`, `schemas/`, `routes/` | Tables, data formats and routes, one file per subject |
| `booking.py` | Booking rules |
| `schedule.py` | Settings turned into slots |
| `regulars.py` | Regular customers |
| `pix.py` | Simulated Pix and Mercado Pago |
| `alerts.py` | New booking and reminder alerts |
| `backup.py` | Database copy and restore |

## New booking alerts

**Avisar neste aparelho** (alert me on this device) in the dashboard turns on notifications (Web Push, free, no app). Each booking made or cancelled by the customer on the site is announced once, with the dashboard open or closed. It needs HTTPS, and on iPhone the dashboard must be added to the Home Screen first. Logging out or changing the password turns alerts off. The alert key comes from `SECRET_KEY`: if it changes, turn alerts on again.

## Payment modes

`PAYMENT_PROVIDER` picks one, and the texts on the site follow it. Changing it needs only a restart.

| Value | How it works |
|---|---|
| `none` | The booking is confirmed right after the nickname and WhatsApp number. The customer pays at the shop. Each WhatsApp number can have up to 3 upcoming bookings, and each connection up to 10 |
| `simulated` | Fake Pix, for testing |
| `mercadopago` | Real Pix, confirmed automatically |

## Dashboard login

The owner account is created from `ADMIN_USERNAME` and `ADMIN_PASSWORD` when the server starts, and the password is stored as a bcrypt hash. `POST /api/auth/login` returns a JWT that goes in the `Authorization: Bearer` header and lasts `TOKEN_EXPIRE_DAYS`. To change the password, change the variable and restart: old tokens stop working.

## How a booking with Pix works

| Moment | What happens |
|---|---|
| Tapped a slot | Held for 2 minutes while the customer types a nickname and WhatsApp number |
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

## Backup

1. On Railway, open the PostgreSQL service, **Backups** tab, and turn on the daily and weekly schedules. Those copies live inside Railway and are lost if the volume is deleted.
2. Now and then keep a copy elsewhere. On your computer, inside `backend`, with Railway's `DATABASE_PUBLIC_URL` in the `DATABASE_URL` variable:

```bash
python backup.py save                      # creates agenda-YYYY-MM-DD-HHMMSS.zip
python backup.py restore agenda-....zip    # only into a new database, never over one in use
```

The file has customer names and phone numbers. Keep it safe and never in Git.

## Turning on real Pix

Everything is in the shop owner's Mercado Pago account, which needs a registered Pix key:

1. Create an application (Checkout API, Orders).
2. Under Webhooks, point to `https://YOUR-DOMAIN/api/webhooks/mercadopago`, event **Order**, and copy the secret signature.
3. On Railway: `PAYMENT_PROVIDER=mercadopago`, `MP_ACCESS_TOKEN`, `MP_WEBHOOK_SECRET`, `MP_PAYER_EMAIL`.
4. To test first, use the test token with `MP_TEST=true`. Cancelling a charge does not work with a test token, so an unpaid booking takes 2 more minutes to be released.
5. Make a real low-value booking, check the balance and cancel it from the dashboard to test the refund.

## Static demo on Netlify

The `demo/` folder has a version of the site and dashboard that runs with no server or database. `netlify.toml` already points Netlify to it. It is a snapshot, so it does not update when `frontend/` changes.
