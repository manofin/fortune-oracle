"""Compare full KST weeks of narrow today layouts using daily totals alone."""
import argparse
from contextlib import closing
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo


def week_start(value, today):
    try:
        start = date.fromisoformat(value)
    except ValueError:
        raise ValueError("시작일은 YYYY-MM-DD 형식으로 입력하세요.") from None
    if start.isoformat() != value or start > today - timedelta(days=7):
        raise ValueError("한국 시간으로 7일이 모두 지난 기간의 시작일을 YYYY-MM-DD 형식으로 입력하세요.")
    return start


def read_week(db, start, layout):
    days = [(start + timedelta(days=i)).isoformat() for i in range(7)]
    rows = db.execute("""SELECT day, event, view, count FROM metric_counts
        WHERE day BETWEEN ? AND ?
        AND view IN ('narrow_evidence_first', 'narrow_invite_first')
        AND event IN ('today_layout_viewed', 'today_evidence_opened', 'today_invite_created')""",
                      (days[0], days[-1]))
    buckets = {day: {} for day in days}
    for day, event, view, count in rows:
        if view != layout and count:
            raise ValueError("다른 배치가 포함된 기간입니다. 전환일을 제외한 온전한 7일을 선택하세요.")
        if view == layout:
            buckets[day][event] = count
    daily = []
    for day, counts in buckets.items():
        views = counts.get("today_layout_viewed", 0)
        evidence = counts.get("today_evidence_opened", 0)
        invites = counts.get("today_invite_created", 0)
        if not (0 <= evidence <= views and 0 <= invites <= views):
            raise ValueError("근거 펼침 또는 초대 생성 수가 해당 배치의 조회 수와 맞지 않습니다.")
        daily.append(dict(day=day, views=views, evidence_opened=evidence, invites_created=invites))
    totals = {key: sum(row[key] for row in daily)
              for key in ("views", "evidence_opened", "invites_created")}
    views = totals["views"]
    return {
        "layout": layout, "from_day": days[0], "to_day": days[-1], "daily": daily, **totals,
        "days_without_views": [row["day"] for row in daily if not row["views"]],
        "evidence_rate": totals["evidence_opened"] / views if views else None,
        "invite_rate": totals["invites_created"] / views if views else None,
    }


def compare_layouts(path, baseline_start, invite_start=None, *, today=None):
    today = today or datetime.now(ZoneInfo("Asia/Seoul")).date()
    baseline = week_start(baseline_start, today)
    treatment = week_start(invite_start, today) if invite_start is not None else None
    if treatment and treatment < baseline + timedelta(days=7):
        raise ValueError("초대 우선 기간은 기준 기간 7일 뒤부터 시작해야 합니다.")
    report = {
        "timezone": "Asia/Seoul", "unit": "sum of daily unique browser sessions per layout",
        "note": "같은 세션이 여러 날 포함될 수 있습니다. 유입 차이와 조회가 없는 날을 확인하세요.",
    }
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        before = report["baseline"] = read_week(db, baseline, "narrow_evidence_first")
        if treatment:
            after = report["invite_first"] = read_week(db, treatment, "narrow_invite_first")
            report["change_percentage_points"] = {
                key: round(100 * (after[key] - before[key]), 4)
                if before["views"] and after["views"] else None
                for key in ("evidence_rate", "invite_rate")
            }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--baseline-start", required=True, help="First full public KST day of #134 (YYYY-MM-DD)")
    parser.add_argument("--invite-start", help="First full KST day of #135 (YYYY-MM-DD)")
    args = parser.parse_args()
    try:
        report = compare_layouts(args.database, args.baseline_start, args.invite_start)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
