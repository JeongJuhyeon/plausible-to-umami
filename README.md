# Plausible -> Umami Importer

Generate SQL inserts for Umami from a Plausible CSV export folder.

This script **synthesizes sessions and pageview events** from Plausible's aggregated exports. Because Plausible exports are pre-aggregated, the importer must make assumptions when reconstructing session/event rows.

## What it imports

- **Pageviews** from `imported_pages_*.csv`
- **Visits** (sessions) from `imported_visitors_*.csv`
- **Session attributes** from breakdown files:
  - devices (`imported_devices_*.csv`)
  - browsers (`imported_browsers_*.csv`)
  - operating systems (`imported_operating_systems_*.csv`)
  - locations (`imported_locations_*.csv`)
  - sources/referrers (`imported_sources_*.csv`)

## What it does **not** import

- Custom events and custom properties (Plausible exports them, Umami's core schema does not store them in the tables this script targets).
- Entry/exit page metrics (these are derived in Umami from events/sessions).
- UTM fields, visit duration, and bounce counts (not represented in Umami's `session` / `website_event` tables).
- Page titles (Plausible exports do not include titles in the aggregated CSVs).

## Assumptions / limitations

- Session attributes are **assigned independently** using daily distributions (no joint correlation across device/browser/OS/location/source).
- Pageview events are distributed across sessions in a round-robin fashion per day.
- If a day has pageviews but zero visits, the importer creates **one synthetic session** so events can be attached.

These trade-offs preserve the **daily totals and per-page pageviews**, but detailed cross-dimension correlations will not match Plausible exactly.

## Usage

```bash
uv run python plausible2umami.py <PlausibleExportFolder> <UmamiWebsiteUUID> \
  --output plausible_migration.sql \
  --batch-size 1000 \
  --seed 1
```

Optional date filters:

```bash
uv run python plausible2umami.py <PlausibleExportFolder> <UmamiWebsiteUUID> \
  --date-from 2025-05-01 --date-to 2025-12-31
```

## Import into Umami

```bash
psql -h localhost -U umami_user -d umami_db -f plausible_migration.sql
```

**Always back up your Umami database before importing.**

## Notes

- You must create the target website in Umami first and supply its website UUID.
- The script targets the same `session` and `website_event` tables used by Umami's core schema.
