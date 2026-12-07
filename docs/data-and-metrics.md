# Data source and metric definitions

This document explains what the report currently calculates from the supplied `dmo.PaxCount` procedure. It describes implementation behavior; it is not a substitute for the database owner's approved business definitions.

## Source procedure

The application executes:

```sql
EXEC dmo.PaxCount @CustomerKey = ?
```

The parameter value comes from `[app] customer_key` in the local `config.ini` (default `1`). Python does not pass a date to the stored procedure.

The procedure reads `[dmo].[PaxHourlyDetails]`, joins `[dmo].[dim_airport]` by airport code, region, and customer key, and filters to the configured customer. The supplied version also applies:

```sql
DATEDIFF(day, CAST(FlightDate AS date), GETDATE()) <= 91
```

That is a rolling window based on SQL Server's `GETDATE()` and `FlightDate`. It does not constrain the result to yesterday. Because there is no lower-bound condition, future `FlightDate` values also satisfy `DATEDIFF(...) <= 91`; the database owner should review the intended date range. Applying a function to the date column may also affect index use; any query change belongs with the procedure owner.

## Returned columns and meanings

| Procedure output | Supplied SQL expression | How the agent uses it |
|---|---|---|
| `Region` | `P.Region` | Regional grouping. |
| `Airport` | `Airport` | Origin airport grouping. |
| `FlightDate` | `FlightDate` | Scheduled flight date; included in the flight identity key and logged for coverage. |
| `Carrier` | `AirlineCode` | Carrier grouping. |
| `Flight` | `FlightNumber` | Flight identity component. |
| `Destination` | `DestinationAirport` | Route grouping and flight identity component. |
| `PassengerType` | `PassengerType` | Split into `D` and `I` in the report; other values are retained and called out. |
| `event_Date` | `CAST(MaxEventTime AS date)` | Python's report-date field for “passengers handled yesterday.” |
| `hour` | `DATEPART(HOUR, MaxEventTime)` | Event-hour grouping and peak-hour calculations. |
| `total_pax` | `COUNT(CheckInSequenceNumber)` | Procedure passenger measure; Python sums the grouped values. |
| `total_Boarding` | `COUNT(DISTINCT MaxEventTime)` | Procedure boarding measure; Python sums the grouped values. |
| `CustomerKey` | `p.CustomerKey` | Tenant/customer partition key; used as the procedure argument. |

## Report date choice

The procedure returns both flight and event dates. The script uses:

```text
report_date = local machine date - 1 day
selected rows = rows whose event_Date equals report_date
```

This matches the operational question “how many passengers were handled yesterday?” because `event_Date` and `hour` are both derived from `MaxEventTime`. `FlightDate` answers a different question: which scheduled flight date the row belongs to. If the business wants the report by scheduled departure date, change the Python filter only after confirming that definition with operations and the procedure owner.

The machine's local date defines “yesterday,” while SQL Server's `GETDATE()` controls the source rolling window. Confirm that SQL Server's `MaxEventTime` timezone, the Windows machine timezone, and the intended operational timezone agree, especially near midnight.

## Aggregation rules in Python

### Passenger and boarding totals

The national and group totals are sums of `total_pax` and `total_Boarding` returned by the procedure for selected event-date rows. The procedure groups by airport, flight date, airline, flight number, destination, passenger type, event date, hour, and customer key.

These names do not independently prove unique passenger or physical boarding counts. In particular, `total_Boarding` is based on distinct `MaxEventTime` values, not an explicit boarding identifier in the supplied query. Confirm these definitions and any duplicate-row behavior with the data owner.

### Flight counts

The script estimates a distinct flight using this composite key:

```text
Airport + Carrier + Flight + FlightDate + Destination
```

It counts distinct composite keys nationally and within each displayed group. This is an application assumption, not a key declared by the procedure. Confirm whether the key should also include a service date, leg identifier, or another field.

### Passenger categories

- `PassengerType = D` is presented as domestic.
- `PassengerType = I` is presented as international.
- Unexpected values are retained in overall totals and added to a data-quality note. The domestic and international subtotals do not include those other values.

Confirm the code meanings with the source owner. If there are new passenger categories, the report will flag them instead of silently treating them as domestic.

### Peak hour and hourly profiles

- The national peak is the hour with the highest sum of procedure `total_pax` across all selected rows.
- The report displays all 24 hours for the national profile and each returned airport. Missing hours are zero-filled.
- Invalid, fractional, or out-of-range hours are excluded from hourly profiles and noted. Their passenger and boarding measures remain in daily totals.
- The hourly `Flights` value counts distinct composite flight keys represented in that hour. It is not a guarantee that hourly flight counts sum to the daily distinct-flight total.

### Airports and zero activity

Airport counts and rows come from distinct airport values present in the selected procedure result. The procedure output contains no independent list of all 47 airports, so the agent cannot tell whether an airport absent from the result had zero activity, was omitted upstream, or was filtered out. To report zeroes for every airport, provide an authoritative airport reference list and join it to the aggregates.

## Data validation checklist for sign-off

Before using the briefing as an operational source of record, the process owner and database owner should agree on:

1. Whether `event_Date` is the correct reporting date and the timezone in which `MaxEventTime` is stored.
2. Whether `COUNT(CheckInSequenceNumber)` is the approved passenger total.
3. Whether `COUNT(DISTINCT MaxEventTime)` is the approved boarding total.
4. The authoritative flight identity key.
5. The meanings and allowed values of `PassengerType`.
6. Whether the 91-day `FlightDate` filter is intended, including a future-date upper bound.
7. How to identify zero-activity airports and missing upstream data.

Changing the template cannot correct a source-measure definition. Any procedure changes should be reviewed and deployed by the SQL/database owner.
