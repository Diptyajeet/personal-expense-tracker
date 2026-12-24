# Personal Expense Tracker with Budget Advisor

[![Tests](https://github.com/Diptyajeet/personal-expense-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/Diptyajeet/personal-expense-tracker/actions/workflows/tests.yml)
[![Live demo](https://img.shields.io/badge/demo-live-brightgreen)](https://personal-expense-tracker-mkau.onrender.com)

A full-stack app for recording income and expenses, setting budgets and getting warned before you
overspend. It has a web app and a console app that share one database.

### [Open the live demo](https://personal-expense-tracker-mkau.onrender.com)

No sign-up needed. The demo uses sample data, and each visitor gets a private copy to try things on. It
sleeps when nobody is using it, so the first visit can take about a minute to load.

![Overview page showing the amount left to spend and a chart of this month's spending](docs/screenshots/overview.png)

## Features

**Record**

- **Quick add:** type `250 lunch yesterday` or `salary 45k 1 dec`, and the app reads the amount, date and category.
- **Statement import:** upload an SBI statement PDF, including a password-protected one, or a CSV. PDF rows
  are checked against the bank's running balance, and entries already saved are skipped.
- **Category rules:** choose a category for a name once, and it applies to old and new entries.
- **Refunds and transfers:** refunds reduce spending, and moving your own money counts as neither income nor spending.
- **Recurring payments:** rent, salary and subscriptions are recorded on their dates.

**Plan**

- **Budget Advisor:** spending alerts, a month-end forecast and a safe daily amount.
- **Budgets:** an overall limit and one for each category, with suggestions from the last three months.
- **Big payments:** college fees or insurance are spread over the months before they are due.
- **Savings goals:** see how much to save each month to reach a goal on time.
- **Bank balance:** follows every entry and warns when it is low or may run low before your next income.

**Review**

- **Yearly reports:** calendar or financial year, by category and by payee.
- **Friends:** split a bill, see who owes whom and record paybacks.
- **Search and filters** across all months, with CSV export of a month or of everything.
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

## Run it on your computer

You need Python 3.10 or newer. The built frontend is included, so Node.js is not required.

```bash
git clone https://github.com/Diptyajeet/personal-expense-tracker.git
cd personal-expense-tracker
python -m pip install -r requirements.txt
python server.py
```

Then open the address shown in the terminal. Your data is saved in the `data` folder on your computer and
is never uploaded.

| Command | What it does |
|---|---|
| `python server.py` | Starts the web app with your own data |
| `python server.py --demo` | Starts it with sample data, kept in a separate file and reset on each start |
| `python cli.py` | Starts the console app |

## Screenshots

| Budgets | Transactions |
|---|---|
| ![Budgets page](docs/screenshots/budgets.png) | ![Transactions page](docs/screenshots/transactions.png) |

| Big payments | Friends |
|---|---|
| ![Big payments page](docs/screenshots/plans.png) | ![Friends page](docs/screenshots/friends.png) |

| Yearly report | Savings goals |
|---|---|
| ![Yearly report page](docs/screenshots/reports.png) | ![Savings goals page](docs/screenshots/goals.png) |

| Dark theme | Phone |
|---|---|
| ![Overview page in the dark theme](docs/screenshots/overview-dark.png) | <img src="docs/screenshots/phone.png" alt="Overview page on a phone-sized screen" width="220"> |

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

Browse the [interactive API documentation](https://personal-expense-tracker-mkau.onrender.com/docs) on the live demo. When you run the app yourself, the
same page is at `/docs`.

<details>
<summary>All endpoints</summary>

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

</details>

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

The [live demo](https://personal-expense-tracker-mkau.onrender.com) runs on [Render](https://render.com)'s free plan, using the settings in
[`render.yaml`](render.yaml). It starts with `python server.py --public`, which:

- only uses sample data and never opens your own data file
- gives each visitor a separate copy, limited to 2 MB, and removes the least recently used copies
- turns off PDF import, so nobody uploads a real bank statement

To host your own copy, fork this repository, then choose **New > Blueprint** in Render and select the fork.
To publish later changes, choose **Manual Deploy > Deploy latest commit**.

## Limitations

- It is made for one person on their own computer. There is no login, so user accounts would be needed
  before keeping real data online.
- Amounts are in Indian rupees.
- PDF import supports State Bank of India statements only. Use CSV for other banks.

PDF passwords are used once and never stored.

## Author

**Diptyajeet Kar** ([@Diptyajeet](https://github.com/Diptyajeet))
