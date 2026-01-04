#!/usr/bin/env python3
import argparse
import csv
import random
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse


SESSION_COLUMNS = [
    "session_id",
    "website_id",
    "browser",
    "os",
    "device",
    "screen",
    "language",
    "country",
    "region",
    "city",
    "distinct_id",
    "created_at",
]

EVENT_COLUMNS = [
    "event_id",
    "website_id",
    "session_id",
    "visit_id",
    "created_at",
    "url_path",
    "url_query",
    "referrer_path",
    "referrer_query",
    "referrer_domain",
    "page_title",
    "event_type",
    "hostname",
]


@dataclass
class SessionRow:
    session_id: str
    visit_id: str
    created_at: datetime
    browser: Optional[str] = None
    os: Optional[str] = None
    device: Optional[str] = None
    country: Optional[str] = None
    region: Optional[str] = None
    city: Optional[str] = None
    referrer_domain: Optional[str] = None
    referrer_path: Optional[str] = None
    referrer_query: Optional[str] = None


@dataclass
class PageRow:
    hostname: str
    path: str
    query: Optional[str]
    pageviews: int


@dataclass
class DailyTotals:
    visits: int
    pageviews: int


def safe_sql_value(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, datetime):
        return f"'{value.isoformat()}'"
    if isinstance(value, str):
        escaped = value.replace("'", "''").replace(chr(0), '')
        return f"'{escaped}'"
    return f"'{str(value)}'"


def parse_date(date_string: str) -> date:
    return datetime.strptime(date_string, "%Y-%m-%d").date()


def parse_int(value: str) -> int:
    if value is None:
        return 0
    value = value.strip()
    if not value:
        return 0
    try:
        return int(float(value))
    except ValueError:
        return 0


def find_export_file(input_dir: Path, prefix: str) -> Optional[Path]:
    matches = sorted(input_dir.glob(f"{prefix}*.csv"))
    if not matches:
        return None
    return matches[-1]


def random_time_for_day(target_day: date, rng: random.Random) -> datetime:
    seconds = rng.randint(0, 86399)
    return datetime.combine(target_day, time(0, 0, 0)) + timedelta(seconds=seconds)


def normalize_device(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    value = value.strip().lower()
    if "desktop" in value:
        return "desktop"
    if "tablet" in value:
        return "tablet"
    if "mobile" in value:
        return "mobile"
    return value[:20] if value else None


def normalize_browser(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    browser = value.strip().lower()
    if "chrome" in browser:
        return "chrome"
    if "edge" in browser:
        return "edge-chromium"
    if "firefox" in browser:
        return "firefox"
    if "opera" in browser:
        return "opera"
    if "mobile safari" in browser:
        return "ios"
    if "safari" in browser:
        return "safari"
    if "yandex" in browser:
        return "yandexbrowser"
    if "samsung" in browser:
        return "samsung"
    if "google search app" in browser:
        return "chromium-webview"
    if "silk" in browser:
        return "silk"
    return browser[:20]


def normalize_os(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    os_value = value.strip().lower()
    if "linux" in os_value or "ubuntu" in os_value:
        return "Linux"
    if "chrome" in os_value:
        return "Chrome OS"
    if "windows" in os_value:
        return "Windows 10"
    if "ios" in os_value:
        return "iOS"
    if "mac" in os_value:
        return "Mac OS"
    if "android" in os_value:
        return "Android OS"
    return value[:20]


def parse_referrer(referrer: Optional[str]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    if not referrer:
        return None, None, None
    referrer = referrer.strip()
    if not referrer:
        return None, None, None
    if "://" not in referrer:
        domain = referrer
        return domain[:500], "/", ""
    parsed = urlparse(referrer)
    domain = parsed.hostname or referrer
    path = parsed.path or "/"
    query = f"?{parsed.query}" if parsed.query else ""
    return domain[:500], path[:500], query[:500]


def parse_page_path(page: str) -> Tuple[str, Optional[str]]:
    if not page:
        return "/", None
    page = page.strip()
    if not page:
        return "/", None
    if "?" in page:
        path, query = page.split("?", 1)
        return normalize_path(path), query[:500]
    return normalize_path(page), None


def normalize_path(path: str) -> str:
    if not path:
        return "/"
    if path.startswith("http://") or path.startswith("https://"):
        parsed = urlparse(path)
        path = parsed.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    return path[:500]


def load_daily_totals(path: Path) -> Dict[date, DailyTotals]:
    totals: Dict[date, DailyTotals] = {}
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            day = parse_date(row["date"])
            visits = parse_int(row.get("visits", "0"))
            pageviews = parse_int(row.get("pageviews", "0"))
            totals[day] = DailyTotals(visits=visits, pageviews=pageviews)
    return totals


def load_pages(path: Path) -> Dict[date, List[PageRow]]:
    pages: Dict[date, List[PageRow]] = {}
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            day = parse_date(row["date"])
            hostname = row.get("hostname", "") or ""
            page = row.get("page", "") or "/"
            pageviews = parse_int(row.get("pageviews", "0"))
            if pageviews <= 0:
                continue
            path_value, query = parse_page_path(page)
            pages.setdefault(day, []).append(
                PageRow(hostname=hostname[:100], path=path_value, query=query, pageviews=pageviews)
            )
    return pages


def load_breakdown(path: Path, key_fields: List[str], count_field: str) -> Dict[date, List[Tuple[Tuple[str, ...], int]]]:
    breakdown: Dict[date, List[Tuple[Tuple[str, ...], int]]] = {}
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            day = parse_date(row["date"])
            count = parse_int(row.get(count_field, "0"))
            if count <= 0:
                continue
            key = tuple((row.get(field) or "").strip() for field in key_fields)
            breakdown.setdefault(day, []).append((key, count))
    return breakdown


def expand_values(values: List[Tuple[Tuple[str, ...], int]], total: int, rng: random.Random) -> List[Tuple[str, ...]]:
    expanded: List[Tuple[str, ...]] = []
    for key, count in values:
        expanded.extend([key] * count)
    if len(expanded) < total:
        expanded.extend([tuple()] * (total - len(expanded)))
    if len(expanded) > total:
        expanded = expanded[:total]
    rng.shuffle(expanded)
    return expanded


def assign_simple_attribute(
    sessions: List[SessionRow],
    breakdown: List[Tuple[Tuple[str, ...], int]],
    normalizer,
    setter,
    rng: random.Random,
):
    expanded = expand_values(breakdown, len(sessions), rng)
    for session, values in zip(sessions, expanded):
        if not values:
            setter(session, None)
        else:
            setter(session, normalizer(values[0]))


def assign_location(
    sessions: List[SessionRow],
    breakdown: List[Tuple[Tuple[str, ...], int]],
    rng: random.Random,
):
    expanded = expand_values(breakdown, len(sessions), rng)
    for session, values in zip(sessions, expanded):
        if not values:
            session.country = None
            session.region = None
            session.city = None
            continue
        country, region, city = values
        country = (country or "").upper()[:2] if country else None
        region = region[:20] if region and region != "0" else None
        city = city[:50] if city and city != "0" else None
        session.country = country
        session.region = region
        session.city = city


def assign_sources(
    sessions: List[SessionRow],
    breakdown: List[Tuple[Tuple[str, ...], int]],
    rng: random.Random,
):
    expanded = expand_values(breakdown, len(sessions), rng)
    for session, values in zip(sessions, expanded):
        if not values:
            session.referrer_domain = None
            session.referrer_path = None
            session.referrer_query = None
            continue
        referrer = values[0] if values else ""
        domain, path, query = parse_referrer(referrer)
        session.referrer_domain = domain
        session.referrer_path = path
        session.referrer_query = query


def write_batch_insert(
    output_handle,
    table_name: str,
    columns: List[str],
    values_batch: List[List[str]],
    batch_size: int,
):
    if not values_batch:
        return
    for i in range(0, len(values_batch), batch_size):
        batch = values_batch[i : i + batch_size]
        columns_str = ", ".join(columns)
        values_str = ",\n    ".join([f"({', '.join(row)})" for row in batch])
        output_handle.write(f"INSERT INTO {table_name} ({columns_str}) VALUES\n    {values_str};\n\n")


def session_row_to_sql(session: SessionRow, website_id: str) -> List[str]:
    return [
        safe_sql_value(session.session_id),
        safe_sql_value(website_id),
        safe_sql_value(session.browser),
        safe_sql_value(session.os),
        safe_sql_value(session.device),
        "NULL",  # screen
        "NULL",  # language
        safe_sql_value(session.country),
        safe_sql_value(session.region),
        safe_sql_value(session.city),
        "NULL",  # distinct_id
        safe_sql_value(session.created_at),
    ]


def event_row_to_sql(
    session: SessionRow,
    website_id: str,
    created_at: datetime,
    hostname: str,
    path: str,
    query: Optional[str],
) -> List[str]:
    return [
        safe_sql_value(str(uuid.uuid4())),
        safe_sql_value(website_id),
        safe_sql_value(session.session_id),
        safe_sql_value(session.visit_id),
        safe_sql_value(created_at),
        safe_sql_value(path),
        safe_sql_value(query[:500] if query else None),
        safe_sql_value(session.referrer_path),
        safe_sql_value(session.referrer_query),
        safe_sql_value(session.referrer_domain),
        "NULL",  # page_title
        "1",  # event_type
        safe_sql_value(hostname[:100] if hostname else None),
    ]


def build_sessions_for_day(
    day: date,
    visits: int,
    rng: random.Random,
    browsers: List[Tuple[Tuple[str, ...], int]],
    devices: List[Tuple[Tuple[str, ...], int]],
    operating_systems: List[Tuple[Tuple[str, ...], int]],
    locations: List[Tuple[Tuple[str, ...], int]],
    sources: List[Tuple[Tuple[str, ...], int]],
) -> List[SessionRow]:
    sessions = [
        SessionRow(
            session_id=str(uuid.uuid4()),
            visit_id=str(uuid.uuid4()),
            created_at=random_time_for_day(day, rng),
        )
        for _ in range(visits)
    ]

    if sessions:
        assign_simple_attribute(sessions, devices, normalize_device, lambda s, v: setattr(s, "device", v), rng)
        assign_simple_attribute(sessions, browsers, normalize_browser, lambda s, v: setattr(s, "browser", v), rng)
        assign_simple_attribute(sessions, operating_systems, normalize_os, lambda s, v: setattr(s, "os", v), rng)
        assign_location(sessions, locations, rng)
        assign_sources(sessions, sources, rng)

    return sessions


def daterange(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def run_import(
    input_dir: Path,
    website_id: str,
    output_path: Path,
    batch_size: int,
    seed: int,
    date_from: Optional[date],
    date_to: Optional[date],
):
    visitors_file = find_export_file(input_dir, "imported_visitors_")
    pages_file = find_export_file(input_dir, "imported_pages_")

    if not visitors_file or not pages_file:
        print("ERROR: Missing required Plausible export files: imported_visitors_*.csv and imported_pages_*.csv")
        sys.exit(1)

    devices_file = find_export_file(input_dir, "imported_devices_")
    browsers_file = find_export_file(input_dir, "imported_browsers_")
    os_file = find_export_file(input_dir, "imported_operating_systems_")
    locations_file = find_export_file(input_dir, "imported_locations_")
    sources_file = find_export_file(input_dir, "imported_sources_")

    daily_totals = load_daily_totals(visitors_file)
    pages = load_pages(pages_file)

    default_hostname = None
    for day_pages in pages.values():
        for page in day_pages:
            if page.hostname:
                default_hostname = page.hostname
                break
        if default_hostname:
            break

    devices = load_breakdown(devices_file, ["device"], "visits") if devices_file else {}
    browsers = load_breakdown(browsers_file, ["browser"], "visits") if browsers_file else {}
    operating_systems = load_breakdown(os_file, ["operating_system"], "visits") if os_file else {}
    locations = load_breakdown(locations_file, ["country", "region", "city"], "visits") if locations_file else {}
    sources = load_breakdown(sources_file, ["referrer"], "visits") if sources_file else {}

    all_dates = sorted(set(daily_totals) | set(pages))
    if date_from:
        all_dates = [day for day in all_dates if day >= date_from]
    if date_to:
        all_dates = [day for day in all_dates if day <= date_to]

    if not all_dates:
        print("ERROR: No dates to process after applying filters.")
        sys.exit(1)

    rng = random.Random(seed)

    with output_path.open("w", encoding="utf-8") as output_handle:
        output_handle.write("-- Generated SQL migration from Plausible to Umami\n")
        output_handle.write(f"-- Generated on: {datetime.now().isoformat()}\n")
        output_handle.write(f"-- Website ID: {website_id}\n")
        output_handle.write(f"-- Input folder: {input_dir}\n")
        output_handle.write(f"-- Seed: {seed}\n")
        output_handle.write("\nBEGIN;\n\n")
        output_handle.write("SET client_encoding = 'UTF8';\n\n")

        session_batch: List[List[str]] = []
        event_batch: List[List[str]] = []
        total_sessions = 0
        total_events = 0

        for day in all_dates:
            totals = daily_totals.get(day)
            visits = totals.visits if totals else 0
            day_pages = pages.get(day, [])
            day_pageviews = sum(page.pageviews for page in day_pages)
            if not day_pages and totals and totals.pageviews > 0 and default_hostname:
                day_pages = [PageRow(hostname=default_hostname, path="/", query=None, pageviews=totals.pageviews)]
                day_pageviews = totals.pageviews

            if visits == 0 and day_pageviews > 0:
                visits = 1

            sessions = build_sessions_for_day(
                day,
                visits,
                rng,
                browsers.get(day, []),
                devices.get(day, []),
                operating_systems.get(day, []),
                locations.get(day, []),
                sources.get(day, []),
            )

            for session in sessions:
                session_batch.append(session_row_to_sql(session, website_id))
                total_sessions += 1
                if len(session_batch) >= batch_size:
                    write_batch_insert(output_handle, "session", SESSION_COLUMNS, session_batch, batch_size)
                    session_batch = []

            if not sessions or not day_pages:
                continue

            session_order = sessions[:]
            rng.shuffle(session_order)
            session_count = len(session_order)
            if session_count == 0:
                continue

            index = 0
            for page in day_pages:
                for _ in range(page.pageviews):
                    session = session_order[index % session_count]
                    index += 1
                    event_time = session.created_at + timedelta(seconds=rng.randint(0, 1800))
                    end_of_day = datetime.combine(day, time(23, 59, 59))
                    if event_time > end_of_day:
                        event_time = end_of_day
                    event_batch.append(
                        event_row_to_sql(
                            session,
                            website_id,
                            event_time,
                            page.hostname,
                            page.path,
                            page.query,
                        )
                    )
                    total_events += 1
                    if len(event_batch) >= batch_size:
                        write_batch_insert(output_handle, "website_event", EVENT_COLUMNS, event_batch, batch_size)
                        event_batch = []

        if session_batch:
            write_batch_insert(output_handle, "session", SESSION_COLUMNS, session_batch, batch_size)
        if event_batch:
            write_batch_insert(output_handle, "website_event", EVENT_COLUMNS, event_batch, batch_size)

        output_handle.write("COMMIT;\n\n")
        output_handle.write(f"-- Total sessions: {total_sessions}\n")
        output_handle.write(f"-- Total events: {total_events}\n")

    print(f"OK: Wrote {output_path}")
    print(f"Sessions: {total_sessions:,}")
    print(f"Events: {total_events:,}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate Umami SQL inserts from Plausible CSV export",
    )
    parser.add_argument("input_dir", help="Path to Plausible export folder")
    parser.add_argument("website_id", help="Umami website UUID")
    parser.add_argument("-o", "--output", default="plausible_migration.sql", help="Output SQL file")
    parser.add_argument("--batch-size", type=int, default=1000, help="Batch size for INSERT statements")
    parser.add_argument("--seed", type=int, default=1, help="Seed for deterministic randomization")
    parser.add_argument("--date-from", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--date-to", help="End date (YYYY-MM-DD)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    try:
        uuid.UUID(args.website_id)
    except ValueError:
        print("ERROR: website_id must be a valid UUID")
        sys.exit(1)

    input_dir = Path(args.input_dir)
    if not input_dir.exists():
        print(f"ERROR: Input directory not found: {input_dir}")
        sys.exit(1)

    date_from = parse_date(args.date_from) if args.date_from else None
    date_to = parse_date(args.date_to) if args.date_to else None
    if date_from and date_to and date_from > date_to:
        print("ERROR: date-from must be before date-to")
        sys.exit(1)

    run_import(
        input_dir=input_dir,
        website_id=args.website_id,
        output_path=Path(args.output),
        batch_size=max(1, args.batch_size),
        seed=args.seed,
        date_from=date_from,
        date_to=date_to,
    )


if __name__ == "__main__":
    main()
