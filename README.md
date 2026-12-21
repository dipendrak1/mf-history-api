# MF History API

A FastAPI service that exposes two years of mutual-fund NAV history from [MFAPI](https://api.mfapi.in/) as CSV.

## Endpoint

```text
GET /mutual-fund/{scheme_code}/sheet
```

The CSV header is:

```text
date,nav,change from last day nav,change from last month
```

Dates use `dd-Mon-yyyy` format. NAV precision is preserved and daily percentage changes use two decimal places. The monthly change column is populated only on the latest row, using `(latest NAV - latest NAV from the previous calendar month) / latest NAV`; it is blank on earlier rows. Results are ordered oldest to newest and successful responses are cached for 15 minutes in memory.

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
