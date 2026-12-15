# SplitStay

Split-stay search and request-to-book, in test mode. Rooms and prices are invented, emails are
only saved in the `outbox` folder, and no payment is taken. Requires Python 3.11 or later.

## Run

Windows: double-click `run.bat` and keep its window open.

macOS or Linux:

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m uvicorn app.main:app

Then open:

- Guest page: http://127.0.0.1:8000
- Staff page: http://127.0.0.1:8000/staff
- API: http://127.0.0.1:8000/docs

Rules: a full stay first, then one move in the same hotel, then one move to a nearby hotel, with
at least 2 nights in each part. The hotel answers within 2 working hours (06:00 to 23:00, UTC+3).

There is no password. Run it only on your own computer, and add authentication before sharing it.

## Test

    pytest

## Not yet covered

- Live PMS or channel manager data
- Payment and real email
- Saving requests after a restart
