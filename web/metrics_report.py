"""Read only daily aggregate counts. Never export profiles or browser identifiers."""
import argparse
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import re
import sqlite3


MIN_SAMPLE = 100
FUNNEL_EVENTS = ("visit", "profile_saved", "reading_viewed")
BREAKDOWN_EVENTS = ("channel_visit", "product_sample_viewed", "product_sample_interest", "premium_interest")
NEW_YEAR_REPORT = "new_year_2027_v1"
EXPERIMENT_PRODUCTS = ("precise_topic_v1", "single_question_v1", NEW_YEAR_REPORT)
PAGE_VIEW = "anonymous_page_view"


def count_unit(events):
    unit = "unique browser sessions per day/event/view"
    exceptions = []
    if "invite_read" in events:
        exceptions.append("invite_read, which counts completed compatibility readings per day")
    if PAGE_VIEW in events:
        exceptions.append(f"{PAGE_VIEW}, which counts successful HTML GET requests per day/page")
    return unit + (" except " + " and ".join(exceptions) if exceptions else "")


def read_counts(path):
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT day, event, view, count FROM metric_counts ORDER BY day, event, view")]


def read_experiment(path, from_day, to_day, deployed_commit):
    """Summarize inclusive KST dates from the daily aggregate table alone."""
    for day in (from_day, to_day):
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            raise ValueError("실험 날짜는 YYYY-MM-DD 형식의 실제 날짜여야 합니다.") from None
    if from_day > to_day:
        raise ValueError("--from-day는 --to-day보다 늦을 수 없습니다.")
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", deployed_commit):
        raise ValueError("--deployed-commit에 Git 커밋 SHA를 입력하세요 (7~40자리 16진수).")

    # Grouping preserves the largest reading bucket as a lower bound on distinct
    # browser sessions. Overlap between dates or reading views is unknown.
    events = FUNNEL_EVENTS + BREAKDOWN_EVENTS + (PAGE_VIEW,)
    placeholders = ", ".join("?" for _ in events)
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")  # Use one snapshot for the counts and the coverage check.
        rows = db.execute(f"""SELECT event, view, SUM(count), MAX(count)
            FROM metric_counts WHERE day BETWEEN ? AND ? AND event IN ({placeholders})
            GROUP BY event, view ORDER BY event, view""", (from_day, to_day, *events)).fetchall()
        # Old versions already counted interest. Never divide it by a later
        # period's page views when the missing days are detectable.
        missing_views = db.execute("""SELECT 1 FROM metric_counts AS interest
            WHERE interest.day BETWEEN ? AND ? AND interest.event = 'product_sample_interest'
              AND interest.view = ? AND interest.count > 0 AND NOT EXISTS (
                SELECT 1 FROM metric_counts AS page WHERE page.day = interest.day
                  AND page.event = ? AND page.view = interest.view AND page.count > 0)
            LIMIT 1""", (from_day, to_day, NEW_YEAR_REPORT, PAGE_VIEW)).fetchone()

    counts = {event: {} for event in events}
    reading_lower_bound = 0
    for event, view, total, largest_bucket in rows:
        counts[event][view] = total
        if event == "reading_viewed":
            reading_lower_bound = max(reading_lower_bound, largest_bucket)

    viewed = counts["product_sample_viewed"]
    interest = counts["product_sample_interest"]
    pages = {page: counts[PAGE_VIEW].get(page, 0) for page in ("home", NEW_YEAR_REPORT)}
    year_views = pages[NEW_YEAR_REPORT]
    year_ratio = None
    if year_views and not missing_views:
        year_ratio = interest.get(NEW_YEAR_REPORT, 0) / year_views
    other_products = sorted((viewed.keys() | interest.keys()).difference(EXPERIMENT_PRODUCTS))
    ratios = {}
    for product in (*EXPERIMENT_PRODUCTS, *other_products):
        views = viewed.get(product, 0)
        clicks = interest.get(product, 0)
        ratios[product] = {
            "interest": clicks, "views": views,
            "ratio": clicks / views if views >= MIN_SAMPLE else None,
            "status": "탐색 지표" if views >= MIN_SAMPLE else "표본 부족",
        }

    report = {
        "timezone": "Asia/Seoul",
        "unit": "sum of " + count_unit(events),
        "window": {"from_day": from_day, "to_day": to_day, "deployed_commit": deployed_commit},
        "totals": {event: sum(counts[event].values()) for event in FUNNEL_EVENTS},
        **{event: counts[event] for event in BREAKDOWN_EVENTS},
        PAGE_VIEW: pages,
        "new_year_interest_per_page_view": year_ratio,
        "sample": {
            "minimum": MIN_SAMPLE,
            "reading_viewed_distinct_lower_bound": reading_lower_bound,
            "status": "하한 충족" if reading_lower_bound >= MIN_SAMPLE else "표본 부족",
        },
        "product_click_to_view": ratios,
        "caveats": [
            "클릭 지표이며 구매 전환율이 아님.",
            "표본 수·동일 세션 기준 한계: 날짜·화면 간 세션 중복을 제거할 수 없으며 쿠키 삭제/다른 기기는 별도 세션.",
            "상품 비율은 같은 상품의 일별 관심 합계 / 일별 열람 합계이며 테마별 노출 분모는 없음.",
            "visit은 배포 전에는 신규 세션 조회부터, 배포 후에는 첫 유효 저장·이용 이벤트부터 집계합니다. 기존 DB 세션은 조회 때 집계합니다.",
            "배포일과 원복일은 제외하고 같은 버전이 적용된 온전한 한국 날짜만 선택하세요. 일별 합계로는 버전이 섞인 날을 판별할 수 없습니다.",
            "신년 페이지 조회당 관심 비율은 일별 관심 합계를 /2027 GET 합계로 나눈 값입니다. 알려진 검색 로봇·링크 미리보기는 제외 배포 이후 빠지지만, 새로고침·미등록 봇·배포 전 조회는 포함하며 개인별 전환을 추적하지 않습니다.",
            "시작일·종료일을 포함한 KST 일별 합계. 배포 커밋은 운영자가 확인한 보고용 태그.",
            "채널 표식은 유입 세션과 상품 행동을 연결하지 않으며 friend 유입을 다른 합계에서 뺄 수 없음.",
        ],
    }
    if missing_views:
        report["caveats"].append("신년 관심 기록이 있지만 해당 페이지 조회가 없는 날짜가 있어 조회 대비 관심 비율을 계산하지 않았습니다.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--from-day", help="First full KST day (YYYY-MM-DD), inclusive")
    parser.add_argument("--to-day", help="Last full KST day (YYYY-MM-DD), inclusive")
    parser.add_argument("--deployed-commit", help="Deployed Git commit SHA for the window")
    args = parser.parse_args()
    window = (args.from_day, args.to_day, args.deployed_commit)
    if any(value is not None for value in window):
        if None in window:
            parser.error("--from-day, --to-day, and --deployed-commit must be supplied together")
        try:
            report = read_experiment(args.database, *window)
        except ValueError as error:
            parser.error(str(error))
    else:
        counts = read_counts(args.database)
        unit = count_unit({row["event"] for row in counts})
        report = {"timezone": "Asia/Seoul", "unit": unit, "counts": counts}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
