"""Read recent /2027 feedback from an approved SQLite copy without modifying it."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from unicodedata import category

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins'))
from harujido_web import feedback
from harujido_web.metrics import metric_day


def read_feedback(path, *, limit=20, days=30, today=None):
    """Only the three feedback fields, newest first within the KST retention window."""
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("--limit는 1에서 500 사이의 정수여야 합니다.")
    if type(days) is not int or not 1 <= days <= feedback.RETENTION_DAYS:
        raise ValueError(f"--days는 1에서 {feedback.RETENTION_DAYS} 사이의 정수여야 합니다.")
    today = today or metric_day()
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        rows = db.execute("""SELECT day, campaign, text FROM campaign_feedback
            WHERE campaign = ? AND day BETWEEN ? AND ?
            ORDER BY day DESC, rowid DESC LIMIT ?""",
            (feedback.CAMPAIGN, feedback.first_day(today, days), today, limit))
        return [dict(row) for row in rows]


def terminal_text(text):
    # Free text must not emit terminal escapes, bidi overrides or fake report headers.
    return "".join("\n  " if c == "\n" else " " if category(c) in {"Cc", "Cf", "Zl", "Zp"} else c
                   for c in text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=20, help="Maximum rows (default 20)")
    parser.add_argument("--days", type=int, default=30, help="KST days including today (default 30)")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args()
    try:
        rows = read_feedback(args.database, limit=args.limit, days=args.days)
    except ValueError as error:
        parser.error(str(error))
    except (sqlite3.Error, OSError):
        parser.exit(1, "의견을 읽지 못했습니다. DB 사본과 스키마 버전을 확인하세요.\n")
    if args.format == "json":
        print(json.dumps(rows, indent=2))
    elif not rows:
        print("해당 기간에 받은 의견이 없습니다.")
    else:
        for row in rows:
            print(f"{terminal_text(row['day'])} · {row['campaign']}\n  {terminal_text(row['text'])}")


if __name__ == "__main__":
    main()
