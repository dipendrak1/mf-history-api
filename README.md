# MF History API

A FastAPI service that exposes mutual-fund NAV history using [MFAPI](https://api.mfapi.in/), with a configurable starting date (default: January 1, 2025).

## Endpoint

```text
GET /mutual-fund/{scheme_code}/sheet
```

Optionally pass `start_date` as an ISO date (`YYYY-MM-DD`) to choose where
that fund's CSV begins. If omitted, the start date defaults to January 1, 2025.

```text
GET /mutual-fund/118778/sheet?start_date=2024-01-01
```

The CSV header is:

```text
date,nav,change from last day nav,change from last month
```

Dates use `dd-Mon-yyyy` format. NAV precision is preserved and daily percentage changes use two decimal places. The service includes available NAV observations from the requested start date onward; the preceding observation is used to calculate the first displayed row's daily change when needed. The monthly change column is populated only on the latest row, using `(latest NAV - latest NAV from the previous calendar month) / latest NAV`; it is blank on earlier rows. Results are ordered oldest to newest and successful responses are cached for 15 minutes in memory per scheme code and start date.

## Local setup

Python 3.10 or newer is recommended.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/mutual-fund/119551/sheet` in a browser or use:

```powershell
curl.exe "http://127.0.0.1:8000/mutual-fund/119551/sheet"
```

## Tests

```powershell
python -m pytest
```

## Render

Create a Web Service with this repository.

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`

## Google Sheets

Import the service response into a sheet with:

```text
=IMPORTDATA("https://YOUR-SERVICE.onrender.com/mutual-fund/119551/sheet")
```
