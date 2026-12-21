import csv
import io
import json
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from time import monotonic, time

from fastapi import FastAPI, HTTPException, Response


MFAPI_BASE_URL = "https://api.mfapi.in/mf"
YAHOO_NIFTY50_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI"
)
NIFTY50_PERIOD_START = 1735516800
NIFTY50_CACHE_KEY = "nifty-50"
CACHE_TTL_SECONDS = 15 * 60


class SchemeNotFoundError(Exception):
    pass


class UpstreamError(Exception):
    pass


_cache: dict[str, tuple[float, bytes]] = {}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def fetch_mfapi(scheme_code: str) -> list[dict[str, str]]:
    url = f"{MFAPI_BASE_URL}/{scheme_code}"
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "mf-history-api"},
    )

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise SchemeNotFoundError(
                f"No mutual fund scheme found for scheme code {scheme_code}"
            ) from exc
        raise UpstreamError(
            f"MFAPI returned HTTP {exc.code}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise UpstreamError("MFAPI is unavailable") from exc

    if payload.get("status") is not None:
        status = str(payload["status"]).upper()
        if status not in {"SUCCESS", "200"}:
            raise SchemeNotFoundError(
                f"No mutual fund scheme found for scheme code {scheme_code}"
            )

    data = payload.get("data")
    if not isinstance(data, list) or not data:
        raise SchemeNotFoundError(
            f"No NAV history found for scheme code {scheme_code}"
        )
    return data


def fetch_nifty50() -> list[tuple[date, str]]:
    url = (
        f"{YAHOO_NIFTY50_URL}?period1={NIFTY50_PERIOD_START}"
        f"&period2={int(time())}&interval=1d"
    )
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "mf-history-api"},
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise UpstreamError(
            f"Yahoo Finance returned HTTP {exc.code}"
        ) from exc
    except urllib.error.URLError as exc:
        raise UpstreamError(
            f"Yahoo Finance connection failed: {exc.reason}"
        ) from exc
    except TimeoutError as exc:
        raise UpstreamError("Yahoo Finance request timed out") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise UpstreamError("Yahoo Finance returned invalid JSON") from exc

    if not isinstance(payload, dict):
        raise UpstreamError("Yahoo Finance returned an invalid chart response")

    chart = payload.get("chart")
    if not isinstance(chart, dict) or chart.get("error") is not None:
        raise UpstreamError("Yahoo Finance returned an invalid chart response")

    results = chart.get("result")
    if not isinstance(results, list) or not results:
        raise UpstreamError("Yahoo Finance returned no NIFTY 50 history")

    result = results[0]
    if not isinstance(result, dict):
        raise UpstreamError("Yahoo Finance returned invalid NIFTY 50 history")
    timestamps = result.get("timestamp")
    indicators = result.get("indicators")
    quotes = indicators.get("quote") if isinstance(indicators, dict) else None
    quote = quotes[0] if isinstance(quotes, list) and quotes else None
    closes = quote.get("close") if isinstance(quote, dict) else None
    if (
        not isinstance(timestamps, list)
        or not isinstance(closes, list)
        or len(timestamps) != len(closes)
    ):
        raise UpstreamError("Yahoo Finance returned invalid NIFTY 50 history")

    observations: list[tuple[date, str]] = []
    try:
        for timestamp, close in zip(timestamps, closes):
            if close is None:
                continue
            close_value = Decimal(str(close))
            if not close_value.is_finite():
                raise InvalidOperation
            close_value = close_value.quantize(Decimal("0.01"))
            close_date = datetime.fromtimestamp(
                int(timestamp), timezone.utc
            ).date()
            observations.append((close_date, f"{close_value:.2f}"))
    except (InvalidOperation, OverflowError, OSError, TypeError, ValueError) as exc:
        raise UpstreamError("Yahoo Finance returned invalid NIFTY 50 values") from exc

    if not observations:
        raise UpstreamError("Yahoo Finance returned no NIFTY 50 closing values")

    return observations


def parse_mfapi_date(value: str) -> date:
    return datetime.strptime(value, "%d-%m-%Y").date()


def format_nav(value: str) -> str:
    cleaned = value.strip()
    try:
        decimal_value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid NAV value: {value}") from exc
    if not decimal_value.is_finite():
        raise ValueError(f"Invalid NAV value: {value}")
    return cleaned


def format_change(current: str, previous: str) -> str:
    current_nav = Decimal(current)
    previous_nav = Decimal(previous)
    if previous_nav == 0:
        return "0.00%"

    change = ((current_nav - previous_nav) / previous_nav) * Decimal("100")
    return format_percentage(change)


def format_percentage(change: Decimal) -> str:
    change = change.quantize(Decimal("0.01"))
    if change == 0:
        change = Decimal("0.00")
    return f"{change}%"


def build_sheet(
    observations: list[dict[str, str]],
    today: date | None = None,
) -> bytes:
    parsed: list[tuple[date, str]] = []
    for observation in observations:
        try:
            nav_date = parse_mfapi_date(str(observation["date"]).strip())
            nav = format_nav(str(observation["nav"]).strip())
        except (KeyError, ValueError) as exc:
            raise ValueError("MFAPI returned invalid NAV history") from exc
        parsed.append((nav_date, nav))

    return _build_history_sheet(parsed, "nav", "change from last day nav")


def build_nifty50_sheet(observations: list[tuple[date, str]]) -> bytes:
    return _build_history_sheet(
        observations,
        "close",
        "change from last day close",
    )


def _build_history_sheet(
    observations: list[tuple[date, str]],
    value_header: str,
    daily_change_header: str,
) -> bytes:
    parsed = sorted(observations, key=lambda item: item[0])
    if not parsed:
        raise ValueError("No market history to format")

    latest_date = parsed[-1][0]
    cutoff = date(2025, 1, 1)
    first_index = next(
        (index for index, (nav_date, _) in enumerate(parsed) if nav_date >= cutoff),
        len(parsed),
    )

    predecessor_index = first_index - 1
    selected = parsed[first_index:]

    if latest_date.month == 1:
        previous_month_year = latest_date.year - 1
        previous_month = 12
    else:
        previous_month_year = latest_date.year
        previous_month = latest_date.month - 1

    previous_month_nav = next(
        (
            nav
            for nav_date, nav in reversed(parsed)
            if nav_date.year == previous_month_year
            and nav_date.month == previous_month
        ),
        None,
    )
    monthly_change = ""
    if previous_month_nav is not None:
        current_nav = Decimal(parsed[-1][1])
        if current_nav == 0:
            raise ValueError("Latest NAV is zero; cannot calculate monthly change")
        monthly_change = format_percentage(
            ((current_nav - Decimal(previous_month_nav)) / current_nav)
            * Decimal("100")
        )

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        [
            "date",
            value_header,
            daily_change_header,
            "change from last month",
        ]
    )

    previous_nav: str | None = None
    if predecessor_index >= 0:
        previous_nav = parsed[predecessor_index][1]

    for index, (nav_date, nav) in enumerate(selected):
        change = (
            format_change(nav, previous_nav)
            if previous_nav is not None
            else ""
        )
        writer.writerow(
            [
                nav_date.strftime("%d-%b-%Y"),
                nav,
                change,
                monthly_change if index == len(selected) - 1 else "",
            ]
        )
        previous_nav = nav

    return output.getvalue().encode("utf-8")


app = FastAPI(title="MF History API")


def get_cached_sheet(cache_key: str) -> bytes | None:
    now = monotonic()
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached is None:
            return None
        expires_at, sheet = cached
        if expires_at <= now:
            del _cache[cache_key]
            return None
        return sheet


def cache_sheet(cache_key: str, sheet: bytes) -> None:
    with _cache_lock:
        _cache[cache_key] = (monotonic() + CACHE_TTL_SECONDS, sheet)


@app.get("/mutual-fund/{scheme_code}/sheet")
def get_mutual_fund_sheet(
    scheme_code: str,
) -> Response:
    if not scheme_code.isdigit() or int(scheme_code) <= 0:
        raise HTTPException(status_code=400, detail="Invalid scheme code")

    cached = get_cached_sheet(scheme_code)
    if cached is not None:
        return Response(content=cached, media_type="text/csv")

    try:
        observations = fetch_mfapi(scheme_code)
        sheet = build_sheet(observations)
    except SchemeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    cache_sheet(scheme_code, sheet)

    return Response(content=sheet, media_type="text/csv")


@app.get("/nifty-50/sheet")
def get_nifty50_sheet() -> Response:
    cached = get_cached_sheet(NIFTY50_CACHE_KEY)
    if cached is not None:
        return Response(content=cached, media_type="text/csv")

    try:
        observations = fetch_nifty50()
        sheet = build_nifty50_sheet(observations)
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    cache_sheet(NIFTY50_CACHE_KEY, sheet)
    return Response(content=sheet, media_type="text/csv")
