# The database

Accounts, carts, orders and group orders are kept in **Postgres**. The server finds it through one line in
`apps/api/.env`:

```
DATABASE_URL=postgresql://...
```

Pick one of the two ways below, then restart the server. It creates the tables and loads the 120 restaurants by itself.
The log then says `using Postgres database ... at ...`. If it says `using SQLite file`, the line is still empty.

## A. Neon: hosted, free, nothing to install (easiest)

1. Sign up at https://console.neon.tech. The free plan needs no card and doesn't expire.
2. Create a project. Choose the region **AWS Asia Pacific (Singapore)**, the closest one to India.
3. Press **Connect** on the project page and copy the connection string. It starts with `postgresql://`.
4. Paste it after `DATABASE_URL=` in `apps/api/.env`, without quotes, and restart the server.

The connection string contains the password: keep it in `.env`, which git ignores, and out of chats and screenshots.

The free plan has 1 GB of storage and 100 compute hours a month for each project. The database sleeps after five idle
minutes, so the first request after a break takes a moment longer. See https://neon.com/pricing.

## B. Docker: on your own computer, works offline

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it.
2. In the repository folder, run `docker compose up -d`.
3. In `apps/api/.env`, set `DATABASE_URL=postgresql://twiggy:twiggy@127.0.0.1:5432/twiggy` and restart the server.

`docker compose down` stops it and keeps the data. `docker compose down -v` also deletes the data. If port 5432 is taken
by another Postgres, change the first `5432` of `127.0.0.1:5432:5432` in `compose.yaml` and the port in `DATABASE_URL`.

## Moving from the SQLite file

A new Postgres database starts empty, so sign up again. The old file, `apps/api/.data/twiggy.db`, isn't changed or
deleted: empty `DATABASE_URL` and restart to go back to it.

## Changing tables

Tables are defined in `apps/api/twiggy/db.py`, and each change has a file in `apps/api/migrations/versions`. The server
applies new ones when it starts, so existing data is kept. To add or change a table or column (from `apps/api`, with the
Python of your virtual environment):

1. Edit the classes in `twiggy/db.py`.
2. Run `python -m alembic upgrade head`, so the database is up to date with the existing migrations.
3. Run `python -m alembic revision --autogenerate --rev-id 0003 -m "ratings"`, with the next free number.
4. Read the new file. A new required column on a table that has rows needs a `server_default`. Renames come out as a
   drop and an add, so correct those by hand.
5. Restart the server, or run `python -m alembic upgrade head`.

Never edit a migration that others have already run: add another. `tests/test_database.py` fails when `db.py` and the
migrations differ. If two branches both add number 0003, renumber the later one and set its `down_revision` to the other.

## Running the tests on Postgres

`python -m pytest` uses a temporary SQLite file. To use Postgres, point `TEST_DATABASE_URL` at an **empty** database
made for this, never at your own: the tests add their own accounts and move every order along.
