# Personal Expense Tracker with Budget Advisor

[![Tests](https://github.com/Diptyajeet/personal-expense-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/Diptyajeet/personal-expense-tracker/actions/workflows/tests.yml)
[![Live demo](https://img.shields.io/badge/demo-live-brightgreen)](https://personal-expense-tracker-mkau.onrender.com)

**[Open the live demo](https://personal-expense-tracker-mkau.onrender.com)**

It runs on sample data, and each visitor gets a private copy to try things on. It sleeps when nobody is
using it, so the first visit can take about a minute to load.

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
- **Bank statement import:** upload an SBI statement PDF, including a password-protected one, or a CSV.
  Every PDF row is checked against the bank's running balance, and entries already saved are skipped.
- **Refunds and transfers:** refunds reduce spending, and moving your own money (such as investing it)
  counts as neither income nor spending.
- **Category rules:** choose a category for a name once and it applies to old and new entries.
- **Bank balance:** follows every entry and warns when it is low or may run low before your next income.
- **Big payments:** college fees or insurance are spread over the months before they are due.
- **Friends:** split a bill, see who owes whom and record paybacks.
- **Yearly reports:** calendar or financial year, by category and by payee.
- **CSV export** of any search.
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
| Hosting | Render |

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

| Big payments | Friends |
|---|---|
| ![Big payments page](docs/screenshots/plans.png) | ![Friends page](docs/screenshots/friends.png) |

| Yearly report | Dark theme |
|---|---|
| ![Yearly report page](docs/screenshots/reports.png) | ![Overview page in the dark theme](docs/screenshots/overview-dark.png) |

![Savings goals page](docs/screenshots/goals.png)

<img src="docs/screenshots/phone.png" alt="Overview page on a phone-sized screen" width="260">

## How the Budget Advisor works

| Check | Result |
|---|---|
| Spending is 80% or more of a budget (except Rent and Bills) | Warning |
| Spending is above a budget | Over-budget alert |
| Forecast is above the overall budget (from day 7) | Warning with a safe daily amount |
| Expenses are higher than income | Alert |
| A category is more than 25% above last month | Note (two biggest) |
| The bank balance is, or may soon be, below your chosen limit | Warning |
| A payment is over 3 times the usual size for its category | Note (the biggest) |

The forecast adds three things: what you have spent, your average daily spending for the days that
remain, and recurring payments still to come. Rent, Bills and recurring payments are left out of the
daily average because they are not everyday costs. A planned big payment counts as a monthly share in
budgets, while the income and expense totals always show what was actually paid.

## Project structure

```text
├── server.py              Starts the web app
├── cli.py                 Console app
├── render.yaml            Hosting settings for the online demo
├── tracker/
│   ├── api.py             REST API and live updates
│   ├── store.py           Database, validation, search and budgets
│   ├── advisor.py         Budget Advisor rules
│   ├── quickadd.py        Reads entries such as "250 lunch yesterday"
│   ├── recurring.py       Recurring payments
│   ├── goals.py           Savings goals
│   ├── plans.py           Big payments spread over months
│   ├── friends.py         Shared costs and balances
│   ├── account.py         Bank balance and low-balance warnings
│   ├── rules.py           Category rules
│   ├── reports.py         Yearly reports
│   ├── statement.py       SBI statement PDF reader
│   ├── importer.py        CSV reading and saving imported rows
│   ├── export.py          CSV export
│   ├── money.py           Amount parsing and formatting
│   ├── public.py          Online demo with separate data for each visitor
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
| GET, POST | `/api/plans` | List or add big payments |
| POST | `/api/plans/{id}/paid` | Mark one as paid |
| DELETE | `/api/plans/{id}` | Delete one |
| GET, POST | `/api/friends` | List balances or add a shared cost |
| POST | `/api/transactions/{id}/split` | Split a saved expense with a friend |
| POST | `/api/friends/settle`, `/track`, `/untrack` | Settle, start or stop tracking a friend |
| GET, POST | `/api/rules` | List or add category rules |
| DELETE | `/api/rules/{id}` | Delete a rule |
| PUT | `/api/balance` | Set the bank balance and warning limit |
| GET | `/api/reports` | Twelve months from a starting month |
| POST | `/api/import/preview`, `/api/import/pdf` | Read a CSV or a statement PDF |
| POST | `/api/import` | Save the checked rows |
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

## Deployment

The [live demo](https://personal-expense-tracker-mkau.onrender.com) runs on Render.

`python server.py --public` runs the app as an online demo. It never opens your own data file. Each
visitor gets a separate copy of the sample data, chosen by a random cookie and limited to 2 MB, and the
least recently used copies are removed. PDF import is turned off so nobody uploads a real bank statement.

[`render.yaml`](render.yaml) holds the settings for [Render](https://render.com)'s free plan. To host your
own copy, fork this repository, then in Render choose **New > Blueprint** and select the fork. To update it after a
push, choose **Manual Deploy > Deploy latest commit**, or connect Render to your GitHub account so it can
deploy pushes by itself.

## Limitations

The app is made for one person on their own computer. It has no login and, outside demo mode, only
accepts local connections, so user accounts would be needed before keeping real data online. Amounts are in Indian rupees.
PDF import supports State Bank of India statements only; use CSV for other banks. PDF passwords are used
once and never stored.

## Author

**Diptyajeet Kar** ([@Diptyajeet](https://github.com/Diptyajeet))
