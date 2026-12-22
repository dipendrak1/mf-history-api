# Project instructions

## Project overview

- This is the standalone `dipendrak1/mf-history-api` repository. Do not edit the separate `goodreturn-api` project.
- It is a FastAPI service that reads mutual-fund NAV history from MFAPI (`https://api.mfapi.in/mf/{scheme_code}`).
- The application entry point is `main.py` (`main:app`); focused tests are in `tests/test_main.py`.
- Prefer Python's standard-library HTTP client and avoid adding dependencies unless needed.

## API behavior to preserve

- `GET /mutual-fund/{scheme_code}/sheet` returns CSV.
- Keep this exact header: `date,nav,change from last day nav,change from last month`.
- Include available NAV observations from the optional `start_date` query parameter onward, oldest to newest. Accept `start_date` in `YYYY-MM-DD` format and default it to January 1, 2025. Use any earlier observation only to calculate the first displayed row's daily change; do not include that earlier observation in the CSV.
- Format dates as `dd-Mon-yyyy`, preserve NAV precision, and format daily percentage changes to two decimal places with a `%` suffix. Daily change compares each observation with the previous available NAV observation, not the previous calendar day.
- Populate `change from last month` only on the latest row. Calculate it as `(latest NAV - latest available NAV observation in the previous calendar month) / latest NAV`, formatted as a percentage to two decimal places with `%`. Leave it blank if no observation exists for the previous calendar month.
- Reject invalid scheme codes explicitly; return 404 for unknown schemes and 502 for MFAPI/upstream data failures.
- Cache successful CSV responses per scheme code and `start_date` for 15 minutes.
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
