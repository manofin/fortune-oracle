# 2027 하루지도 신년 리포트 PDF

저장소 루트에서 실행합니다. 잠금 파일의 Node 브리지, Python Playwright, 로컬 Chromium이 필요합니다. 서양·베딕 점성술과 기문둔갑 계산에는 Skyfield와 검증한 로컬 DE440s 파일을 사용합니다. 설치 및 천체력 해시는 [공개 실행 환경 안내](PUBLIC_SETUP.md)를 참고하세요.

```bash
npm ci --prefix plugins/hermes_ext/harujido/scripts --ignore-scripts --no-audit --no-fund

python -B scripts/build_harujido_new_year_pdf.py \
  --birth-date 1990-06-15 --birth-time 13:37 --gender female \
  --ephemeris /path/to/de440s.bsp \
  --output /tmp/harujido-new-year/known-time.pdf

python -B scripts/build_harujido_new_year_pdf.py \
  --birth-date 1990-06-15 --unknown-time --allow-partial --gender female \
  --output /tmp/harujido-new-year/unknown-time/report.pdf \
  --html-out /tmp/harujido-new-year/unknown-time/report.html \
  --qa-json /tmp/harujido-new-year/unknown-time/report.qa.json \
  --preview-dir /tmp/harujido-new-year/unknown-time

python -B scripts/build_harujido_new_year_pdf.py \
  --samples-dir /tmp/harujido-new-year/samples \
  --ephemeris /path/to/de440s.bsp
```

- 판매용 기본 리포트에는 `--birth-time HH:MM`으로 입력한 현지 시각, 계산된 대운과 자미두수 12궁, 해석에 사용된 다섯 체계가 모두 필요합니다. 하나라도 빠지면 오류에 입력 원문을 표시하지 않고 생성을 중단합니다. `--ephemeris`로 로컬 DE440s 파일을 지정합니다.
- 일부 체계로 단일 리포트를 만들려면 `--allow-partial`을 지정합니다. 출생시각을 모르면 `--unknown-time --allow-partial`을 함께 씁니다. 표지는 포함 및 제외 체계와 그 사유, 대운 미산출 여부를 표시합니다. 시각 미상은 시주 제외와 3주 기준을 고지하며, 절기 경계일에는 확인된 기둥만 표시합니다.
- `--samples-dir`은 가상 성인 3명의 PDF·HTML·PNG와 개별 QA JSON, `qa-summary.json`을 생성합니다. `--ephemeris`를 지정하면 판매용과 같은 기준을 검사하며, 생략하면 부분 계산을 허용합니다. PNG는 로컬 PDF 렌더러가 있으면 PDF를 직접 변환하고, 없으면 Chromium 인쇄 레이아웃을 캡처합니다. 샘플 PDF·PNG는 `/tmp`에 보관하고 Git에 커밋하지 않습니다.

## 입력한 달력과 출생일 표시

`--birth-date`는 기본적으로 양력입니다. 한국 음력은 `--birth-calendar lunar`를 지정하고, 윤달이면 `--birth-leap-month`도 추가합니다. 사주와 대운은 [변환된 양력 날짜](web-lunar-calendar.md)와 입력한 현지 시각으로 계산합니다.

기본 PDF의 ‘계산 근거’에는 양력·한국 음력·한국 음력 윤달 중 어떤 달력을 썼는지 표시합니다. 생년월일과 시각은 숨깁니다. 본인에게만 전달할 단일 리포트에서 `--include-birth-date`를 지정하면 표지에 ‘음력 1987년 8월 23일(양력 1987년 10월 15일)’처럼 날짜를 한 번 표시합니다. 출생시각은 계속 숨깁니다. 이 옵션은 `--samples-dir`과 함께 쓸 수 없습니다. 날짜가 담긴 PDF, HTML, 미리보기 이미지는 공개하지 마세요.

```bash
python -B scripts/build_harujido_new_year_pdf.py \
  --birth-date 1987-08-23 --birth-calendar lunar --include-birth-date \
  --birth-time 14:30 --gender female --ephemeris /path/to/de440s.bsp \
  --output /tmp/harujido-new-year/personal.pdf
```

## 웹 미리보기

`/2027`에서 15쪽 PDF(14,900원 · 판매 준비 중)에 대한 관심 표시나 개선 의견을 받습니다. 미리보기는 **11쪽 주요 시기 → 1쪽 표지 → 2쪽 한 해 요약** 순서로 열립니다. 11쪽은 입춘부터 다음 입춘 전날까지(2027년 2월 4일~2028년 2월 3일)에서 힘을 모을 때와 점검할 때를 고릅니다. 전체 PDF에서 4쪽은 자미두수 12궁 명반, 5쪽은 유년과 격국입니다. 자미두수 시기 자료가 없는 부분 리포트는 두 면을 생략해 13쪽(근거 없는 성향 장이 있으면 표지 목차와 본문에서도 함께 생략해 더 줄어듭니다)이며, 주요 시기·월운·분기 메모는 성향 4장이 모두 포함된 기준 9·10·11쪽입니다.

이미지, 썸네일과 ‘글자로 읽기’ 본문은 모두 저장소에 있는 가상 성인 서준(`sample-02-seojun`)의 같은 리포트에서 만듭니다. 다시 만들려면 위 환경에 PDFium 파이썬 바인딩(`pypdfium2`)과 Pillow를 설치한 뒤 실행합니다.

```bash
python -B scripts/build_harujido_new_year_preview.py --ephemeris /path/to/de440s.bsp
```

전체 PDF는 임시 디렉터리에서 검증 후 삭제합니다. 웹에는 세 쪽의 무손실 WebP, 축소판, 같은 원고의 읽기용 HTML만 둡니다. 웹 실행 환경에는 PDF 도구가 필요하지 않습니다.

## 힘을 모을 때와 점검할 때

11쪽은 아래 여섯 접점이 있는 절기월만 고릅니다. 근거마다 쉬운 풀이, 할 일, 미룰 일, 질문을 따로 두고 계산에 쓴 글자를 함께 적습니다. 문구와 규칙은 `new_year_timing.py`에 있습니다.

| 구분 | 접점 | 조건 |
| --- | --- | --- |
| 힘을 모을 때 | 일지 합 | 태어난 날의 지지와 이달 지지가 육합 |
| 힘을 모을 때 | 대운 육합 | 현재 대운의 지지와 이달 지지가 육합 |
| 힘을 모을 때 | 삼합 완성 | 일지가 든 삼합에서 원국에 없던 글자를 이달이 채움 |
| 점검할 때 | 일지 충 | 태어난 날의 지지와 이달 지지가 육충 |
| 점검할 때 | 대운 충 | 현재 대운의 지지와 이달 지지가 육충 |
| 점검할 때 | 일지 겹침 | 태어난 날의 지지와 이달 지지가 같음(동지, 同支) |

- 한 달에 여럿이 걸리면 점검을 먼저 적고 나머지 근거를 옆에 적습니다. 대운이 있으면 힘을 모을 때는 0~3개, 점검할 때는 2~3개입니다. 개수를 맞추려고 채우지 않습니다.
- 천간합, 삼합 동참, 대운 중첩, 보완·주의 오행은 고르지 않고 월별 표에만 표시합니다.
- 결정을 앞두고 살펴볼 때를 안내할 뿐 사건이나 결과를 예측하지 않습니다. 위험을 줄여 준다거나 여러 체계가 서로를 입증한다고 쓰지 않습니다.

`--calendar-out`을 지정하면 구간마다 시작일 하루짜리 종일 일정이 든 `.ics`를 만듭니다. 일정은 ‘한가함’으로 표시합니다. 캘린더를 공유할 수 있으므로 이름, 출생정보, 간지는 넣지 않습니다. 같은 파일을 다시 가져와도 겹치지 않도록 파일마다 무작위 식별자를 씁니다. 리포트를 새로 만들면 식별자도 바뀝니다.

```bash
python -B scripts/build_harujido_new_year_pdf.py \
  --birth-date 1990-06-15 --birth-time 13:37 --gender female \
  --ephemeris /path/to/de440s.bsp \
  --output /tmp/harujido-new-year/known-time.pdf \
  --calendar-out /tmp/harujido-new-year/known-time.ics
```

## 월운과 분기 메모

표지에 `날짜는 사주 기준`을 표시합니다. 표지와 11~13쪽의 날짜는 입춘부터 다음 입춘 전날까지 한국 시간(`Asia/Seoul`)을 사용합니다. 절입 시각은 DE440s를 우선 사용하고, 사용할 수 없으면 `lunar-javascript`의 절입 순간을 한국 시간으로 환산합니다. 월운 구간은 절입일에 시작해 다음 절입일 전날에 끝납니다. 웹 세운의 날짜 계약은 기존과 같습니다.

12쪽은 일지의 합·충·겹침·삼합, 현재 대운과 월운의 접점, 보완·주의 오행을 월별 실천과 연결합니다. 같은 접점이 여러 달에 걸리면 앞선 달에 쓰지 않은 실천을 고릅니다. 준비한 문장을 다 쓰면 접점이 없는 달의 실천에서 고릅니다. 13쪽은 분기마다 우선순위가 높은 달을 골라 질문과 기록란을 제공합니다. 질문은 과반을 얻은 장의 방향만 인용하고, 그런 장이 없으면 기존의 일반 질문을 사용합니다. 대운 미산출 리포트는 일지와 확인된 오행·성향으로 구성합니다.

## 출력 QA

HTML과 PDF에서 입력 생년월일과 시각의 원문 노출을 검사합니다. 날짜는 ISO·한국어·점 표기를 확인합니다. HTML에서 30자 이상 블록이 문서에 두 번 나오거나, 30자 이상 문장이 같은 시트에 두 번 또는 문서에 세 번 나오면 생성을 중단합니다. 문장부호로 끝나는 15~29자 문장의 반복은 QA JSON에 집계합니다. 월별 표에서 같은 십성이 다시 오면 첫 달을 양력 월로 짚고 실천을 점검하도록 안내합니다.

Chromium은 로컬 파일만 읽도록 오프라인으로 실행합니다. 렌더 중 외부 요청, 깨진 글자, 가로 넘침, 글꼴 로딩 실패가 있으면 PDF 출력을 거부합니다.

회귀 테스트는 일간이 같고 일지·대운이 다른 두 쌍의 12·13쪽과 세 샘플을 쌍별로 비교합니다. 2027년 입춘과 한로·입동의 한국 날짜는 `core`에서 폴백으로 검증하고, `astronomy`에서는 DE440s와 폴백의 13개 절입 시각 및 12개월 날짜를 대조합니다.
