# Security and sensitive configuration

## Secrets and data

- `config.ini` contains SQL access details and the Teams Workflows webhook URL. Keep it on the scheduled-task machine, restrict file permissions to the task account and administrators, and never commit or share it.
- The webhook URL grants the ability to submit messages to its configured workflow. Treat it like a password. If it is disclosed, disable or recreate the workflow webhook and update the local configuration.
- Do not commit `.env` files, certificates/private keys, logs, database extracts, or screenshots containing secrets. `.gitignore` excludes the common local files; verify staged files before every commit.
- The report is aggregated, but it is still operational business data. Post only to the approved channel and follow the organization's retention and access rules.

## TLS and credentials

The script uses TLS verification. Do not set `verify=False` or weaken certificate checks. If a corporate proxy intercepts HTTPS, ask IT for the approved certificate authority configuration and use the supported trust-store/CA-bundle approach documented in [SETUP.md](SETUP.md).

Use the least-privileged SQL account that can execute `dmo.PaxCount` for the intended `CustomerKey`. Store credentials only in the protected local configuration or an approved secret store. Rotate SQL credentials and webhook URLs according to company policy.

## Reporting a security issue

Do not create a public issue containing credentials, personal data, or production records. Notify the repository owner through the organization's approved private security-reporting channel. Include the affected component and a safe reproduction without secret values.
