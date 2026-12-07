# Operations runbook

This guide is for the person who installs, schedules, and supports the daily briefing job. It assumes the database procedure and Teams channel already exist.

## Deployment checklist

### 1. Prepare the Windows machine

- Confirm Python 3.10 or newer is installed.
- Install Microsoft ODBC Driver 17 for SQL Server.
- Install project dependencies from the repository root:

  ```powershell
  python -m pip install -r requirements.txt
  ```

- Ensure the scheduled-task account can reach SQL Server and the Teams Workflows HTTPS endpoint.

### 2. Prepare the local configuration

- Copy `config.example.ini` to `config.ini` beside `pax_briefing.py`.
- Fill in SQL server, database, SQL login, password, and the correct `CustomerKey`.
- Put the Teams Workflows webhook URL in `[teams] webhook_url`, or set `PAX_TEAMS_WEBHOOK_URL` for the task account.
- Restrict file permissions to the task account and administrators who maintain the job.
- Never commit or transmit `config.ini`; `.gitignore` excludes it.

### 3. Prepare Teams Workflows

- Use the channel's **Send webhook alerts to a channel** workflow template, or an equivalent active workflow configured to receive Adaptive Cards and post them to the intended channel.
- Copy the URL from the workflow and save it locally as described above.
- Assign a co-owner so the workflow is not tied to one person.
- Treat the URL as a secret. If exposed, turn off or delete that workflow, create a replacement, and update local configuration.

### 4. Run a manual deployment check

From the repository folder:

```powershell
python .\pax_briefing.py
```

Check that:

- The log shows the procedure row count and date coverage for `FlightDate` and `event_Date`.
- The report date matches yesterday in the Windows machine's time zone.
- The Teams channel receives the overview and any numbered detail cards.
- If no `event_Date` rows exist, the channel receives a no-data notice. That is a data-readiness signal, not a successful data report.

## Configure Task Scheduler

`task_scheduler.xml` is a template. Before importing, replace the sample account, Python executable, script path, working directory, and start date with values for the deployment machine. The scheduled time is 10:00 local machine time.

Configure the task to use the account that has SQL access and can read the local `config.ini`. If it runs while the user is logged out, verify that the account has all required network access and the webhook environment variable if one is used. The supplied XML uses least privilege, runs only when network access is available, allows battery operation, and retries a failed run twice at 10-minute intervals.

After import, run the task manually once from Task Scheduler. Confirm **Last Run Result**, the log, and the Teams channel.

## Daily monitoring

Expected successful log events include:

```text
PAX briefing starting; report date: YYYY-MM-DD
Connecting to SQL Server and executing dmo.PaxCount (CustomerKey=...)
Stored procedure returned ... rows
event_Date coverage returned by dmo.PaxCount: ...; rows for report date: ...
Posted Teams message ... of ...
Briefing complete; sent ... Teams message(s)
```

Review the log for:

- `event_Date` coverage and target-date row count.
- Whether the daily report date is actually present.
- Number of messages posted. If the run fails after some cards have posted, a retry can create duplicates because the program has no delivery idempotency key.
- HTTP failures, SQL connection errors, required-column changes, unexpected passenger types, or invalid hours.

Do not send raw logs to public issue trackers. They may include internal server names or operational details.

## Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| `No procedure rows were returned for event_Date ...` | The source result has no event rows for the report date, or the selected date definition/time zone differs from expectation. | Compare both date columns in the log and in SSMS. Confirm source refresh time, `MaxEventTime` timezone, and business date with the data owner. Do not substitute older rows. |
| Procedure returns many rows but the target-date count is zero | The procedure returns a rolling `FlightDate` window; it is not called with yesterday's date. | Check whether `event_Date` or `FlightDate` matches the operational report date and confirm the business rule before changing the filter. |
| `KeyError` for config section or key | Local `config.ini` is incomplete or has a section name mismatch. | Compare with `config.example.ini`; keep real values local. |
| SQL login or connection failure | Wrong host/database/login, missing ODBC driver, firewall, or account lacks network rights. | Verify local settings and SQL access with the database owner. Do not paste passwords into logs or chat. |
| `CERTIFICATE_VERIFY_FAILED` / self-signed chain | Python does not trust the TLS certificate presented by the network path, often due to HTTPS inspection. | Ask IT for the approved CA bundle. Use `REQUESTS_CA_BUNDLE` or the Windows trust store. Keep certificate verification enabled; never set `verify=False`. |
| HTTP 400 | Workflow is not configured for the Adaptive Card payload used by the script. | Confirm the active channel webhook workflow accepts Adaptive Cards. |
| HTTP 401/403 or webhook unavailable | URL is stale, workflow is disabled, or tenant policy changed. | Check workflow status. If URL was exposed, replace the workflow URL and local configuration. |
| One card arrived but later detail cards did not | A later sequential webhook request failed. | Inspect run history and logs; re-running can post earlier cards again. |
| `ImportError: truststore` | Dependency missing from the Python installation used by the task. | Run `python -m pip install -r requirements.txt` using that same Python executable. |
| pandas DBAPI warning | pandas warns that raw `pyodbc` DBAPI connections are not its primary supported connection interface. | The warning is not itself a SQL failure; confirm the subsequent row-count log. |

## Data availability and refresh timing

The task is scheduled for 10:00, but report readiness depends on when the source system publishes yesterday's `MaxEventTime` records. If the event-date rows arrive later, coordinate the schedule with the source owner. The current job sends a no-data notice and does not poll or delay automatically.

## Change and release process

1. Review code and documentation changes locally.
2. Never stage `config.ini`, logs, production extracts, or webhook URLs.
3. Commit to the repository's `main` branch or an approved feature branch according to team policy.
4. Deploy by copying the approved script/docs to the scheduled-task folder; do not overwrite the local config.
5. Run a manual check and monitor the next scheduled task.

There is currently no automated test suite in this repository. Production deployment checks should use an approved non-production database or controlled sample data; never use credentials in source control.
