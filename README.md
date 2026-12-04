# Home Budgeter

A local app for tracking financial goals, savings accounts, and debts.

![The dashboard, showing net worth, goals, debts and pots (sample data)](docs/dashboard.png)

## Features

- **Goals:** set a target, date and priority, fund it from one or more pots, and see whether you're
  on track.
- **Pots:** log balances over time to track what's in each one and your net worth.
- **Accounts:** Monzo pots, savings accounts, ISAs, investment accounts and pensions, owned by one
  person or shared.
- **Debts:** track what you owe, set pots aside to pay it off, and see when it should be cleared.

## Built with

A Python web app that runs on your own machine:

- **[FastAPI](https://fastapi.tiangolo.com/)**, served by Uvicorn.
- **[Jinja](https://jinja.palletsprojects.com/)** templates for the pages, rendered on the server,
  with plain CSS and a little JavaScript. There's no front-end build step.
- **SQLite** for the data, using SQLAlchemy, with Alembic for database upgrades.
- **[Apache ECharts](https://echarts.apache.org/)** for the charts, stored in the project so the app
  works offline.

## Installation

You can run the app with either [uv](https://docs.astral.sh/uv/) or Docker.

### UV

```bash
uv sync
uv run home-budgeter serve 

# demo version
uv run home-budgeter serve --demo --port 8001
```

Runs at http://127.0.0.1:8000 

### Docker

```bash
docker compose up  # http://localhost:8000

# demo version
docker compose run --rm --build -p 127.0.0.1:8001:8000 app home-budgeter serve --host 0.0.0.0 --demo

```

Runs at http://localhost:8000


### Database

All data is stored in a single SQLite database, `data/budget.db`, on your machine. There's no
separate database server. You may also see `budget.db-wal` and `budget.db-shm` next to it. These
are part of the database and can hold recent changes, so don't delete them. Money is stored in whole
pence. The demo version uses its own database, `data/demo.db`.

### Backups

Backups are saved to `data/backups/`, and each file is a complete copy of the database.

- **Daily:** `budget-YYYY-MM-DD.db`, taken when the app first runs each day. The newest 30 are kept.
- **Before an upgrade:** `budget-before-upgrade-…db`, taken before an update changes the database.
  The newest 10 are kept.
- **On demand:** `uv run home-budgeter backup`, or `docker compose exec app home-budgeter backup`
  with Docker. This replaces today's daily backup.

To restore a backup:

1. Stop the app.
2. Move `budget.db`, `budget.db-wal` and `budget.db-shm` out of `data/`.
3. Copy the backup into `data/` and rename it to `budget.db`.
4. Start the app again.

The backups are on the same disk as the database, so also copy them somewhere else in case you lose
the machine.
