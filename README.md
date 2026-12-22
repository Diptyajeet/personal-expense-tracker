# Personal Expense Tracker with Budget Advisor

[![Tests](https://github.com/Diptyajeet/personal-expense-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/Diptyajeet/personal-expense-tracker/actions/workflows/tests.yml)

A full-stack app for recording income and expenses, setting budgets and getting warned before you
overspend. It has a web app and a console app that share one database, so a change made in one shows
up in the other.

![Overview page showing the amount left to spend and a chart of this month's spending](docs/screenshots/overview.png)

## Features

- **Quick add:** type `250 lunch yesterday` or `salary 45k 1 dec`. The app reads the amount, date and
  category, and learns categories from your past entries.
- **Budget Advisor:** spending alerts, a month-end forecast and a safe daily amount.
- **Budgets:** an overall limit and one for each category, with suggestions from the last three months.
- **Recurring payments:** rent, salary and subscriptions are recorded on their dates.
- **Savings goals:** shows how much to save each month to reach a goal on time.
- **CSV import and export:** bank statements are previewed first, and duplicates are skipped.
- **Search and filters** across all months.
- **Live updates:** open pages refresh when data changes, including changes from the console app.
- **Light and dark themes**, on desktop and phone-sized screens.

## Tech stack

| Layer | Tools |
|---|---|
| Frontend | React, TypeScript, Vite, hand-built SVG charts |
| Backend | Python, FastAPI, Server-Sent Events |
| Database | SQLite |
| Testing | unittest, GitHub Actions |

## Getting started

You need Python 3.10 or newer. The built frontend is included, so Node.js is not required to run the app.

```bash
git clone https://github.com/Diptyajeet/personal-expense-tracker.git
cd personal-expense-tracker
python -m pip install -r requirements.txt
python server.py --demo
```

Open http://localhost:8000. `--demo` loads sample data into a separate file that is reset on each start.
Leave it out to use your own data.

For the console app:

```bash
python cli.py
```

## Screenshots

| Budgets | Transactions |
|---|---|
| ![Budgets page](docs/screenshots/budgets.png) | ![Transactions page](docs/screenshots/transactions.png) |

| Dark theme | Goals |
|---|---|
| ![Overview page in the dark theme](docs/screenshots/overview-dark.png) | ![Goals page](docs/screenshots/goals.png) |

<img src="docs/screenshots/phone.png" alt="Overview page on a phone-sized screen" width="260">

## How the Budget Advisor works

| Check | Result |
|---|---|
| Spending is 80% or more of a budget (except Rent and Bills) | Warning |
| Spending is above a budget | Over-budget alert |
| Forecast is above the overall budget (from day 7) | Warning with a safe daily amount |
| Expenses are higher than income | Alert |
| A category is more than 25% above last month | Note (two biggest) |
| A payment is over 3 times the usual size for its category | Note (the biggest) |

The forecast adds three things: what you have spent, your average daily spending for the days that
remain, and recurring payments still to come. Rent, Bills and recurring payments are left out of the
daily average because they are not everyday costs.

## Project structure

```text
├── server.py              Starts the web app
├── cli.py                 Console app
├── tracker/
│   ├── api.py             REST API and live updates
│   ├── store.py           Database, validation, search and budgets
│   ├── advisor.py         Budget Advisor rules
│   ├── quickadd.py        Reads entries such as "250 lunch yesterday"
│   ├── recurring.py       Recurring payments
│   ├── goals.py           Savings goals
│   ├── importer.py        CSV import
│   ├── export.py          CSV export
│   ├── money.py           Amount parsing and formatting
│   └── demo.py            Sample data
├── frontend/
│   ├── src/               React source
│   └── dist/              Built frontend served by server.py
└── tests/                 Automated tests
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/overview` | Totals, advice, charts and upcoming payments for a month |
| GET, POST | `/api/transactions` | Search or add transactions |
| PUT, DELETE | `/api/transactions/{id}` | Edit or delete a transaction |
| POST | `/api/parse` | Read a quick-add line |
| GET, PUT | `/api/budgets` | View or set budgets |
| GET, POST | `/api/recurring` | List or add recurring payments |
| PATCH, DELETE | `/api/recurring/{id}` | Pause, resume or delete one |
| GET, POST | `/api/goals` | List or add savings goals |
| POST | `/api/goals/{id}/money` | Add or take out money |
| DELETE | `/api/goals/{id}` | Delete a goal |
| POST | `/api/import/preview`, `/api/import` | Check or import a CSV |
| GET | `/api/export` | Download a CSV |

Interactive documentation is at http://localhost:8000/docs while the server is running.

## Development

Run the tests:

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover tests
```

To change the frontend you need Node.js 22 or newer. Keep `python server.py` running, then:

```bash
cd frontend
npm install
npm run dev      # development server with live reload
npm run build    # updates frontend/dist
```

## Limitations

The app is made for one person on their own computer. It has no login and only accepts local
connections, so user accounts would be needed before hosting it online. Amounts are in Indian rupees.

## Author

**Diptyajeet Kar** ([@Diptyajeet](https://github.com/Diptyajeet))
