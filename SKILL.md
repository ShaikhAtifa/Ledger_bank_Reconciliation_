---
name: job-application-tracker
description: Track job applications in a local file. Log applications by stage, flag stale follow-ups, keep a status history, and report response rates by source.
---

# Job Application Tracker

Use this skill when the user wants to track job or internship applications: logging a new application, moving one to a new stage (applied, OA, interview, offer, rejected), adding notes, listing what is in progress, finding applications that need a follow-up, or seeing how their applications are performing by source.

All data stays on the user's machine in one JSON file. The skill makes no network calls and needs only Python 3.9 or newer, with no third-party packages.

## How to run it

The script is `scripts/tracker.py`. Run it from the skill folder with `python3`:

```
python3 scripts/tracker.py add --company "Acme" --role "Data Analyst Intern" --source referral --applied-on 2026-12-01 --notes "Applied via campus portal"
python3 scripts/tracker.py update 1 --status oa --changed-on 2026-12-10
python3 scripts/tracker.py update 1 --notes "Recruiter emailed back"
python3 scripts/tracker.py list
python3 scripts/tracker.py list --status interview --source referral
python3 scripts/tracker.py show 1
python3 scripts/tracker.py reminders
python3 scripts/tracker.py insights
python3 scripts/tracker.py export --out ~/Downloads/applications.csv
```

Add `--json` to `list`, `reminders`, or `insights` when another tool or a script needs machine-readable output. `export` writes one CSV row per application for Excel or Google Sheets. It leaves out the status history, which stays in the JSON file.

### Where the data is stored

- By default: `~/.job-tracker/applications.json`
- To use another file, set the `JOB_TRACKER_FILE` environment variable before running the script.
- Do not edit the JSON by hand unless the user asks. The script validates input and writes the file safely.

## Stages and sources

- **Stages (status):** `applied`, `oa`, `interview`, `offer`, `rejected`
- **Sources:** `portal`, `referral`, `campus`, `other`

## Rules the script applies

- **Follow-up reminders:** an application is flagged when it has been idle for more than 7 days in `applied`, or more than 3 days in `oa` or `interview`. Offers and rejections are never flagged. Results are sorted most idle first.
- **Idle clock:** changing the status resets the idle clock. Editing notes or other details does not.
- **Status history:** every real status change adds a history row with the from-stage, to-stage, and date. Creating an application adds its first row.
- **Insights:**
  - Counts by stage.
  - Response rate by source: the share of applications with at least one transition after creation to a stage other than `applied`.
  - Average days from application to first response, which is `null` until some application has a response.
  - An application created directly at a later stage is not counted as a response.
- **Dates:** "today" is the local date on the user's machine. Dates use `YYYY-MM-DD`.
- **Safe writes:** a failed command leaves the file unchanged. A corrupted file is reported and never overwritten.

## How to respond

- **At the start of each session,** run `reminders` once if the user has tracked applications before. If anything is flagged, mention it briefly at the top of your reply, with the company, role, and days idle. If nothing is flagged, say nothing about it. If the file does not exist yet, skip this check.
- Run the command the user needs, then summarize the result in plain language. Show the table or the JSON only if the user asks for it.
- When the user says they got a reply, an OA, an interview, an offer, or a rejection, update the status with the date they tell you. Ask for the date if it isn't clear, and default to today only if they confirm.
- When the user asks what needs attention, run `reminders` and list the flagged applications with the number of days each has been idle.
- When the user asks how the search is going, run `insights` and explain the numbers. A small sample means the rates are not reliable yet, so say so.
- Keep the user's company names, roles, and notes exactly as they gave them.
- If a command returns an error, show the message and fix the input. Do not delete or rewrite the data file to get past an error.

## Limits

- The tracker only knows what the user records. It cannot check job boards or email.
- It stores data in one local file, with no sync and no backup. Suggest the user copy the file if they want a backup, or run `export` regularly.
- Reminder thresholds are fixed at 7 days for `applied` and 3 days for `oa` and `interview`.

## About

Created by Atifa T. Shaikh.

Copyright (c) 2026 Atifa T. Shaikh. All rights reserved. This skill is licensed for use under the terms of its Agensi listing only.
