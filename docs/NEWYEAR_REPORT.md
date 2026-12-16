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

## 출력 QA

HTML과 PDF에서 입력 생년월일과 시각의 원문 노출을 검사합니다. 날짜는 ISO·한국어·점 표기를 확인합니다. HTML에서 30자 이상 블록이 문서에 두 번 나오거나, 30자 이상 문장이 같은 시트에 두 번 또는 문서에 세 번 나오면 생성을 중단합니다. 문장부호로 끝나는 15~29자 문장의 반복은 QA JSON에 집계합니다. 월별 표에서 같은 십성이 다시 오면 첫 달을 양력 월로 짚고 실천을 점검하도록 안내합니다.

Chromium은 로컬 파일만 읽도록 오프라인으로 실행합니다. 렌더 중 외부 요청, 깨진 글자, 가로 넘침, 글꼴 로딩 실패가 있으면 PDF 출력을 거부합니다.
