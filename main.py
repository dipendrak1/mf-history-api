import csv
import io
import json
import threading
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal, InvalidOperation
from time import monotonic
from fastapi import FastAPI, HTTPException, Response


MFAPI_BASE_URL = "https://api.mfapi.in/mf"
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


def parse_mfapi_date(value: str) -> date:
    from datetime import datetime

    return datetime.strptime(value, "%d-%m-%Y").date()


def subtract_two_years(value: date) -> date:
    try:
        return value.replace(year=value.year - 2)
    except ValueError:
        return value.replace(year=value.year - 2, day=28)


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

    parsed.sort(key=lambda item: item[0])
    if not parsed:
        raise ValueError("MFAPI returned no NAV history")

    latest_date = parsed[-1][0]
    cutoff = subtract_two_years(latest_date)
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
            "nav",
            "change from last day nav",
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


@app.get("/mutual-fund/{scheme_code}/sheet")
def get_mutual_fund_sheet(
    scheme_code: str,
) -> Response:
    if not scheme_code.isdigit() or int(scheme_code) <= 0:
        raise HTTPException(status_code=400, detail="Invalid scheme code")

    now = monotonic()
    with _cache_lock:
        cached = _cache.get(scheme_code)
        if cached is not None:
            expires_at, sheet = cached
            if expires_at > now:
                return Response(
                    content=sheet,
                    media_type="text/csv",
                )
            del _cache[scheme_code]

    try:
        observations = fetch_mfapi(scheme_code)
        sheet = build_sheet(observations)
    except SchemeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    with _cache_lock:
        _cache[scheme_code] = (monotonic() + CACHE_TTL_SECONDS, sheet)

    return Response(content=sheet, media_type="text/csv")
