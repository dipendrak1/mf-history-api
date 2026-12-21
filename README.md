# MF History API

A FastAPI service that exposes mutual-fund NAV history from January 1, 2025 onward using [MFAPI](https://api.mfapi.in/) and NIFTY 50 closing history using Yahoo Finance.

## Endpoints

Mutual-fund NAV:

```text
GET /mutual-fund/{scheme_code}/sheet
```

NIFTY 50 historical closes:

```text
GET /nifty-50/sheet
```

The NIFTY 50 endpoint uses Yahoo Finance's `^NSEI` chart data, which is an unofficial source. Its CSV header is:

```text
date,close,change from last day close,change from last month
```

Both endpoints include available observations from January 1, 2025 onward, ordered oldest to newest, and cache successful results for 15 minutes. A preceding observation may be used to calculate the first displayed row's daily change but is not included in the CSV. The monthly change column is populated only on the latest row, using `(latest value - latest available value from the previous calendar month) / latest value`; it is blank on earlier rows and when no observation exists for the previous calendar month.

The mutual-fund CSV header is:

```text
date,nav,change from last day nav,change from last month
```

Dates use `dd-Mon-yyyy` format. NAV precision is preserved, NIFTY 50 closes use two decimal places, and percentage changes use two decimal places with a `%` suffix.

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

For NIFTY 50 history, open `http://127.0.0.1:8000/nifty-50/sheet` or use:

```powershell
curl.exe "http://127.0.0.1:8000/nifty-50/sheet"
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

For NIFTY 50:

```text
=IMPORTDATA("https://YOUR-SERVICE.onrender.com/nifty-50/sheet")
```
