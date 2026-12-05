# Daily PAX Briefing — Teams message template

## Purpose

Give channel readers a complete, readable picture of yesterday's passenger activity without requiring Power BI. Generate every list from the stored procedure output so airports and carriers added later appear automatically. Do not use an ML model to calculate or paraphrase metrics: Python computes the figures and fills this template deterministically.

## Recommended delivery

Post a short overview message first, then one or more detail messages in the same Teams channel. Keep each webhook post below 20 KB to leave room under Teams' 28 KB incoming workflow message limit. Split long sections at airport or carrier boundaries and label each part (for example, `Airport detail 1 of 3`). Never silently truncate a list. The overview should say how many detail posts follow.

## Overview message

```text
✈️ DAILY PASSENGER BRIEFING — {report_date}

NATIONAL OVERVIEW
{airport_reporting_count} airports reported activity, handling {total_pax} passengers and {total_boardings} boardings across {total_flights} flights.
The busiest hour nationally was {peak_hour}:00–{next_hour}:00 with {peak_hour_pax} passengers ({peak_hour_boardings} boardings).
Domestic: {domestic_pax} ({domestic_share}%) | International: {international_pax} ({international_share}%).
{highest_airport_sentence}
{leading_carrier_sentence}

DATA CHECK
Procedure rows: {row_count} | Airports with activity: {airport_reporting_count} | Airports in reference list: {known_airport_count or "not supplied"}
{data_quality_note}

DETAILS
This briefing has {detail_post_count} detail post(s): all-airport summary, hourly activity, carrier summary, and regional summary. {missing_activity_note}
```

`highest_airport_sentence` and `leading_carrier_sentence` should include name/code and passenger count, plus boardings and flights when available. Do not imply every airport in the network reported activity when the procedure output only includes airports with rows.

## Detail post: all airports

Include every airport present in the procedure result, sorted by passenger count descending. Do not limit this to a top-five list. Include a row for every airport, even if it has zero passengers when an authoritative airport reference list is available.

```text
ALL-AIRPORT SUMMARY — Part {part_number} of {part_count}
Airport | Pax | Boardings | Flights | Domestic pax | International pax | Intl share | Peak hour
{one generated row per airport}

Network total: {total_pax} pax | {total_boardings} boardings | {total_flights} flights
```

The output should state that airport rows use the `Airport` field and explain whether `Pax` means unique passengers or the sum of the procedure's `total_pax` values, as confirmed by the data owner.

## Detail post: national hourly activity

Show all 24 hours, including zero-activity hours, so readers can see the full day's shape and the peak is easy to verify.

```text
HOURLY ACTIVITY — all airports
Hour | Pax | Boardings | Flights
00:00 | ...
...
23:00 | ...

Peak: {peak_hour}:00–{next_hour}:00 — {peak_hour_pax} pax, {peak_hour_boardings} boardings
```

## Detail post: carriers

List every carrier in the day's data, sorted by pax descending. This avoids hiding smaller operators and automatically includes new carrier codes.

```text
CARRIER SUMMARY — Part {part_number} of {part_count}
Carrier | Pax | Boardings | Flights | Intl pax | Domestic pax | Share of national pax
{one generated row per carrier}

Leading carrier: {carrier_code} — {carrier_pax} pax across {carrier_flights} flights ({carrier_share}% of national pax).
```

## Detail post: regions

List every region present, sorted by pax descending.

```text
REGIONAL SUMMARY
Region | Airports with activity | Pax | Boardings | Flights | Intl share
{one generated row per region}
```

## Airport-carrier and hourly appendices

The implementation posts every airport-carrier combination, every airport-destination pair, and a 24-hour pax/boarding/flight profile for every airport. It divides these appendices into numbered messages below the size limit. This keeps airport-specific airline and destination activity visible as airports and carriers are added.

```text
AIRPORT DETAIL — {airport_name} ({airport_code})
Airport | Carrier | Pax | Boardings | Flights
{every carrier for every airport, with pax, boardings, and flights}

Airport | Destination | Pax | Boardings | Flights
{every destination for every airport, with pax, boardings, and flights}

For each airport: hourly profile from 00:00 through 23:00, including zero hours
```

If a complete flight-level manifest is required, send it as a generated CSV/HTML/Excel artifact or host it in an approved internal location and include a link. Do not cram raw flight rows into a Teams message; the webhook has a message-size limit.

## Data and wording rules

- Use `event_Date` to select yesterday for an operational "passengers handled" briefing because the procedure derives it from `CAST(MaxEventTime AS date)` and derives `hour` from the same event timestamp. `FlightDate` is the scheduled flight date and may differ. If there are no rows for the event date, post a clear no-data/error notice; never substitute the full procedure result.
- Use the procedure's actual `total_pax` and `total_Boarding` definitions. Confirm whether summing the returned rows produces valid totals and whether rows can repeat a flight across passenger types or hours.
- Derive the flight count from a documented unique-flight key. Confirm the key with the data owner; do not assume that counting rows equals counting flights.
- Treat `PassengerType = I` as international and other values as domestic only if the data owner confirms that coding rule. Otherwise show the raw categories separately.
- Calculate shares against the same total used in the displayed counts; show `N/A` when the denominator is zero.
- Confirm the timezone used by SQL Server for `MaxEventTime`, which defines `event_Date` and `hour`.
- If the stored procedure does not return airports with no activity, it cannot distinguish a zero-operation airport from an airport absent from the result. Use an authoritative airport reference list to show all airports and zero-fill missing ones.
- Keep exact metric counts in the tables. Use rounded values only in prose, and make rounding explicit.
- Include a generated-at timestamp and a visible data-quality note when airport codes, passenger types, dates, or required values are blank or unexpected.

## Why there is no ML step

This is a reporting problem with known fields and exact arithmetic. A deterministic template gives consistent wording while preserving precise numbers. A language model could misstate a number or invent context; it adds no value unless the team later wants commentary that interprets trends against historical baselines or known operational events.
