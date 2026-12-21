import json
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient
import pytest

from main import (
    SchemeNotFoundError,
    UpstreamError,
    build_nifty50_sheet,
    build_sheet,
    clear_cache,
    fetch_nifty50,
)


@pytest.fixture(autouse=True)
def reset_cache():
    clear_cache()
    yield
    clear_cache()


def test_build_sheet_starts_on_2025_and_uses_prior_nav_for_first_change():
    observations = [
        {"date": "21-12-2026", "nav": "110.5000"},
        {"date": "20-12-2026", "nav": "108.5000"},
        {"date": "30-11-2026", "nav": "107.0000"},
        {"date": "27-11-2026", "nav": "106.0000"},
        {"date": "31-12-2024", "nav": "100.0000"},
        {"date": "01-01-2025", "nav": "100.5000"},
        {"date": "21-12-2024", "nav": "99.5000"},
        {"date": "20-12-2024", "nav": "98.0000"},
    ]

    sheet = build_sheet(observations).decode("utf-8")

    lines = sheet.splitlines()
    assert lines[0] == (
        "date,nav,change from last day nav,change from last month"
    )
    assert "01-Jan-2025,100.5000,0.50%," in sheet
    assert "21-Dec-2024,99.5000" not in sheet
    assert "31-Dec-2024,100.0000" not in sheet
    assert "20-Dec-2026,108.5000,1.40%," in sheet
    assert "21-Dec-2026,110.5000,1.84%,3.17%" in sheet
    assert "20-Dec-2024,98.0000" not in sheet


def test_first_displayed_row_uses_previous_available_observation():
    sheet = build_sheet([
        {"date": "10-01-2025", "nav": "101.2500"},
        {"date": "09-01-2025", "nav": "100.0000"},
        {"date": "01-01-2024", "nav": "50.0000"},
    ]).decode("utf-8")

    assert "09-Jan-2025,100.0000,100.00%," in sheet
    assert "10-Jan-2025,101.2500,1.25%," in sheet


def test_monthly_change_uses_previous_month_end_across_year_boundary():
    sheet = build_sheet([
        {"date": "02-01-2026", "nav": "110.0000"},
        {"date": "01-01-2026", "nav": "109.0000"},
        {"date": "31-12-2025", "nav": "100.0000"},
        {"date": "30-12-2025", "nav": "99.0000"},
    ]).decode("utf-8")

    assert "01-Jan-2026,109.0000,9.00%," in sheet
    assert "02-Jan-2026,110.0000,0.92%,9.09%" in sheet


def test_nifty50_sheet_formats_close_changes_and_monthly_value():
    sheet = build_nifty50_sheet([
        (date(2025, 2, 28), "202.00"),
        (date(2025, 1, 31), "201.50"),
        (date(2025, 1, 30), "201.00"),
        (date(2025, 1, 2), "201.00"),
        (date(2024, 12, 31), "199.00"),
        (date(2025, 1, 1), "200.00"),
    ]).decode("utf-8")

    lines = sheet.splitlines()
    assert lines[0] == (
        "date,close,change from last day close,change from last month"
    )
    assert "01-Jan-2025,200.00,0.50%," in sheet
    assert "30-Jan-2025,201.00,0.00%," in sheet
    assert "31-Jan-2025,201.50,0.25%," in sheet
    assert "28-Feb-2025,202.00,0.25%,0.25%" in sheet
    assert "31-Dec-2024" not in sheet


def test_fetch_nifty50_parses_chart_closes(monkeypatch):
    timestamp = int(
        datetime(2025, 1, 2, 10, tzinfo=timezone.utc).timestamp()
    )
    payload = {
        "chart": {
            "result": [{
                "timestamp": [timestamp, timestamp + 86_400],
                "indicators": {
                    "quote": [{
                        "close": [25900.599609375, None],
                    }]
                },
            }],
            "error": None,
        }
    }

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(
        "main.urllib.request.urlopen",
        lambda *_args, **_kwargs: FakeResponse(),
    )

    assert fetch_nifty50() == [(date(2025, 1, 2), "25900.60")]


def test_nifty50_endpoint_returns_cached_csv(monkeypatch):
    from main import app

    calls = 0

    def fetcher():
        nonlocal calls
        calls += 1
        return [
            (date(2024, 12, 31), "199.00"),
            (date(2025, 1, 1), "200.00"),
            (date(2025, 1, 31), "201.50"),
            (date(2025, 2, 28), "202.00"),
        ]

    monkeypatch.setattr("main.fetch_nifty50", fetcher)
    client = TestClient(app)

    first = client.get("/nifty-50/sheet")
    second = client.get("/nifty-50/sheet")

    assert first.status_code == 200
    assert first.headers["content-type"].startswith("text/csv")
    assert "28-Feb-2025,202.00,0.25%,0.25%" in first.text
    assert second.text == first.text
    assert calls == 1


def test_nifty50_upstream_failure_is_502(monkeypatch):
    from main import app

    def unavailable():
        raise UpstreamError("Yahoo Finance is unavailable")

    monkeypatch.setattr("main.fetch_nifty50", unavailable)
    response = TestClient(app).get("/nifty-50/sheet")

    assert response.status_code == 502


def test_invalid_scheme_code_is_rejected():
    from main import app

    client = TestClient(app)
    response = client.get("/mutual-fund/not-a-code/sheet")

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid scheme code"


def test_invalid_scheme_from_upstream_is_404(monkeypatch):
    from main import app

    def missing(_scheme_code):
        raise SchemeNotFoundError("No mutual fund scheme found")

    monkeypatch.setattr("main.fetch_mfapi", missing)
    client = TestClient(app)
    response = client.get("/mutual-fund/999999/sheet")

    assert response.status_code == 404


def test_upstream_failure_is_502(monkeypatch):
    from main import app

    def unavailable(_scheme_code):
        raise UpstreamError("MFAPI is unavailable")

    monkeypatch.setattr("main.fetch_mfapi", unavailable)
    client = TestClient(app)
    response = client.get("/mutual-fund/100000/sheet")

    assert response.status_code == 502


def test_success_is_cached(monkeypatch):
    from main import app

    calls = 0

    def fetcher(_scheme_code):
        nonlocal calls
        calls += 1
        return [
            {"date": "21-12-2026", "nav": "110.5000"},
            {"date": "20-12-2026", "nav": "108.5000"},
        ]

    monkeypatch.setattr("main.fetch_mfapi", fetcher)
    client = TestClient(app)

    first = client.get("/mutual-fund/100000/sheet")
    second = client.get("/mutual-fund/100000/sheet")

    assert first.status_code == 200
    assert second.status_code == 200
    assert calls == 1
