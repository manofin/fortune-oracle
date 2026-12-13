"""Report mature D7 visit cohorts using live browser-session receipts."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import time
from zoneinfo import ZoneInfo


def read_retention(path, *, through_day, now, source=None):
    """Include cohorts whose full D+7 through D+13 window has elapsed."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""WITH first_visits AS (
            SELECT r.session_id, min(r.day) AS day
            FROM metric_receipts r JOIN web_sessions s ON s.id = r.session_id
            WHERE r.event = 'visit' AND r.view = 'entry' AND s.expires > :now
            GROUP BY r.session_id
        ), totals AS (
            SELECT day, count(*) AS sessions, sum(EXISTS (
                SELECT 1 FROM metric_receipts r
                WHERE r.session_id = first_visits.session_id AND r.event = 'visit' AND r.view = 'entry'
                    AND r.day BETWEEN date(first_visits.day, '+7 days') AND date(first_visits.day, '+13 days')
            )) AS returned
            FROM first_visits
            WHERE day <= date(:through_day, '-13 days')
                AND (:source IS NULL OR :source = CASE WHEN EXISTS (
                    SELECT 1 FROM metric_receipts r
                    WHERE r.session_id = first_visits.session_id AND r.day = first_visits.day
                        AND r.event = 'invite_reading_viewed' AND r.view = 'invite'
                ) THEN 'invite' ELSE 'entry' END)
            GROUP BY day
        )
        SELECT day, sessions, returned, 1.0 * returned / sessions AS rate FROM totals ORDER BY day
        """, {"now": now, "through_day": through_day, "source": source})
        return [dict(row) for row in rows]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--source", choices=("entry", "invite"),
                        help="Filter by an invite reading view on the first visit day")
    args = parser.parse_args()
    now = time.time()
    today = datetime.fromtimestamp(now, ZoneInfo("Asia/Seoul")).date()
    through_day = (today - timedelta(days=1)).isoformat()
    print(json.dumps(read_retention(args.database, through_day=through_day, now=now, source=args.source),
                     indent=2))


if __name__ == "__main__":
    main()
