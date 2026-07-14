# Registering the daily halt/SSR archiver (Windows Task Scheduler)

The archiver must run **every trading day** — nasdaqtrader.com only retains
about a year of halt history, and the SSR daily files age out too. Run it
shortly after the close (SSR file for date D is posted during/after D's
session; the halts RSS is a live snapshot).

**NOT registered automatically** — run this yourself in an elevated (or
normal, `/SC DAILY` works unelevated for the current user) Command Prompt:

```bat
schtasks /Create ^
  /TN "DaytraderLab\HaltSSRArchiver" ^
  /TR "cmd /c set PYTHONIOENCODING=utf-8&& %USERPROFILE%\daytrader-lab\.venv\Scripts\python.exe %USERPROFILE%\daytrader-lab\data_pipeline\halt_ssr_archiver.py --backfill 3 >> %USERPROFILE%\daytrader-lab\data_pipeline\archive\archiver.log 2>&1" ^
  /SC DAILY /ST 16:45
```

One line (PowerShell-safe — paste into **cmd**, not PowerShell, because of the `^` continuations):

```
schtasks /Create /TN "DaytraderLab\HaltSSRArchiver" /TR "cmd /c set PYTHONIOENCODING=utf-8&& %USERPROFILE%\daytrader-lab\.venv\Scripts\python.exe %USERPROFILE%\daytrader-lab\data_pipeline\halt_ssr_archiver.py --backfill 3 >> %USERPROFILE%\daytrader-lab\data_pipeline\archive\archiver.log 2>&1" /SC DAILY /ST 16:45
```

Notes:

- `--backfill 3` re-checks the previous 3 calendar days each run, so a missed
  day (PC off, holiday weirdness) self-heals. Already-archived raw files are
  not re-downloaded; weekend/holiday dates are skipped cleanly.
- `/ST 16:45` = 4:45 PM **local machine time** (ET box assumed — matches the
  post-close window). If the machine sleeps at 16:45, either pick a later
  time or add `/RI 120 /DU 08:00` to retry every 2h.
- Runs daily incl. weekends — harmless: weekend SSR files don't exist and the
  RSS snapshot is just archived again.
- Output log: `data_pipeline\archive\archiver.log`.

Verify / run now / inspect:

```bat
schtasks /Query /TN "DaytraderLab\HaltSSRArchiver" /V /FO LIST
schtasks /Run   /TN "DaytraderLab\HaltSSRArchiver"
```

Remove (if ever needed):

```bat
schtasks /Delete /TN "DaytraderLab\HaltSSRArchiver"
```
