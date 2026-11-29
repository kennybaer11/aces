#!/usr/bin/env python
"""Betano's tennis ace and double-fault odds, collected from this PC.

Betano refuses the posession server (HTTP 403 since about 7 Nov 2026), so
its run_aces.sh still collects results and settles, but the odds that
betken.cz's Tennis page shows are fetched here: store every rung, price,
write tips (odds.py --advise), then tell Telegram (notify.py).

The Windows scheduled task "aces Betano odds" runs this every 5 minutes
with .venv\\Scripts\\pythonw.exe, which opens no window, at normal priority
(4): at the scheduler's default (7, below normal) its runs sat at process
start for hours, from 19 Nov 2026 21:50 on, and blocked every later one. A
run still going when the next is due makes the scheduler skip that one
(IgnoreNew). Output goes to betano_local.log.

Every 30 minutes a run prices every match, as before. In between, a run only
reads Betano's WTA match lists - a few requests - and prices just the matches
with no ace odds stored yet: new to Betano, or listed before their ace
markets were posted (14 of 54 in the ten days to 29 Nov 2026). Tips nearly
always come with a match's first prices and Betano cuts them fast, so a new
match is tipped within five minutes, not up to thirty; a full run every five
minutes would be some 30 requests each time, from the same PC Betano has
already shut the server out of. By hand, a full run:

    .venv\\Scripts\\python.exe betano_local.py --full
"""

import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))

FULL_EVERY = 30 * 60                       # seconds between runs that price everything
LAST_FULL = HERE / "betano_local.last_full"  # touched after each full run that succeeds


def pending_events() -> set[str]:
    """WTA matches Betano lists, still to start, with no ace odds stored."""
    import psycopg
    from aces import betano
    listed = {ev["event_id"] for lg in betano.wta_leagues() for ev in betano.league_events(lg)}
    if not listed:
        return set()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT event_id FROM aces.odds
                        WHERE source = 'betano' AND market LIKE 'aces%%' AND event_id = ANY(%s)""",
                    (list(listed),))
        return listed - {r[0] for r in cur.fetchall()}


with open(HERE / "betano_local.log", "a", encoding="utf-8", buffering=1) as log:
    sys.stdout = sys.stderr = log          # pythonw has no console to write to
    stamp = lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # A full run takes about a minute. One that stalls writes where it stuck
    # and exits, rather than holding the task (one instance at a time) for ever.
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("ACES_WATCHDOG", 900)), exit=True, file=log)
    import traceback
    from dotenv import load_dotenv
    load_dotenv(HERE / ".env")
    logging.basicConfig(level=logging.INFO, stream=log,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")

    # Full run, or only the matches with no ace odds yet. The 2-minute slack
    # keeps a full run on its half-hour slot when the last one ran a bit late.
    full = ("--full" in sys.argv or not LAST_FULL.exists()
            or time.time() - LAST_FULL.stat().st_mtime >= FULL_EVERY - 120)
    only = None
    if not full:
        try:
            only = pending_events()
        except BaseException as e:
            print(f"== {stamp()} quick check failed: {type(e).__name__}: {e}")
            sys.exit(1)
        if not only:
            print(f"== {stamp()} quick check: no new Betano match")
            sys.exit(0)
    print(f"== {stamp()} aces Betano odds"
          + ("" if full else f" - {len(only)} match(es) with no ace odds yet"))

    # On 20 Nov 2026 12:40 a run exited with 1 after ten seconds and logged
    # nothing: whatever escaped went to a stderr already closed. So catch
    # everything, BaseException included, and try once more after a minute.
    code = 1
    for attempt in (1, 2):
        try:
            import odds
            sys.argv = ["odds.py", "--advise"] + ([] if full else ["--only", ",".join(sorted(only))])
            code = odds.main() or 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
        except BaseException as e:
            code = 1
            print(f"== {stamp()} attempt {attempt} failed: {type(e).__name__}: {e}")
            traceback.print_exc()
        if code == 0 or attempt == 2:
            break
        print(f"== {stamp()} exit {code}, retrying in 60 s")
        time.sleep(60)
    if code == 0 and full:
        LAST_FULL.touch()
    # Telegram from here too, so a tip goes out with the run that found it,
    # not at the server's next three-hourly run. notify.py marks what it sent,
    # so the server does not send it again.
    if code == 0:
        try:
            from dotenv import dotenv_values
            env = dotenv_values(r"C:\Users\kenny\posession\scraper\.env")
            for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
                if env.get(k):
                    os.environ[k] = env[k]
            import notify
            sys.argv = ["notify.py"]
            notify.main()
        except BaseException as e:
            print(f"== {stamp()} notify failed: {type(e).__name__}: {e}")
    print(f"== {stamp()} exit {code}")
sys.exit(code)
