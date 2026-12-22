from datetime import date

from fastapi.testclient import TestClient
import pytest

from main import (
    SchemeNotFoundError,
    UpstreamError,
    build_sheet,
    clear_cache,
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


def test_custom_start_date_filters_rows_but_uses_prior_nav_for_daily_change():
    sheet = build_sheet(
        [
            {"date": "03-01-2025", "nav": "102.0000"},
            {"date": "02-01-2025", "nav": "101.0000"},
            {"date": "01-01-2025", "nav": "100.0000"},
        ],
        start_date=date(2025, 1, 2),
    ).decode("utf-8")

    assert "01-Jan-2025" not in sheet
    assert "02-Jan-2025,101.0000,1.00%," in sheet
    assert "03-Jan-2025,102.0000,0.99%," in sheet


def test_monthly_change_uses_previous_month_end_across_year_boundary():
    sheet = build_sheet([
        {"date": "02-01-2026", "nav": "110.0000"},
        {"date": "01-01-2026", "nav": "109.0000"},
        {"date": "31-12-2025", "nav": "100.0000"},
        {"date": "30-12-2025", "nav": "99.0000"},
    ]).decode("utf-8")

    assert "01-Jan-2026,109.0000,9.00%," in sheet
    assert "02-Jan-2026,110.0000,0.92%,9.09%" in sheet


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


def test_custom_start_date_is_a_separate_cache_entry(monkeypatch):
    from main import app

    calls = 0

    def fetcher(_scheme_code):
        nonlocal calls
        calls += 1
        return [
            {"date": "03-01-2025", "nav": "102.0000"},
            {"date": "02-01-2025", "nav": "101.0000"},
            {"date": "01-01-2025", "nav": "100.0000"},
        ]

    monkeypatch.setattr("main.fetch_mfapi", fetcher)
    client = TestClient(app)

    default_response = client.get("/mutual-fund/100000/sheet")
    custom_response = client.get(
        "/mutual-fund/100000/sheet?start_date=2025-01-02"
    )

    assert default_response.status_code == 200
    assert "01-Jan-2025,100.0000" in default_response.text
    assert custom_response.status_code == 200
    assert "01-Jan-2025" not in custom_response.text
    assert "02-Jan-2025,101.0000,1.00%," in custom_response.text
    assert calls == 2


def test_invalid_start_date_is_rejected():
    from main import app

    client = TestClient(app)
    response = client.get(
        "/mutual-fund/100000/sheet?start_date=not-a-date"
    )

    assert response.status_code == 422
