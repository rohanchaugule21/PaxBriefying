# Daily PAX Briefing — setup

This setup runs `dmo.PaxCount` on the Windows machine, calculates yesterday's report in Python, then sends the report to a Teams Workflows webhook. It does not send email or call a paid AI service.

## 1. Install the local requirements

Install Python 3.10 or newer, Microsoft ODBC Driver 17 for SQL Server, and these Python packages:

```powershell
python -m pip install pyodbc pandas requests truststore
```

## 2. Configure SQL access and the Teams webhook locally

Keep the existing `config.ini` on the machine that runs the task. Do not upload it, paste it into chat, or commit it. Preserve your current `[database]` and `[app]` values, then add this section:

```ini
[teams]
webhook_url = paste_the_Teams_Workflows_webhook_URL_here
```

Alternatively, set the Windows environment variable `PAX_TEAMS_WEBHOOK_URL` for the account that runs Task Scheduler. The environment variable takes precedence over the `[teams]` setting. The webhook URL is a secret; restrict access to it like a password.

The script expects these existing config entries:

```ini
[database]
server = ...
database = ...
username = ...
password = ...

[app]
customer_key = 1
```

The script calls `EXEC dmo.PaxCount @CustomerKey = ?`. The procedure returns a rolling window based on `FlightDate`; Python selects yesterday using `event_Date`, which the procedure derives from `CAST(MaxEventTime AS date)`. Ask the database owner whether the procedure supports a date argument; if it does, passing the requested event date to SQL can avoid returning unnecessary history.

## 3. Connect the Teams workflow

The Teams Workflows screen shows an active **Send webhook alerts to DailyPaxAgentUpdate** workflow. Use that workflow; do not create another one. Follow [POWER_AUTOMATE_SETUP.md](POWER_AUTOMATE_SETUP.md) to copy its webhook URL and place it in the local configuration above. The Python script sends each report part as an Adaptive Card, which this workflow expects.

## 4. Run once manually

From the project folder:

```powershell
python .\pax_briefing.py
```

The log is written to `pax_briefing.log`. It does not print the database password or webhook URL. Confirm the message parts arrive in the selected Teams channel. If yesterday has no rows, the script posts a no-data notice and does not substitute older rows.

The script uses the Windows native certificate store through `truststore`, with TLS verification enabled. If the Teams request still fails with `CERTIFICATE_VERIFY_FAILED`, ask your IT/network team whether HTTPS inspection is in use and for the approved CA bundle. Set `REQUESTS_CA_BUNDLE` for the account running the script (for a one-run PowerShell check: `$env:REQUESTS_CA_BUNDLE = 'C:\path\to\approved-ca-bundle.pem'`). Requests supports this variable for a trusted CA bundle. Never use `verify=False` to bypass certificate checks.

## 5. Schedule it for 10 AM

The included `task_scheduler.xml` is configured for a daily 10:00 AM run. Edit its Python path, script path, working directory, and run-as account for your machine before importing it. The time uses the Windows machine's local time zone.

In Task Scheduler, import the XML, select the account that can reach SQL Server, and enable **Run whether user is logged on or not** if that account can access the required configuration and network resources while signed out. Run the task manually once from Task Scheduler and confirm the channel post and log.

## What the Teams report contains

- A national overview with totals, peak hour, leading airport, and leading carrier.
- Every airport in the procedure output, with pax, boardings, flights, domestic/international split, and peak hour.
- All 24 national hourly totals, including zero-activity hours.
- Every carrier, region, and airport-destination pair in the output.
- Every airport-carrier combination present in the output.
- A 24-hour profile for every airport in the output.

Long reports are automatically divided into numbered posts and kept below the Teams message limit. The report cannot identify zero-activity airports absent from the stored procedure output; an authoritative airport list is needed to show those as zero. See [TEAMS_BRIEFING_TEMPLATE.md](TEAMS_BRIEFING_TEMPLATE.md) for metric assumptions and presentation details.

## Important data definitions to confirm

Before treating the message as an operational source of record, confirm with the procedure owner:

- Whether summing `total_pax` and `total_Boarding` over returned rows gives the intended totals.
- Whether `event_Date` is the business date for the briefing (the script uses it because it is derived from `MaxEventTime`); use `FlightDate` instead only if the report should follow scheduled flight day.
- Whether `PassengerType` values `D` and `I` mean domestic and international.
- Whether `Airport + Carrier + Flight + FlightDate + Destination` is the correct unique-flight key.
- Which time zone `FlightDate` and `hour` use.

The script labels these calculations explicitly and reports unexpected passenger categories. A wrong source definition cannot be corrected by a language model or message template.
