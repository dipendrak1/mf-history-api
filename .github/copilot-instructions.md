# Project instructions

## Project overview

- This is the standalone `dipendrak1/mf-history-api` repository. Do not edit the separate `goodreturn-api` project.
- It is a FastAPI service that reads mutual-fund NAV history from MFAPI (`https://api.mfapi.in/mf/{scheme_code}`).
- The application entry point is `main.py` (`main:app`); focused tests are in `tests/test_main.py`.
- Prefer Python's standard-library HTTP client and avoid adding dependencies unless needed.

## API behavior to preserve

- `GET /mutual-fund/{scheme_code}/sheet` returns mutual-fund NAV CSV with header `date,nav,change from last day nav,change from last month`.
- `GET /nifty-50/sheet` returns NIFTY 50 historical closes from Yahoo Finance's `^NSEI` chart endpoint (an unofficial data source), with header `date,close,change from last day close,change from last month`.
- Include available observations from January 1, 2025 onward, oldest to newest. Use any earlier observation only to calculate the first displayed row's daily change; do not include that earlier observation in the CSV.
- Format dates as `dd-Mon-yyyy`, preserve NAV precision, format NIFTY closes to two decimal places, and format daily percentage changes to two decimal places with a `%` suffix. Daily change compares each observation with the previous available observation, not the previous calendar day.
- Populate `change from last month` only on the latest row. Calculate it as `(latest value - latest available value in the previous calendar month) / latest value`, formatted as a percentage to two decimal places with `%`. Leave it blank if no observation exists for the previous calendar month.
- Reject invalid scheme codes explicitly; return 404 for unknown mutual-fund schemes and 502 for MFAPI/Yahoo Finance/upstream data failures.
- Cache successful CSV responses per scheme code and NIFTY 50 endpoint for 15 minutes.
- Google Sheets may parse values ending in `%` as numeric percentages and display their fractional representation if the cell is not formatted as Percent. This is a sheet-formatting issue, not a reason to change the API's percentage output.

## Development workflow

- Inspect the relevant implementation, tests, and current Git status before editing; preserve unrelated or uncommitted changes.
- Add focused tests for behavior changes and keep the README consistent with the API.
- Run `python -m pytest -q` after code changes.
- Do not commit or push unless explicitly requested. When requested, check the staged diff and push to the configured `origin` branch.
- Do not claim a Render deployment succeeded unless deployment or the live service has actually been verified.

## Render configuration

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Render deployment status is not implied by the repository configuration; verify it separately.
