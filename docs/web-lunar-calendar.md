# 웹 한국 음력 출생일 입력

## 화면과 계산 기준

무료 화면의 간편 입력과 수정 폼, 궁합 상대 입력, 초대 수신, 고민 미리보기, `/2027` 무료 키워드에서 양력을 기본으로 선택한다. 음력을 고르면 윤달 항목이 나타난다. 양력으로 돌아가면 윤달을 해제하고 숨긴다. 음력에는 2월 30일이 있을 수 있어 양력 전용 날짜 컨트롤로 검증하지 않는다.

음력 날짜를 입력하면 바로 아래에 ‘양력 1987년 10월 15일로 계산해요’처럼 표시한다. 지원 범위를 벗어나거나 해당 월이 윤달이 아니거나 29일까지인 달에 30일을 입력하면 이유를 표시하고 제출을 막는다. 본인 결과에는 ‘음력 1987년 8월 23일(양력 1987년 10월 15일)’처럼 두 날짜를 표시한다. 윤달은 ‘음력 2023년 윤2월 1일’로 구분한다. [신년 PDF의 날짜 표시](NEWYEAR_REPORT.md#입력한-달력과-출생일-표시)는 개인용 출력에서만 선택할 수 있다.

- 제품 지원 범위는 한국 음력 **1900-01-01~2050-11-18**, 양력 **1900~2100년**이다. 양력으로 변환한 출생일이 한국 기준 오늘보다 늦으면 거절한다.
- 사주·대운 등 계산에는 양력으로 변환한 날짜를 사용한다. 현지 출생시각, 시각 정밀도, IANA 시간대와 서머타임 검증 규칙은 유지한다.
- 서버는 이미 고정된 `korean-lunar-calendar==0.4.0`의 오프라인 표로 각 음력 월의 시작일과 윤달 번호를 계산해 캐시한다. 모든 방문자에게 같은 표를 전송한다. `birth-calendar.js`가 이 표로 미리보기와 날짜 검증을 처리하므로 입력 중에는 생일을 전송하거나 저장하지 않는다. 제출 시 서버가 원래 날짜와 윤달 여부를 다시 검증하고 변환한다.
- 기존 Node 의존성 `lunar-javascript`와 한국 음력은 윤달이 다른 해가 있다. 예를 들어 2017년 한국의 윤5월 1일은 양력 6월 24일이며, `Lunar.fromYmd`는 같은 해에 윤6월을 적용한다. 한국 음력 출생일은 Python 변환기를 기준으로 삼는다.

## 요청과 개인정보

- 요청에는 선택한 달력의 `birth_date`를 `YYYY-MM-DD` 형식으로 보낸다. `birth_calendar`는 `solar` 또는 `lunar`, `birth_leap_month`는 불리언이다. 생략하면 양력·평달로 처리한다. 윤달은 음력에서만 허용한다.
- 프로필의 `birth_date`는 계산용 양력이고 `birth_date_input`은 처음 입력한 날짜다. 수정할 때는 `birth_date_input`을 요청의 `birth_date`로 보낸다. 이전 프로필을 읽을 때는 양력 기본값을 보충하며 조회만으로 DB를 바꾸지 않는다. 궁합 상대 입력은 요청 직후 지우고 결과에는 상대가 사용한 달력 종류만 표시한다.
- `POST /api/2027/keyword`는 날짜와 선택적 달력 필드만 받는다. 기존 양력 요청과 응답 형식을 유지하며 생일을 응답에 넣거나 프로필에 저장하지 않는다. 결과의 날짜 문구는 브라우저에서 구성한다. 공유 URL, 공유 카드, 집계 이벤트에 출생정보를 추가하지 않는다.
- 궁합·중요한 날·고민 풀이는 현재 프로필을 확인하는 기존 `X-Harujido-State` 값을 요청 헤더로 보낸다. 화면의 상태와 다른 프로필이거나 계산 중 프로필이 바뀌면 이전 생일과 새 결과가 함께 보이지 않도록 표시를 지운다. 기존 클라이언트의 헤더 없는 요청도 지원한다.

## 한국천문연구원 대조 자료

`tests/test_harujido_web_lunar.py`의 합성 사례는 한국천문연구원에서 공개한 다음 표와 대조했다. 월 초하루와 월의 크기가 실린 표에서는 초하루에 경과 일수를 더했다.

| 자료 | 확인한 대응 날짜 |
| --- | --- |
| [1987년 대조표, PDF 238쪽](https://astro.kasi.re.kr/resources/file/compressed.tracemonkey-pldi-09.pdf#page=238) | 윤6월 1일 → 7월 26일, 8월 1일 → 9월 23일이므로 8월 23일 → 10월 15일 |
| [2017년 월력요항](https://astro.kasi.re.kr/life/pageView/1) | 5월 1일 → 5월 26일, 윤5월 1일 → 6월 24일, 6월 1일 → 7월 23일, 12월 1일 → 2018년 1월 17일 |
| [2020년 역서, 음력·양력 대조표](https://astro.kasi.re.kr/file/astro_almanac_pdf/20200624134708539.pdf#page=8) | 4월 1일 → 4월 23일, 윤4월 1일 → 5월 23일 |
| [2023년 역서, 음력·양력 대조표](https://astro.kasi.re.kr/file/astro_almanac_pdf/20221209095149975.pdf#page=8) | 2월 1일 → 2월 20일, 2월 30일 → 3월 21일, 윤2월 1일 → 3월 22일, 윤2월은 29일까지, 12월 1일 → 2024년 1월 11일 |
| [2024년 달력자료](https://astro.kasi.re.kr/kor/life/post/calendarData?search_year=2024) | 1월 1일 → 2월 10일, 2월 1일 → 3월 10일, 12월 1일 → 12월 31일 |
| [2025년 달력자료](https://astro.kasi.re.kr/kor/life/post/calendarData?year=2025) | 6월 1일 → 6월 25일, 윤6월 1일 → 7월 25일 |

2024·2025년 달력자료는 공식 발표 전 자료다. 한국천문연구원과의 대조는 표본에 한정한다. 별도로 `test_harujido_web_lunar_input.py`는 1900~2050년의 12개월, 평달과 윤달, 1~30일 조합 108,720건에 대해 브라우저와 Python 변환기의 결과 및 거절 여부를 비교한다.

## 검증 실행

[공개 실행 환경](PUBLIC_SETUP.md)에 따라 웹 개발 의존성과 Node 의존성을 설치한다. 브라우저 검사는 자체 임시 서버를 사용하므로 네트워크를 차단하는 단위 테스트와 분리해 실행한다.

```sh
python -B scripts/run_harujido_tests.py tests/test_harujido_web_lunar.py tests/test_harujido_web_lunar_input.py tests/test_harujido_web_new_year.py tests/test_harujido_new_year_pdf.py
PYTHONPATH=plugins:web:scripts python -B -m pytest -q -p no:cacheprovider scripts/check_harujido_web_lunar_browser.py scripts/check_harujido_web_invite_handoff_browser.py
```

한국과 뉴욕 시간대에서 같은 양력 입력과 사주·오늘 풀이 결과를 비교한다. 브라우저에서는 등록·수정, 달력 전환, 오류 시 제출 차단, 초대와 결과 삭제를 확인한다. `LUNAR_SCREENSHOTS`에 임시 디렉터리를 지정하면 합성 사례의 화면을 저장한다.
