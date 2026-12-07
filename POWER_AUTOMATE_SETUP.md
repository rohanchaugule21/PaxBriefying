# Connect the existing Teams Workflows webhook

Create or use an **active Teams Workflows webhook** configured to post incoming cards to the intended channel. This webhook flow is the receiver; the Python job initiates each report post.

## What to do next

1. In the workflow overview, select **Copy webhook link**.
2. Treat the copied URL as a password. Do not paste it into chat, screenshots, source control, or logs.
3. Add the URL to the local `config.ini` under `[teams] webhook_url`, or set `PAX_TEAMS_WEBHOOK_URL` for the Windows account that runs Task Scheduler. See [SETUP.md](SETUP.md).
4. Add a co-owner in the workflow overview so another administrator can maintain it if the original owner is unavailable.
5. Run the Python script manually once and confirm that the overview and numbered detail cards appear in the channel. Then enable the daily 10:00 AM Task Scheduler job.

## Payload format

This Workflows template says it accepts an Adaptive Card or MessageCard payload. The Python script now wraps each report part in an Adaptive Card and sends it to the copied URL. Do not configure a separate **Post message in a chat or channel** action unless you replace this channel template with a custom flow; this template already handles posting to its selected channel.

The script limits each card's text to 18,000 bytes to leave room below the service's payload limit. Microsoft's webhook documentation also shows the Adaptive Card `type: message` plus `attachments` request structure: [Create an Incoming Webhook](https://learn.microsoft.com/microsoftteams/platform/webhooks-and-connectors/how-to/add-incoming-webhook).

## If the webhook post fails

- Confirm the workflow still shows **Active** and the URL was copied from **Copy webhook link**.
- Re-copy the URL if the workflow was recreated or its webhook link changed; replace the local setting without sharing it.
- Check the flow run history in Workflows and `pax_briefing.log`. The script logs the HTTP status but never logs the URL or response body.
- For `CERTIFICATE_VERIFY_FAILED`, ask IT for the approved CA bundle and set `REQUESTS_CA_BUNDLE` for the scheduled-task account. Keep TLS verification enabled; do not set `verify=False`.
- If Task Scheduler runs under a different Windows account, make sure that account can read `config.ini` or has the `PAX_TEAMS_WEBHOOK_URL` environment variable set.
