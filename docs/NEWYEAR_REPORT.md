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

## 웹 미리보기

`/2027`에서 12쪽 PDF를 14,900원으로 안내하고 가격에 대한 관심 표시나 개선 의견을 받습니다. 고정 가상 성인 다온의 표지(1쪽), 한 해 요약(2쪽), 12개월 흐름(9쪽)을 다시 만들려면 위 환경에 PDFium 파이썬 바인딩(`pypdfium2`)과 Pillow를 설치한 뒤 실행합니다.

```bash
python -B scripts/build_harujido_new_year_preview.py --ephemeris /path/to/de440s.bsp
```

전체 PDF는 임시 디렉터리에서 검증 후 삭제합니다. 웹에는 세 쪽의 무손실 WebP, 축소판, 같은 원고의 읽기용 HTML만 둡니다. 웹 실행 환경에는 PDF 도구가 필요하지 않습니다.

## 월운과 분기 메모

표지와 9·10쪽의 날짜는 입춘부터 다음 입춘 전날까지 한국 시간(`Asia/Seoul`)을 사용합니다. 절입 시각은 DE440s를 우선 사용하고, 사용할 수 없으면 `lunar-javascript`의 절입 순간을 한국 시간으로 환산합니다. 월운 구간은 절입일에 시작해 다음 절입일 전날에 끝납니다. 웹 세운의 날짜 계약은 기존과 같습니다.

9쪽은 일지의 합·충·동지·삼합, 현재 대운과 월운의 접점, 보완·주의 오행을 월별 실천과 연결합니다. 10쪽은 분기마다 우선순위가 높은 달을 골라 성향 장의 해석과 연결한 질문과 기록란을 제공합니다. 대운 미산출 리포트는 일지와 확인된 오행·성향으로 구성합니다.

## 출력 QA

HTML과 PDF에서 입력 생년월일과 시각의 원문 노출을 검사합니다. 날짜는 ISO·한국어·점 표기를 확인합니다. HTML에서 30자 이상 블록이 문서에 두 번 나오거나, 30자 이상 문장이 같은 시트에 두 번 또는 문서에 세 번 나오면 생성을 중단합니다. 문장부호로 끝나는 15~29자 문장의 반복은 QA JSON에 집계합니다. 월별 표에서 같은 십성이 다시 오면 첫 달을 양력 월로 짚고 실천을 점검하도록 안내합니다.

Chromium은 로컬 파일만 읽도록 오프라인으로 실행합니다. 렌더 중 외부 요청, 깨진 글자, 가로 넘침, 글꼴 로딩 실패가 있으면 PDF 출력을 거부합니다.

회귀 테스트는 일간이 같고 일지·대운이 다른 두 쌍의 9·10쪽과 세 샘플을 쌍별로 비교합니다. 2027년 입춘과 한로·입동의 한국 날짜는 `core`에서 폴백으로 검증하고, `astronomy`에서는 DE440s와 폴백의 13개 절입 시각 및 12개월 날짜를 대조합니다.
