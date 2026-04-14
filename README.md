# nycjobs

Hourly watcher for NYC City Jobs listings matching:

- Category: `Technology, Data & Innovation`
- Experience: `Manager/Executive` and `Non-Manager`
- Minimum salary: `$180,000`

## What it does

- Runs the query against `https://cityjobs.nyc.gov/jobs`.
- Stores a local baseline on the **first run** and sends **no** notification.
- On the second run and later, sends notifications only when new jobs appear.
- Sends alerts to:
  - Text: `917-699-7955` (via Twilio)
  - Email: `weilin888@gmail.com` (via SMTP)

## Files

- `job_watcher.py` – main script
- `.env.example` – required environment variables
- `run_hourly.sh` – helper script suitable for cron
- `run_hourly.ps1` – helper script suitable for Windows Task Scheduler

## Setup

1. Copy env template and fill values:

   ```bash
   cp .env.example .env
   # Edit .env with your credentials
   ```

2. Export env vars before running (example):

   ```bash
   set -a
   source .env
   set +a
   ```

   On Windows PowerShell, `run_hourly.ps1` automatically loads `.env` from the project folder.

3. First manual run (creates baseline only):

   ```bash
   python3 job_watcher.py
   ```

## Schedule hourly on Windows (Task Scheduler)

1. Open **Task Scheduler** → **Create Task**.
2. In **General**:
   - Name: `NYC Jobs Watcher`
   - Select **Run whether user is logged on or not**.
3. In **Triggers**:
   - New Trigger → Begin the task: **On a schedule**
   - Settings: **Daily**
   - Recur every: **1 day**
   - Repeat task every: **1 hour**
   - For a duration of: **Indefinitely**
4. In **Actions**:
   - Action: **Start a program**
   - Program/script: `powershell.exe`
   - Add arguments:

     ```powershell
     -ExecutionPolicy Bypass -File "C:\path\to\nycjobs\run_hourly.ps1"
     ```

5. Put your `.env` file next to `job_watcher.py` and `run_hourly.ps1`.

### Optional: create the hourly task from command line

```powershell
schtasks /Create /TN "NYC Jobs Watcher" /SC HOURLY /MO 1 /TR "powershell.exe -ExecutionPolicy Bypass -File \"C:\path\to\nycjobs\run_hourly.ps1\"" /F
```

## Schedule hourly on Linux/macOS (cron)

Open crontab:

```bash
crontab -e
```

Add this line (update path if needed):

```cron
0 * * * * cd /workspace/nycjobs && set -a && source .env && set +a && ./run_hourly.sh >> watcher.log 2>&1
```

This executes at minute 0 of every hour.

## Notes

- SMS uses Twilio REST API credentials.
- Email uses standard SMTP with STARTTLS.
- The job state is stored in `.job_watcher_state.json` by default.
