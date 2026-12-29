# 하루지도 모바일 웹

기존 사주 계산 엔진을 사용하는 Python/Node 웹이다. 특정 운영 서비스의 배포 상태를 전제로 하지 않는다. [설치·검증·배포 준비](../docs/PUBLIC_SETUP.md)와 [개인정보·비밀 설정](../docs/SECURITY.md)을 함께 확인한다.

화면의 시각 디자인은 [DESIGN.md](../DESIGN.md), 웹 구조·흐름과 회귀 검증 범위는 [웹 화면 구성과 검증](../docs/WEB_DESIGN.md)을 따른다.

## 실행

Python 3.14, Node.js와 npm이 필요하다. 저장소 루트에서 실행한다.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r web/requirements.txt
npm ci --prefix plugins/hermes_ext/harujido/scripts
.venv/bin/python web/preview.py
```

Node 계산 브리지와 `lunar-javascript`는 잠금 파일에서 복원한다. 기본 웹은 Hermes gateway·Telegram SDK·운영 vendor 없이 실행한다. `node_modules`, venv와 운영 DB는 저장소에 포함하지 않는다.

preview는 `127.0.0.1:8765`만 열고 임시 DB와 비밀키를 사용한다. 종료하면 임시 데이터가 삭제된다. 원격 서버의 loopback 주소는 휴대폰에서 열리는 공개 주소가 아니다. 공개 서비스에는 미리보기 서버를 사용하지 않는다.

## 서비스 설정

| 환경변수 | 용도 |
| --- | --- |
| `HARUJIDO_WEB_STORE` | 웹 전용 SQLite의 절대 경로. 기존 Telegram store와 분리한다. |
| `HARUJIDO_WEB_SECRET` | 32자 이상 무작위 비밀값. 테스트·다른 앱과 공유하지 않는다. |
| `HARUJIDO_WEB_VERSION` | 배포 소스 식별자. |
| `HARUJIDO_WEB_PUBLIC_ORIGIN` | 실제 서비스의 HTTPS origin. 경로·사용자정보·`example.invalid` 같은 예시 호스트는 허용하지 않는다. |

실제 값은 소스 밖의 private `runtime.env`에 두며 비밀값을 Git·명령 인자·셸 기록·로그에 넣지 않는다. `.env.example`은 값 없는 목록이며 자동 로드되지 않는다. [생성 예시](../docs/PUBLIC_SETUP.md)는 값을 화면에 출력하지 않는다.

`web/deploy/harujido-web.service`는 별도 user systemd 서비스의 템플릿이다. `@RUNTIME@`, `@NODE_DIR@`, `EnvironmentFile`, DB 쓰기 허용 경로를 자신의 설치에 맞춰야 한다. 기존 gateway 환경을 복사하거나 상속하지 않는다. 템플릿을 제공한다는 사실은 서비스 설치·재시작·외부 노출을 수행했다는 뜻이 아니다.

운영은 HTTPS 앞단과 loopback backend를 사용한다. 기본 쿠키는 Secure/HttpOnly/SameSite=Lax다. CSRF Origin은 설정한 public origin과 비교한다. Gunicorn은 1 worker와 여러 threads로 실행하고 `--preload`는 사용하지 않는다. 앱 시작 이후 만료 정리 스레드가 실행되어야 한다. 계산 동시 실행은 최대 4개다.

**미저장 세션은 Gunicorn 워커 1개(`--workers 1`)를 전제로 한다.** 새 브라우저에서 `GET /api/session`을 호출하면 쿠키와 CSRF 확인값을 발급한다. 첫 프로필 저장이나 허용된 이용 이벤트 전까지는 해시와 만료 시각만 워커 메모리에 최대 4,096건 보관한다. 같은 워커의 스레드는 이 정보를 공유한다. 다른 워커나 인스턴스는 발급 내역을 확인할 수 없어 첫 쓰기가 401로 거절될 수 있다. 워커 수를 늘리기 전에 임시 세션 공유 방식을 마련한다.

워커 재시작이나 한도 초과로 임시 세션이 사라지면 새로고침해 다시 발급받는다. 첫 쓰기 때 SQLite에 저장해도 원래 만료 시각은 유지된다. 이미 저장된 세션은 재시작 후에도 유효하다.

유효한 브라우저 세션은 각각 120회/60초 요청 예산을 갖는다. 세션이 없거나 쿠키가 위조·삭제·만료된 요청은 접속 주소별 120회/60초로 묶는다. DB 조회 앞에는 별도로 접속 주소별 3,600회/60초 상한을 둔다.

Caddy 한 대가 루프백(`127.0.0.1:8766`)의 앱으로 요청을 전달할 때는 서비스 시작 전에 비공개 `runtime.env`에 `HARUJIDO_WEB_TRUSTED_PROXY_HOPS=1`을 설정한다. 기본값(빈 값 또는 `0`)은 직접 연결 주소를 사용한다. 이 설정은 앱의 요청 제한에만 `X-Forwarded-For`를 읽으며 IPv6 주소는 `/64` 단위로 묶는다. 앱의 `PUBLIC_ORIGIN`·`TRUSTED_HOSTS`·`Origin` 검사와 기존 WSGI/Gunicorn의 스킴 처리는 그대로 적용된다. 요청 제한은 앱에서 적용하며 Caddy rate-limit 플러그인은 사용하지 않는다.

두 제한기는 각각 최대 4,096개 항목을 메모리에 보관하며, 세션 키는 원문 쿠키가 아닌 해시다. 차단 응답은 `429`와 남은 창에 맞춘 `Retry-After`를 반환하고, 거절 요청이 창을 연장하지 않는다. 한도와 상태는 프로세스 단위이며 여러 worker/인스턴스 사이에 공유되지 않는다. `create_app`의 정수 설정 `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW`, `RATE_LIMIT_CAPACITY`, `RATE_LIMIT_INGRESS_REQUESTS`로 조정할 수 있다. 다중 사용자 부하·대규모 공개 운영 검증은 별도 과제다. Python/Node subprocess를 실행할 수 없는 Worker 전용 호스팅에는 현재 서버를 그대로 올릴 수 없다.

## 기능과 개인정보 경계

- 홈에서 생년월일만으로 시작할 수 있다. 저장 후 통합 성향(기능을 끄면 오늘)부터 열고 오늘·내일·월간 흐름으로 이어진다. 등록 성공과 계산 성공을 구분한다.
- 계산된 간지·경험적 해석 지수·비계산 상태를 구분한다. 시각 미상이나 절기 경계일은 엔진이 산출한 범위만 표시한다.
- 사주의 일·시주는 현지 민간시가 기본이다. 상세 출생정보에서 도시를 고르면 출생지 시간대가 설정된다. 진태양시를 켜면 해당 도시의 경도나 직접 입력한 경도(동경은 양수, 서경은 음수)로 보정한다. 위치 수집이 꺼져 있으면 도시 이름과 위도는 보내지 않는다. 보정을 끄고 저장하면 보정용 경도를 지운다. 출생시각을 모르거나 시진만 아는 경우에는 보정하지 않는다.
- 진태양시는 출생 당시 시간대의 표준시에서 경도 차 1도당 4분을 더하고 해당 날짜·시각의 균시차를 더해 계산한다. 일광절약시간이 시행 중이면 먼저 해당 시간을 뺀다. 내 팔자의 계산 근거에서 민간시·진태양시, 각 보정량과 일·시주 변경 여부를 확인할 수 있다. 년·월주와 대운 절입의 기준은 출생 순간이다. [NOAA 균시차 계산식](https://gml.noaa.gov/grad/solcalc/solareqns.PDF)
- 정확한 출생시각과 목록의 도시가 있으면 첫 풀이에서 두 시각을 비교한다. 시계 시각 기준일 때 `POST /api/chart`는 `{"solar_longitude": 126.98}`처럼 경도 한 항목만 받는다. 세션·CSRF·요청 크기·계산 슬롯과 프로필 상태 검사를 거쳐 저장된 프로필 사본으로 계산한다. 응답은 `ok`, 비교용 일주·시주(`pillars.day`, `pillars.time`)와 공개 보정 근거(`solar_time_correction`)로 한정한다. 비교용 입력과 결과는 프로필이나 서버 풀이 캐시에 쓰지 않는다. 보정을 선택했다면 기존 차트 응답을 사용한다.
- 무료 `GET /api/chart`는 원국·신살, 현재 대운 한 구간, 입춘 기준 올해 세운과 현재 절기월 한 줄, 자미두수 명궁 카드 한 장을 제공한다. 서버의 `chart_boundary.py`가 JSON 직렬화 전에 전체 계산 결과에서 허용 필드만 고른다. 출생시각·성별이 없어도 일간으로 계산할 수 있는 세운·월운은 제공하고, 대운·명궁은 보류 사유를 표시한다.
- `time_frame.next_change_year`는 현재 구간 바로 다음 대운의 시작 연도다. 해당 구간을 확인할 수 없거나 시진에 절입이 걸리면 `null`이다. `time_frame.annual`은 2027년 세운 간지와 일지의 충·육합 월 번호(`clash_months`, `harmony_months`)만 제공한다. 한국 시간으로 입춘부터 다음 입춘 직전까지의 절입 월을 사용하므로 `1`은 2028년 1월이다. 일지를 확인하지 못하면 두 목록이 `null`, 달력 계산이 실패하면 `annual`이 `null`이다.
- `premium_intro`(`premium-intro-v2`)는 신년 PDF 10쪽과 같은 `build_dayun_report`의 `summary[0]`만 `paragraphs`에 담는다. 현재 대운이 없거나 선택한 시진에 절입이 걸리면 빈 배열과 사유를 보낸다. 뒤의 요약 문단, 대운 `interpretation`·`reflection`, 다음 대운의 간지와 월별 해석은 응답에서 제외한다.
- 웹 전용 SQLite와 서버 발급 브라우저 토큰으로 자료를 격리한다. 원문 쿠키는 DB에 저장하지 않으며 클라이언트가 소유자 ID를 선택할 수 없다.
- 현재 브라우저 세션은 90일이다. 계정·기기 간 복원 기능이 없으며 쿠키를 지우면 기존 정보에 접근할 수 없다. 등록 전에 이를 안내한다.
- 삭제 시 프로필과 세션 행을 제거하고 이전 쿠키의 늦은 저장이 이를 되살리지 않게 한다. 유효한 세션 조회는 읽기만 하며, 만료된 쿠키를 조회하면 그 세션과 연결 영수증을 바로 제거한다. 다른 만료 행은 시작·신규 세션 시와 서버 실행 중 기본 60초마다 정리한다. 잠금 때문에 조회가 지연돼도 조회 완료 시각에 만료를 다시 판단한다.
- 같은 브라우저의 다른 탭에서 저장·삭제하면 고정된 `BroadcastChannel` 메시지로 기존 입력·풀이·공유 이미지를 비운다. 메시지에는 식별자·개인정보를 넣지 않으며 `localStorage`·`sessionStorage`에 쓰지 않는다. 전송한 저장·삭제 요청의 완료 확인은 화면 요청 취소와 분리하되 제한시간은 유지하고, 늦은 응답은 지워진 화면을 되살리지 못한다. 화면을 나갈 때 개인정보 상태를 비우고 뒤로 가기 캐시에서 복귀하면 세션을 다시 확인한다. 새 문서로 뒤로 가기를 할 때도 브라우저가 복원한 본인·상대방 입력칸을 비우고 확인된 현재 프로필만 채운다. 채널을 지원하지 않거나 차단한 브라우저에서는 열린 다른 탭의 즉시 초기화를 보장하지 않으며 새로고침이 필요하다. 이미 저장·외부 공유한 PNG를 삭제하는 기능은 아니다.
- SQLite secure_delete가 파일시스템 스냅샷·호스팅 백업까지 지운다는 보장은 없다. 공개 운영 환경의 로그·백업은 [판매 전 신뢰 정책](../docs/TRUST_AND_REFUND_POLICY.md#백업서버-로그-보존과-삭제)에 따라 보존·삭제를 설정한다.
- [백업·복구 도구](../docs/WEB_RECOVERY.md)는 공개키로 암호화한 전체 백업과 **날짜별 합계만의 복구**를 제공한다. 옛 프로필·세션은 복구하지 않으며 모든 브라우저가 다시 등록해야 한다. 운영 파일 교체나 서비스 재시작은 수행하지 않는다.
- 궁합은 내 세션 프로필과 요청의 상대 정보를 즉석 비교한다. 상대 이름·사용자 ID를 받지 않으며 상대 출생정보나 풀이 본문을 DB에 저장하지 않는다. 입력칸은 요청 후 비운다. 시각 미상은 부분 비교로 표시하고 관계 성공 확률은 만들지 않는다.
- 궁합에서 초대 링크를 만들면 상대가 자기 출생정보를 직접 입력할 수 있다. 주소 `/invite/#<token>`의 무작위 토큰은 서버 요청 경로에 포함되지 않는다. 서버는 토큰 해시와 발신 세션 해시, 만료 시각, 누적 조회 횟수를 초대 기록에 저장한다. 세션당 활성 링크는 하나이며, 궁합 조회 5회를 모두 사용하거나 발급 후 72시간이 지나면 자동 만료된다. 재발급·취소·프로필 삭제 시 기존 링크는 즉시 무효가 된다. 초대 화면은 세션 등록 없이 ‘초대한 분’과 두 사람의 합·충 여부에 따른 관계 성향 요약만 보여 준다. 발신자의 생년월일·출생시각·팔자 원문은 공개하지 않는다.
- D-day는 내 시간대의 오늘부터 365일 뒤까지다. 기존 일일 산식을 사용하고 general/exam/meeting 선택은 성찰 질문만 바꾼다. 시험·발표·만남의 성공률을 제공하지 않는다.
- 개인정보 응답은 no-store, 공개 정적 파일은 ETag 재검증을 허용한다. 외부 폰트·분석 SDK·모델 호출은 없다.
- 공개 페이지는 `/assets/manifest.webmanifest`와 192·512px 아이콘(마스커블 포함), iOS용 180px `apple-touch-icon`을 연결해 휴대폰 홈 화면에 앱처럼 설치할 수 있다. 매니페스트와 아이콘은 세션·쿠키를 만들지 않는 공개 정적 파일이다. 서비스 워커와 오프라인 캐시는 두지 않으므로 개인정보 응답의 no-store 계약은 그대로다. 앱 아이콘은 오방색 나침반 다크 큰 판을, Apple 터치 아이콘과 탭 파비콘은 단순판을 쓴다. 개발 환경에서 Playwright Chromium과 Pillow로 `python3 scripts/build_harujido_web_icons.py`를 실행해 PNG·ICO·파비콘 SVG를 다시 만든다. 교체 시 `harujido_web/static/fragments/site-icons.html`의 버전 쿼리도 갱신한다. 홈 화면 설치는 HTTPS 공개 origin에서만 동작한다.

## 공유

오늘·내일·D-day 카드는 브라우저 Canvas로 만드는 1080×1350 PNG다. 날짜·키워드·해석 지수만 담고 이름·출생 원문·팔자는 넣지 않는다. 엔진이 키워드를 더 반환해도 카드에는 기존 순서의 첫 3개만 표시하며 상세 계산은 바꾸지 않는다.

미리보기에서 앱 공유·PNG 다운로드·홈 링크 복사를 제공한다. 파일 공유가 없는 브라우저에서는 저장을 주 동작으로 올린다. 공유 내용도 출생정보에서 파생된 해석이므로 익명 정보라고 부르지 않는다. 파일 공유를 누르면 선택한 앱에 PNG가 전달될 수 있음을 안내한다.

공통 OG 소개 이미지와 canonical은 `HARUJIDO_WEB_PUBLIC_ORIGIN`의 절대 URL을 사용한다. JavaScript 없는 크롤러도 제목·설명·1200×630 PNG를 읽을 수 있다. 개인 이름·출생정보·개인 결과는 넣지 않는다. 홈과 신년 페이지의 HTML GET이 성공하면 [익명 조회 합계](#익명-페이지-조회와-방문-집계)에 포함하며, 알려진 검색 로봇과 링크 미리보기 요청은 제외한다. HTML과 이미지 요청 자체로 쿠키를 발급하거나 세션을 만들지 않는다. PNG는 미리 만든 정적 파일이며 이미지 요청은 집계하지 않는다.

카드의 홈 링크 복사는 `/?from=card` 고정 표식만 만든다. 기존 query/hash·개인정보를 복사하지 않는다. 궁합 초대 링크는 궁합 화면에서 별도로 발급한다. 이미지 공유와 별도 링크 복사는 독립 동작이다. 실제 모바일 OS의 앱 전달·게시 여부·공유 앱의 OG 캐시는 플랫폼별로 별도 확인해야 한다.

### AI 질문용 원국 복사

‘나의 팔자’ 첫 장의 버튼은 년·월·일·시주, 현재 대운 한 구간, 올해 세운, 계산 기준과 근거 글자를 밝혀 달라는 요청 한 줄을 텍스트로 복사한다. 이름, 생년월일, 출생시각, 도시, 경도는 넣지 않는다. 원국과 대운으로 태어난 때를 알아낼 수도 있으므로 익명 정보라고 부르지 않고 버튼 아래에 안내한다. 텍스트는 이미 받은 팔자 응답으로 브라우저에서만 만들며 서버로 보내거나 저장·집계하지 않는다. 전체 대운은 무료 범위가 아니므로 넣지 않는다.

코드는 `chart-copy.js`에 있고 ‘나의 팔자’를 그릴 때만 불러와 홈 첫 방문 용량에 포함되지 않는다. 화면 확인은 `python scripts/check_harujido_web_chart_copy_browser.py --output DIR`로 한다.

### 원국 기둥 간 관계 호선

‘나의 팔자’ 원국 표는 `/api/chart` 응답의 `natal_relations`(천간합·충, 지지 육합·삼합·방합·육충·형·파·해)만 그대로 시각화한다. 브라우저에서 관계를 다시 계산하거나 서버로 보내지 않는다. `natal-relations.js`와 `natal-relations.css`는 관계가 1건 이상이고 ‘나의 팔자’를 그릴 때만 지연 로드해 홈 첫 방문 용량을 늘리지 않는다. 화면 확인은 `python scripts/check_harujido_web_natal_relations_browser.py --output DIR`로 한다.

### 신년 리포트 친구 공유

`/2027` 미리보기의 ‘친구에게 공유하기’는 성인 확인, 관심 표시, 의견 제출과 독립적으로 동작한다. 공유창에는 공개 제목과 고정 문구, `https://harujido.kr/2027?ref=share`만 전달한다. 현재 주소·쿼리·해시, 생년월일, 키워드, 의견, 세션 식별자는 공유하지 않는다. 기본 공유를 지원하지 않으면 같은 링크를 복사한다. 사용자가 공유창을 닫으면 복사하지 않는다. 공유창을 열 수 없거나 클립보드 권한이 없으면 직접 복사할 링크를 보여 준다.

공유 링크로 들어와 페이지가 보이면 `GET /api/session`에 `X-Harujido-Session: metrics` 헤더를 보낸다. 응답 본문은 `ok`와 CSRF 토큰만 담는다. 홈·샘플·신년 리포트·고민 미리보기는 쿠키를 설정하거나 삭제할 수 있는 요청을 Web Locks로 조율한다. 이를 지원하지 않는 브라우저에서는 탭 간 충돌을 피하기 위해 키워드 조회나 미리보기 열기로 세션을 시작할 때 유입을 집계한다. 그 전에 이탈하면 익명 페이지 조회만 남고 `shared_link_visit`은 기록되지 않는다. 기존 `?c=` 채널 표식은 공유 유입 여부와 관계없이 사용자가 직접 조작한 뒤 집계한다.

`python -B scripts/build_harujido_web_og_image.py --new-year`로 신년 전용 1200×630 배너를 오프라인에서 다시 만든다. 배포 후 [카카오톡 URL 메타정보 관리](https://developers.kakao.com/tool/debugger/sharing)에서 공유 주소를 입력하고 **메타 정보 조회**를 누른다. **URL 정보**와 **공유 미리보기**에서 제목, 설명, `/assets/share/new-year-2027.png`를 확인한다. [카카오 도구 안내](https://developers.kakao.com/docs/ko/tool/common)에 캐시 초기화 절차가 있다.

`/2027`의 문구를 바꾸면 `python -B scripts/build_harujido_web_font.py --new-year-only --pretendard /path/to/PretendardVariable.ttf`로 전용 글꼴 `harujido-new-year.woff2`를 다시 만든다. 기본·리포트 글꼴에 없는 이 페이지의 글자만 담아 큰 글꼴 조각을 받지 않게 한다. 빠진 글자는 테스트가 알려 준다.

### 홈 소개

홈(`/`)은 처음 온 사람에게 서비스 소개, 무료 입력과 도구, 신년 리포트, 기록과 계산의 출처를 보여 준다. 저장된 풀이가 있으면 소개를 건너뛴다. 공개하지 않은 도구는 `준비 중`으로만 표시하고 주소를 적지 않는다. 열두 달 띠와 예시 문구는 `/2027`의 11쪽 예시와 같아야 하며 테스트가 대조한다.

링크를 공유할 때 나오는 제목과 설명은 첫 화면의 문구를 따르며 테스트가 대조한다. 이미지 `share/harujido-og.png`는 예시·궁합 초대·약관·개인정보 페이지와 함께 쓰므로 상품 이름·가격·연도를 넣지 않는다. 홈 제목이나 별 그림을 바꾸면 `python -B scripts/build_harujido_web_og_image.py`로 다시 만든다. 같은 주소로 저장된 옛 썸네일이 남지 않도록 다섯 페이지의 이미지 주소 끝 `?v=` 값도 함께 바뀐다. 문구나 이미지를 바꿔 배포한 뒤에는 신년 페이지처럼 카카오톡의 URL 메타정보 캐시를 초기화한다. `/`, `/samples`, `/invite/`, `/terms`, `/privacy`를 각각 입력한다.

제목(`.serif`)을 바꾸면 명조 글꼴을, 본문에 새 글자를 쓰면 기본 글꼴을 다시 만든다. 별 그림은 [별 목록](https://github.com/brettonw/YaleBrightStarCatalog)의 `bsc5-short.json`으로 다시 만든다. 화면은 마지막 명령으로 검사한다.

```bash
.venv/bin/python -B scripts/build_harujido_web_font.py --serif-only
.venv/bin/python -B scripts/build_harujido_web_font.py --pretendard /path/to/PretendardVariable.ttf
.venv/bin/python -B scripts/build_harujido_star_chart.py --catalogue /path/to/bsc5-short.json
.venv/bin/python -B scripts/check_harujido_web_home_browser.py --output /tmp/harujido-home
```

### 해시계 페이지와 카드

`/sundial`은 생년월일, 정확한 시각, 도시로 시계 시각과 해시계 시각(진태양시)의 시진·시주·일주를 비교한다. `POST /api/sundial`은 같은 출처에서 CSRF 검증을 거친 `birth_date`, `birth_time`, `timezone`, `solar_longitude`와 선택적인 `birth_calendar`, `birth_leap_month`만 받는다. 도시 이름은 보내지 않는다. 입력과 결과를 저장하지 않으며 기존 프로필을 읽거나 바꾸지 않는다. 도시 목록은 홈과 함께 `birth-cities.js`를 쓴다.

균시차는 `birth_clock.py`의 NOAA 근사식을 쓴다. 해시계 시각이 시진 경계에서 2분 안쪽이면 옆 시진일 수 있다고 알린다. 앙부일구는 소재일 뿐 조선 시대 계산법을 재현한 것이 아니라고 화면에 밝힌다.

카드는 브라우저 Canvas로 만드는 1080×1350 PNG다. 두 시진과 시진의 동물만 담고 생년월일·정확한 시각·도시·팔자는 넣지 않는다. 눈금판의 그림자도 시진의 가운데를 가리킨다. 시진 역시 출생정보이므로 공유 전에 안내한다. 공유 문구와 링크에는 개인 결과를 넣지 않고 고정 주소 `/sundial?ref=share`만 쓴다.

`python -B scripts/build_harujido_web_og_image.py --sundial`로 전용 배너 `share/sundial.png`를 다시 만든다. 화면은 다음 명령으로 검사한다.

```bash
.venv/bin/python -B scripts/check_harujido_web_sundial_browser.py --output /tmp/harujido-sundial
```

### 윷점 페이지와 카드

`/yut`은 윷을 세 번 던져 『경도잡지』의 점사 64개 가운데 하나를 보여 준다. 던지기와 점사 찾기는 브라우저에서만 하며 결과를 서버로 보내거나 저장하지 않는다. 그냥 열거나 던질 때는 `GET /api/session`을 호출하지 않는다. 공유 링크(`?ref=share`)로 열었을 때, 채널 링크(`?c=`)로 들어와 던졌을 때, 카드를 저장·공유하거나 링크를 복사할 때만 집계용 세션을 만든다. 윷가락마다 `crypto.getRandomValues`로 반반의 확률을 쓰고 윷과 모는 같은 점사로 본다. 점사표는 서버가 HTML에 싣는다. 자바스크립트가 꺼져 있어도 실제로 던진 윷의 결과를 찾을 수 있다.

점사는 `yut_lots.json`에 둔다. 원문(`text`), 하루지도의 번역(`translation`), 하루지도가 쓴 제안(`suggestion`)을 나누고, 글자가 다른 자료가 있으면 `variant`에 적는다. 점사를 고칠 때는 [출처와 대조 기록](../docs/YUT_SOURCES.md)도 함께 고친다. 테스트가 두 파일과 괘 순서를 대조한다.

문구나 점사를 바꾸면 전용 글꼴을, 배너 문구를 바꾸면 `share/yut.png`를 다시 만든다. 화면은 마지막 명령으로 검사한다.

```bash
.venv/bin/python -B scripts/build_harujido_web_font.py --yut-only --pretendard /path/to/PretendardVariable.ttf
.venv/bin/python -B scripts/build_harujido_web_og_image.py --yut
.venv/bin/python -B scripts/check_harujido_web_yut_browser.py --output /tmp/harujido-yut
```

### 별자리 페이지와 카드

`HARUJIDO_WEB_STARS_ENABLED`가 정확히 `1`일 때만 공개한다. 기본값은 꺼짐이다. 꺼져 있으면 `/stars`는 404이고 사이트맵에 없으며, 홈 카드는 링크 없이 `준비 중`으로 남고 개인정보 처리방침에도 나오지 않는다. 켜면 네 곳이 함께 바뀐다. 전용 CSS·스크립트·글꼴·배너 파일(`/assets/`)은 플래그와 무관하게 주소를 알면 열린다.

`/stars`는 양력이나 한국 음력 생일로 『숙요경』의 27수 가운데 하나를 찾는다. 계산은 `stars.js`가 브라우저에서만 하며 날짜와 결과를 서버로 보내거나 저장하지 않는다. 그냥 열거나 별자리를 찾을 때는 `GET /api/session`을 호출하지 않는다. 공유 링크(`?ref=share`)로 열었을 때, 채널 링크(`?c=`)로 들어와 별자리를 찾았을 때, 카드를 저장·공유하거나 링크를 복사할 때만 집계용 세션을 만든다. 음력 표와 날짜 검사는 `birth-calendar.js`를 함께 쓴다. 양력은 1900년 1월 31일(음력 1900년 1월 1일)부터 찾을 수 있다.

풀이와 별 그림은 `star_mansions.json`에 두고 서버가 HTML에 싣는다. 자바스크립트가 꺼져 있어도 풀이 27개를 읽을 수 있다. 계산 규칙, 윤달 기준, 원문, 간략하게 그린 별은 [출처 기록](../docs/STAR_SOURCES.md)에 있다. 풀이나 그림을 고치면 함께 고친다.

문구를 바꾸면 전용 글꼴을, 별의 동정을 바꾸면 그림을, 배너 문구를 바꾸면 `share/stars.png`를 다시 만든다. 화면은 마지막 명령으로 검사한다.

```bash
.venv/bin/python -B scripts/build_harujido_web_font.py --stars-only --pretendard /path/to/PretendardVariable.ttf
.venv/bin/python -B scripts/build_harujido_star_figures.py --catalog /path/to/bsc5.dat.gz
.venv/bin/python -B scripts/build_harujido_web_og_image.py --stars
.venv/bin/python -B scripts/check_harujido_web_stars_browser.py --output /tmp/harujido-stars
```

### 검색 엔진 안내

`/robots.txt`는 `/api/`를 제외하고 `/sitemap.xml`을 알린다. 사이트맵에는 공개 페이지(`/`, `/sundial`, `/2027`, `/yut`, `/samples`, `/terms`, `/privacy`)만 둔다. `/stars`는 `HARUJIDO_WEB_STARS_ENABLED=1`일 때만 넣는다. 초대와 고민 프리뷰는 넣지 않으며 기존 `noindex`를 유지한다. 주소는 `HARUJIDO_WEB_PUBLIC_ORIGIN`을 기준으로 만든다.

## 계측 계약

`POST /api/events`는 유효한 세션·CSRF·Origin 검사를 거치고 허용된 `event`/`view` 라벨만 받는다. 자유 문자열·URL·목표 날짜·이름·출생정보·풀이·궁합 본문을 받지 않는다. 서버 이벤트는 클라이언트가 보낼 수 없다. 집계 오류가 계산·등록을 막지 않는 best-effort 방식이다.

세션이 있는 이벤트는 **KST 날짜 × 브라우저 세션 × 이벤트 × 화면당 최대 1회** 집계한다. 쿠키 삭제·다른 기기는 다른 세션이다. 중복 제거 영수증에는 세션 연결 해시 키가 있으며 삭제·만료 시 제거한다. 식별자 없는 날짜별 합계는 남는다. 초대 수신자가 세션 없이 궁합을 본 경우 `invite_read`에는 계산에 성공한 횟수를 모두 더한다. 같은 사람이 두 번 보면 2건이다.

`GET /api/session`의 `interest`는 요청한 브라우저 세션의 **오늘(KST)** `premium_interest`·`product_sample_interest` 영수증 라벨과 그 날짜만 돌려준다(`Cache-Control: no-store`). 세션 해시·시각·다른 세션 기록은 응답에 없다. 화면의 관심 완료 표시와 이미 완료된 라벨의 재전송 방지에만 쓰며 새 테이블·브라우저 저장소·URL 상태를 만들지 않는다. 삭제·만료 시 영수증이 함께 지워지므로 표시도 사라진다. 샘플을 다시 연 뒤에만 관심 상태를 표시한다. 신년 공유 링크를 제외한 샘플 페이지는 로드 시 API를 호출하지 않는다. D-day 날짜·상황은 개인 일정 노출 위험 때문에 주소·브라우저 저장소·서버 DB에 기억하지 않는다(서버에는 화면 라벨 `dday` 집계만 남는다, #29).

| 이벤트 | 의미와 한계 |
| --- | --- |
| `anonymous_page_view` | 홈(`home`), 해시계 페이지(`sundial_v1`), 윷점 페이지(`yut_v1`), 별자리 페이지(`stars_v1`), 신년 페이지(`new_year_2027_v1`)의 일별 HTML GET 성공 횟수. 세션과 연결하지 않는다. |
| `visit` | 새 세션의 첫 프로필 저장·이용 이벤트 또는 기존 DB 세션 조회 시 집계한다. 조회만 하고 떠난 새 브라우저는 집계에서 빠진다. |
| `today_layout_viewed` | 해석 근거가 있는 오늘 풀이를 해당 배치로 표시한 세션. 오늘 이외의 탭이나 구조화된 근거가 없는 구형 응답은 제외한다. |
| `today_evidence_opened` | 해당 배치에서 ‘해석 근거와 한계 읽기’를 한 번 이상 펼친 세션. 접기와 다른 풀이의 펼침은 제외한다. |
| `today_invite_created` | 해당 배치에서 초대 링크 생성에 성공한 세션. 서버에서만 기록하며 전체 화면의 `invite_created`는 별도로 유지한다. |
| `invite_created`, `invite_friend_read` | 초대 링크를 만들거나 친구가 궁합을 본 초대자 세션 수를 각각 센다. |
| `invite_read` | 수신자가 본 궁합의 일별 완료 건수. 수신자 식별자가 없어 중복을 제거하지 않는다. |
| `invite_reading_viewed`, `invite_profile_saved` | 수신자가 저장 없이 첫 풀이를 본 세션 수와 별도 저장에 성공한 세션 수를 각각 센다. |
| `channel_visit` / `naver·kakao·insta·friend·x·threads` | 채널 표식(`?c=`) 유입. Threads의 키는 `threads`다. `friend`는 지인에게 직접 보낸 링크라 가격 클릭 시험(#22) 집계에서 분리해 무효로 처리한다. 실제 유입처를 보장하지 않으며 URL·referrer·다른 매개변수는 저장하지 않는다. 허용 목록은 `metrics.ENTRY_CHANNELS`에서 관리하며 클라이언트에도 반영한다. |
| `shared_link_visit` / `card` | 고정 표식 링크로 방문한 세션. 게시·발신자·SNS·이미지 열람은 알 수 없다. |
| `shared_link_visit` / `new_year_2027_v1` | `/2027`에 `ref=share`가 한 번만 있을 때 브라우저에서 페이지를 본 세션. 중복·미등록 표식은 무시하며 쿼리는 주소창에서 지운다. |
| `share_requested` / `new_year_2027_v1` | ‘친구에게 공유하기’를 누른 세션. 공유창 취소·복사 실패도 클릭으로 세며 수신자나 게시 여부는 추적하지 않는다. |
| `shared_link_visit` / `sundial_v1` | `/sundial`에 `ref=share`가 한 번만 있을 때 브라우저에서 페이지를 본 세션. |
| `share_requested` / `sundial_v1` | 해시계 카드의 공유·이미지 저장·링크 복사 중 하나를 누른 세션. 실제 게시 여부는 알 수 없다. |
| `shared_link_visit`, `share_requested` / `yut_v1` | 윷점 페이지의 공유 링크 유입과 공유·이미지 저장·링크 복사 클릭. 나온 점사는 기록하지 않는다. |
| `shared_link_visit`, `share_requested` / `stars_v1` | 별자리 페이지의 공유 링크 유입과 공유·이미지 저장·링크 복사 클릭. 생일과 찾은 별자리는 기록하지 않는다. |
| `form_started`, `profile_saved` | 입력 첫 변경과 저장 성공. 계산 성공과 구분한다. |
| `reading_viewed` | today/tomorrow/month/dday/compat 결과 표시. |
| `share_card_opened` | 미리보기 열기. 이미지 공유 완료가 아니다. |
| `share_requested`, `share_handoff` | 공유 요청과 Web Share Promise 성공. 실제 게시 완료는 아니다. |
| `share_cancelled`, `share_failed` | 취소/실패. 같은 세션의 성공과 함께 집계될 수 있다. |
| `share_download_requested`, `share_link_copied` | 다운로드 요청과 링크 복사. 저장·붙여넣기·유입 완료는 알 수 없다. |

입력 완료 비율 `profile_saved / form_started`와 같은 화면의 카드 진입 비율 `share_card_opened / reading_viewed`는 일별 세션 비율이다. 분모 0이면 산출하지 않는다. 동일 유입 코호트의 전환율이 아니며 여러 공유 동작을 더해 공유율로 표시하지 않는다. 일별 합계만으로는 같은 세션의 재방문을 판별할 수 없다.

`?from=card`는 메모리에서 판별 후 주소창에서 제거한다. 알 수 없는 표식이나 중복 `from`은 무시하고 원문 URL·referrer·발신자 ID를 통계 API에 보내지 않는다. 처리 전 페이지 오류로 집계가 누락될 수 있고 표식은 위조 가능하다. PNG만 전달하면 링크 유입으로 추적되지 않는다. 별도 localStorage/sessionStorage는 사용하지 않는다.

공개 통계 API는 없다. 운영자가 승인한 DB 사본에서 다음 읽기 전용 명령으로 식별자 없는 날짜별 합계만 확인할 수 있다. 운영 DB를 테스트용으로 가져오지 않는다.

```bash
.venv/bin/python web/metrics_report.py --database /path/to/approved-copy.sqlite3
```

### 익명 페이지 조회와 방문 집계

일별 출력의 `counts`에서 한국 날짜(`day`), 이벤트(`event`), 화면(`view`)별 건수(`count`)를 확인한다.

| 지표 | 집계 시점 |
| --- | --- |
| 변경 전 `visit / entry` | 새 브라우저도 `GET /api/session`에 성공하면 DB 세션을 만들고 방문을 기록했다. HTML만 받은 요청은 이 호출을 하지 않으면 빠졌다. |
| 변경 후 `visit / entry` | 새 브라우저는 첫 유효 프로필 저장 또는 이용 이벤트 때, 기존 DB 세션은 `GET /api/session` 때 기록한다. 전후 모두 세션당 한국 날짜별 최대 한 번이다. |
| 변경 후 `anonymous_page_view` | `/`는 `home`, `/sundial`과 `/sundial/`는 `sundial_v1`, `/yut`과 `/yut/`는 `yut_v1`, `/stars`와 `/stars/`는 `stars_v1`, `/2027`과 `/2027/`는 `new_year_2027_v1`에 합산한다. 쿠키 유무와 무관하게 HTTP 200 HTML GET마다 1회다. |

페이지 조회 집계는 `metric_counts`에 날짜·고정 라벨별 합계만 갱신한다. 세션·중복 제거 영수증을 만들지 않고 IP, 쿠키, 식별자, 쿼리, 유입 주소, `User-Agent`를 저장하거나 로그에 남기지 않는다. HEAD·오류 응답·자산·API 요청은 제외한다. `User-Agent`는 메모리에서만 확인해 알려진 검색 로봇·링크 미리보기(`Googlebot`, `Yeti`, `bingbot`, `kakaotalk-scrap`, `facebookexternalhit`, `Twitterbot` 등)를 제외한다. 카카오톡 인앱 브라우저(`KAKAOTALK`) 등 실제 방문자와 새로고침·배포 점검용 GET은 계속 포함한다. DB 쓰기 실패 시 페이지를 정상 제공하고 해당 조회는 누락될 수 있다.

- **집계 기준 변경 기록:** 코드 반영 기준일 `2026-12-29`(KST). 실제 운영 배포 시 배포 날짜(KST)와 전후 배포 SHA를 운영 배포 기록에 확정 기재한다. 이전 날짜의 페이지 조회 수는 소급 재집계할 수 없으므로 배포일 당일을 제외하고 전후 각각 온전한 한국 날짜로 비교한다.

새 브라우저가 홈을 두 번 열고 세션만 조회하면 페이지 조회는 2회, 변경 후 방문은 0회다. 같은 날 프로필을 저장하면 방문은 1회가 된다. 두 지표는 단위가 다르므로 합산하지 않는다. 배포 전후의 방문 수와 D7 재방문율은 대상 세션이 달라질 수 있다. 익명 조회 수로 재방문 여부를 추정할 수 없다.

### 오늘 풀이의 근거 펼침과 초대 생성

45rem 이하의 풀이 화면에는 `오늘 · 내 성향 · 궁합 · 더보기` 하단 메뉴가 있다. 내 성향을 끈 환경에서는 해당 탭을 숨긴다. 더보기 하단 시트에서 내일 풀이, 이번 달 흐름, 중요한 날, 나의 팔자와 출생정보 수정·삭제를 열 수 있다. iOS의 `safe-area-inset-bottom`만큼 하단 메뉴와 시트에 여백을 둔다. 입력에 초점이 있거나 가상 키보드, 입력 카드 또는 대화상자가 열리면 하단 메뉴를 숨긴다. 모바일의 `#read-cta`는 장 넘기기 아래 본문에 놓인다.

오늘 풀이의 표시 순서는 근거, 공유, 초대다. 집계는 24rem 이하를 `narrow_evidence_first`, 그보다 넓은 화면을 `wide_evidence_first`로 구분한다. 해당하는 한국 날짜와 화면 구분의 `today_layout_viewed` 세션 합계를 분모로 삼고, `today_evidence_opened`와 `today_invite_created`의 합계를 각각 나눈다. `web/today_layout_report.py`는 기존 기록의 첫 7일을 확인하는 데도 쓸 수 있다. 화면 크기 수치와 풀이 내용은 집계에 포함되지 않는다.

실제 iPhone에서 홈 표시줄과 하단 메뉴의 여백을 확인한다. 가상 키보드를 열고 닫으며 입력창과 하단 메뉴가 겹치지 않는지 확인한다.

### D7 재방문율

D7 재방문율은 세션 기록이 있는 사본에서 `python web/retention_report.py --database /path/to/approved-copy.sqlite3`로 확인한다. 첫 방문일 D의 유효 세션 중 D+7부터 D+13까지 한 번 이상 재방문한 비율을 계산한다. 관찰 기간이 끝난 날짜만 출력하며 삭제·만료 세션을 제외한다. `--source invite`는 첫 방문일에 `invite_reading_viewed`가 찍힌 세션, `--source entry`는 나머지 세션이다. 날짜는 한국 시간 기준이다.

### 클릭 시험 보고

운영 배포 기록에서 같은 커밋이 적용된 온전한 KST 날짜를 확인한 뒤 세 옵션을 함께 입력한다. `FROM_DAY`와 `TO_DAY`는 `YYYY-MM-DD` 형식이며 시작일과 종료일을 모두 포함한다.

```bash
.venv/bin/python web/metrics_report.py --database /path/to/approved-copy.sqlite3 \
  --from-day "$FROM_DAY" --to-day "$TO_DAY" --deployed-commit "$DEPLOYED_COMMIT"
```

보고서는 `metric_counts`만 읽는다. 배포 SHA는 보고용 태그이며 날짜별 합계에서는 배포를 식별할 수 없다. `totals.visit`는 일별 방문 세션 수를 더한 값이다. 같은 세션이 이틀 방문하면 2건이다. 익명 페이지 조회는 `anonymous_page_view`에서 별도로 확인한다.

`product_click_to_view`에는 `new_year_2027_v1`과 기존 두 샘플의 관심 합계(`interest`), 열람 합계(`views`), 관심/열람 비율(`ratio`)이 나란히 나온다. 계측 행이 없으면 0건이며, 상품별 열람 합계가 100 미만이면 비율은 `null`, 상태는 `표본 부족`이다. 고유 풀이 세션 수의 하한은 `sample.reading_viewed_distinct_lower_bound`에서 확인한다. [기존 가격 클릭 시험](../docs/PRICING_EXPERIMENT_PROTOCOL.md)의 판정 기준은 신년 리포트에 적용하지 않는다.

### 신년 페이지 조회 대비 관심 비율

위 기간 조회 명령에서 새 집계가 적용된 **온전한 한국 날짜**만 고른다. 배포·원복이 섞인 날은 제외한다. 이전 날짜의 페이지 조회 수는 소급 집계할 수 없다.

- `anonymous_page_view.home`은 홈 조회 합계다. 홈 방문과 신년 페이지 행동을 연결하지 않는다.
- `new_year_interest_per_page_view`는 같은 기간의 `product_sample_interest.new_year_2027_v1` 합계를 `anonymous_page_view.new_year_2027_v1` 합계로 나눈다. 일별 비율을 평균하지 않는다. 관심 기록이 없으면 0건으로 보고 분모가 0이면 비율은 `null`이다.
- 관심 기록은 있지만 신년 페이지 조회가 0인 날이 하나라도 있으면 합계는 그대로 보여 주고, 비율은 `null`로 표시하며 `caveats`에 이유를 남긴다. 하루 안에 배포 전후 조회가 섞인 경우는 감지할 수 없으므로 배포 기록으로 기간을 확인한다.
- 예를 들어 신년 페이지 조회 120회, 미리보기 열람 100건, 관심 6건이면 페이지 조회 대비 관심은 `0.05`(5%), 기존 `product_click_to_view.new_year_2027_v1.ratio`는 `0.06`(6%)이다. 기존 비율의 100건 기준은 미리보기 열람에만 적용한다.

관심은 세션·상품·한국 날짜별로 한 번만 세며 페이지 조회는 반복 요청을 모두 센다. 이 비율은 조회당 관심 빈도다. 고유 방문자 수나 구매 전환율은 알 수 없다.

## 상품 샘플·관심 표시

`/2027`은 양력 생일로 키워드를 계산한다. `POST /api/2027/keyword`는 같은 출처에서 CSRF 검증을 거친 `birth_date` 하나만 받고 저장하거나 기존 프로필을 수정하지 않는다. 별도 계측 없이 키워드와 실천 시기 한 문장, 계산 근거만 돌려준다. 기존 응답 필드 `question`은 일지와 육합을 이루는 절기월의 한국 날짜와 실천 제안을 담은 서술문이다. [가상 인물 PDF 3쪽](../docs/NEWYEAR_REPORT.md#웹-미리보기)은 키워드 계산 없이도 열 수 있다.

`/samples`는 먼저 같은 고민을 가진 가상 인물 두 사람의 해석·실천·멈출 지점을 나란히 보여 주고, 두 상품 카드를 둔 뒤, 계산값 16개 항목 표와 두 사람의 5장 예시를 둔다. 비교 영역은 `scripts/build_harujido_web_sample_comparison.py`가 `sample-comparison-lead`(상단)와 `sample-comparison-proof`(하단) 두 블록으로 만든다(`--check` / `--write`). 가상 인물의 대운은 계산값과 예시용 규칙표만 사용한다. 두 인물의 대운 해석과 실천 문장은 무료 HTML에서 제외한다.

종합 정밀 풀이 상품 카드는 5장 목차와 첫 단락을 보여 준다. 가상 성인 인물 ‘하루’의 출생정보(1992-03-08 09:15 양력·여성·한국 시간, 기준 연도 2027년)로 `premium_intro`를 계산한 결과를 정적 HTML에 옮겼다. `tests/test_harujido_web_paywall_boundary.py`가 이 문단과 엔진 출력을 대조한다. 한 주제 정밀 풀이(#22)는 다섯 주제(연애운·금전운·일·진로·공부·준비·질문 하나)와 공통 5장 목차를 보여 주고, 일·진로 질문 하나로 쓴 2장 미리보기를 둔다. 페이지 조회는 사주·자미두수·서양·베딕·외부 모델을 호출하지 않는다. 샘플 열람에 출생정보나 연락처는 필요하지 않다.

| 버전 라벨 | 상품 | 관심 표시 대상 |
| --- | --- | --- |
| `new_year_2027_v1` | 2027 신년 리포트 15쪽 PDF | 14,900원에 대한 관심 |
| `precise_topic_v1` | 종합 정밀 풀이 | 샘플 내용 |
| `single_question_v1` | 한 주제 정밀 풀이 (5종) | 샘플 내용 |

신년 리포트는 `view=new_year_2027_v1`의 열람·관심·공유 클릭·공유 링크 유입을 각각 구분한다. 공유 관련 두 합계는 날짜 범위를 지정하지 않은 `web/metrics_report.py`의 일별 출력에서 확인한다. 기존 샘플은 가격을 내린 배포일 전후의 수치를 합치지 않는다. 채널 집계는 상품 행동과 연결되지 않으므로 지인 유입을 별도로 분리해 시험한다.

이전 샘플 라벨 `self_manual_v1`(9,900원)·`conversation_guide_v1`(12,900원)·`four_perspectives_v1`(19,900원)은 #20에서 내렸다. 새 이벤트로는 받지 않고, 이미 쌓인 날짜별 합계는 집계 복원에서 그대로 읽는다.

가격은 수요·시장조사 결과가 아닌 실험 가설이다. 결제·예약·출시 알림은 없고 관심 표시도 구매 확정이 아니다. 실제 판매에는 결제·구매 복구와 별도 권한 계약이 필요하다. 네 체계 실제 리포트에는 계산·해석 검수가 선행돼야 한다.

`/samples`의 HTML 조회는 세션·집계를 만들지 않는다. `/2027`의 HTML 조회는 익명 페이지 합계에만 반영한다. 샘플을 펼치면 브라우저 세션을 준비하고 해당 상품의 `product_sample_viewed`를 기록한다. `product_sample_interest`는 같은 날 같은 상품의 열람 영수증과 만 19세 이상 자기확인 후 허용한다. 같은 세션에서 페이지를 다시 로드하고 샘플을 열면 그날 관심을 표시한 상품의 완료 상태가 복원된다. 자기확인에 생년월일을 추가 수집하지 않는다.

두 이벤트는 위 버전 라벨만 허용한다. 같은 세션·KST 날짜·상품별로 중복 제거하며 내 프로필은 필요하지 않다. 열람 없이 관심 전송은 409, 세션 없음·만료는 401, 저장 실패는 503이다. 저장 또는 당일 중복 확인에 성공해야 `202 {"ok":true}`를 반환한다. 기록 삭제는 같은 브라우저의 출생정보가 있으면 함께 지우므로 확인 화면에서 설명한다. 가격·내용을 바꾸는 실험은 새 버전 라벨을 사용한다.

다섯 주제의 `premium_interest` API 계측(`relationships`·`resources`·`career`·`study`·`question`)은 서버 계약으로 유지하되, 홈 화면의 종합 정밀 풀이·한 주제 카드는 `/2027` 안내 한 줄로 대체했다. `/samples`의 두 상품(종합·한 주제) 샘플 및 `product_sample_viewed`/`product_sample_interest` 경로는 그대로 유지한다. 이 라벨들은 세션·KST 날짜·항목별 집계이며 서로 합치지 않는다.

### 2027 신년 리포트 의견

`/2027`에서 미리보기를 열면 성인 확인이나 프로필 없이 ‘관심 없어요’를 선택해 의견을 보낼 수 있다. 체크만 하면 전송되지 않는다. 같은 브라우저 세션에서 한국 날짜 기준 하루에 한 번, 이 리포트에 대한 관심 표시와 의견 제출 중 하나만 허용한다.

같은 브라우저에서 신년 미리보기를 여러 탭에 열어 두면 관심 표시나 의견 제출이 완료된 뒤 다른 탭으로 변경 신호만 보낸다. 선택 종류·의견·세션 정보는 전달하지 않는다. 신호를 받은 탭은 공유 버튼을 유지하고, ‘샘플 다시 읽기’를 누를 때 서버에서 오늘의 선택을 확인한다.

`POST /api/feedback`은 JSON으로 `campaign`(`new_year_2027_v1`)과 `text`만 받는다. 줄바꿈을 LF로 통일한 뒤 공백을 포함해 유니코드 문자 500자까지 허용하며, 앞뒤 공백은 저장 전에 제거한다. 빈 의견은 거절한다. 이메일 주소나 전화번호 형식이 있으면 저장하지 않고 400 `contact_in_feedback`으로 지워 달라고 안내하며, 이때 하루 한 번의 제출 기회는 쓰지 않는다. 이름이나 말로 풀어 쓴 번호는 걸러내지 못한다. 유효한 세션, CSRF 토큰, 동일 출처의 Origin, 당일 열람 기록이 필요하다. 기존 요청 제한에 더해 같은 접속 주소에서 세션을 바꿔도 프로세스별 10분에 20회까지 시도할 수 있다. 접속 주소는 기존 신뢰 프록시 설정에 따라 결정한다.

저장 성공은 201, 당일 미열람·중복·관심 표시와의 충돌은 409, 요청 제한은 429다. `GET /api/session`의 `feedback`에는 오늘의 한국 날짜와 이 세션이 의견을 제출한 캠페인 키 목록만 담는다. 의견 본문은 웹 API로 반환하거나 `/api/events`에 보내지 않는다.

SQLite 스키마 버전 2에서 `campaign_feedback`에 한국 날짜, 캠페인 키, 본문만 저장한다. IP·User-Agent·세션 식별자를 붙이지 않는다. 중복 방지용 `feedback_receipts`는 세션 해시·날짜·캠페인 키를 복합 기본 키로 삼고, 삽입 순서로 본문과 연결되지 않도록 `WITHOUT ROWID`로 만든다. 이 기록은 다음 한국 날짜부터 정리한다. 브라우저 기록 삭제 시 제출 기록은 지우며 본문은 제출일을 포함해 180일간 보관한다. 앱 시작·세션 생성·주기적 정리 때 만료된 행을 삭제한다.

운영자는 접근이 제한된 DB 사본에서 최근 의견을 읽기 전용으로 확인한다. 기본값은 최근 30일 중 최신 20건이다. 입력자가 개인정보를 적거나 제출 건수가 적은 날 작성자를 추정할 수 있으므로 결과를 로그·이슈·공개 자료에 붙이지 않는다.

```bash
.venv/bin/python web/feedback_report.py --database /path/to/approved-copy.sqlite3 --limit 20 --days 30
```

## 추가 API

`POST /api/compat`와 `POST /api/readings/date`는 유효 세션·내 프로필·CSRF가 필요하다. 다른 사용자 ID로 프로필을 선택할 수 없다. 입력 오류 400, 세션 없음 401, CSRF/Origin 오류 403, 내 프로필 없음 409, 계산 실패는 `computed:false`와 503이다. 실패 시 가짜 점수를 반환하지 않는다.

- 한국 음력 출생일·윤달 입력, 양력 정규화와 원본 날짜 수정 계약, 지원 범위 및 독립 대조 자료는 [한국 음력 입력](../docs/web-lunar-calendar.md)을 참고한다. 본인과 상대 입력 모두 지원하며, 기존 저장 정보는 양력을 기본으로 읽는다.
- 궁합 입력 구조는 `{"partner":{"birth_date":"1990-01-01","birth_time":"","timezone":"Asia/Seoul"}}`다. 가상 예시이며 상대 시간대는 내 시간대와 독립적이다. 간지·오행 응답도 파생 개인정보다.
- 발신자는 `/api/compat/invite`에서 GET으로 활성 여부를 확인하고, POST로 발급하거나 DELETE로 취소한다. 수신 화면은 쿠키 없이 `POST /api/compat/invite/preview`에 토큰을, `POST /api/compat/invite/read`에 토큰과 `partner` 입력을 JSON 본문으로 보낸다. 입력 화면을 열면 조회 횟수는 그대로다. 서버는 검증된 계산 요청을 접수할 때 1회를 차감한 뒤 발신자의 현재 프로필로 계산한다. 이후 계산 실패도 1회에 포함된다. 횟수 소진·시간 만료·취소·미등록 토큰에는 같은 404 안내를 반환한다. 조회 횟수 열이 없는 예전 DB를 업그레이드하면 누적 조회 횟수를 확인할 수 없는 기존 초대는 모두 만료된다.
- 초대받은 사람이 직접 입력한 값으로 본인 풀이를 선택하면 같은 탭의 `sessionStorage`로 한 번 전달한다. 홈은 즉시 값을 지우고 10분 이상 지난 입력을 버린다. `POST /api/readings/invite`는 세션·CSRF·Origin을 검사해 프로필 저장 없이 첫 풀이를 계산한다. 기존 프로필이 있으면 409로 거절한다. 별도로 저장을 선택해야 `PUT /api/profile`을 호출한다.
- 비저장 계산은 JSON 본문을 Flask 요청 객체에 캐시하지 않는다. 엔진 예외를 기록할 때는 고정 문구를 사용하며 계산 실패 응답에도 엔진의 오류 원문을 넣지 않는다. 외부 수집기는 [배포 전 오류 추적 점검](../docs/G1_INVITE_HANDOFF_SPEC.md#배포-전-오류-추적-점검)을 참고한다.
- D-day는 ISO 날짜 `date`와 general/exam/meeting의 `scenario`를 받는다. 세션/저장 응답의 `reading_window`를 기준으로 날짜를 선택한다. 이 필드 없는 이전 응답에서는 D-day를 비활성화하고 기존 일일 풀이를 유지한다.

## 통합 성향과 출생 위치 — 기본 비활성

| 환경변수 | 정확히 `1`일 때 허용하는 기능 |
| --- | --- |
| `HARUJIDO_WEB_INTEGRATED_ENABLED` | 통합 탭·결과 이미지·`GET /api/readings/integrated` |
| `HARUJIDO_WEB_BIRTH_LOCATION_ENABLED` | 위치 기반 점성술 풀이에 쓰는 출생 도시·위도·경도 쌍 입력·저장 |
| `HARUJIDO_WEB_STARS_ENABLED` | [별자리 페이지](#별자리-페이지와-카드) `/stars`와 홈 카드 링크, 사이트맵 항목 |

설정은 앱 생성 시 읽고 서로 독립적이다. 빈 값·`0`·`false`는 활성화하지 않는다. Python 앱 설정 주입 시 각각 `INTEGRATED_ENABLED=True`, `BIRTH_LOCATION_ENABLED=True`를 명시한다. 별자리 페이지는 `STARS_ENABLED=True`이며 켜면 누구나 볼 수 있다. 나머지 둘은 켜면 해당 앱의 등록 사용자에게 제공되며 결제·유료 권한 검사가 아니다.

통합 비활성 시 세션 유무와 관계없이 API는 404이고 엔진을 호출하지 않는다. 비활성 화면 계측도 거절한다. 위치 비활성 시 `birthplace_text`, `latitude`, `longitude`를 포함한 저장은 빈 문자열·null도 거절한다. 기존 위치를 조회·일반 수정으로 자동 삭제하지는 않으며 명시적 정보 삭제는 위치와 세션 연결 기록까지 제거한다. 사주의 진태양시 옵션은 이 플래그와 독립적이다. 시각 미상인 기존 프로필을 수정할 때도 저장된 보정 선택과 경도를 유지한다. 정확한 시각을 입력하면 해당 설정으로 풀이한다. 보정을 켰을 때만 프로필에 `solar_longitude`를 저장한다. 위치 저장이 꺼져 있으면 비교에 쓸 도시 선택은 현재 페이지에서만 유지한다. 시계 시각 기준으로 저장한 프로필을 다시 열 때 시간대에서 도시나 경도를 추정하지 않는다.

홈의 `PUT /api/profile`은 `X-Harujido-Profile-Source: create`로 최초 등록을 요청한다. 기존 정보 대신 새 사람의 정보를 저장하기로 선택하면 `replace`와 세션 조회에서 받은 `X-Harujido-State`를 보낸다. 교체할 때는 이전 위치를 포함한 모든 프로필 값을 지우고 새 입력만 저장하며 기존 궁합 초대 링크도 종료한다. 최초 등록 전에 다른 탭에서 저장했거나 교체할 정보가 달라졌다면 409를 반환한다. 다음 제출에서 최신 정보를 다시 확인한다. 일반 수정은 기존 정책을 따른다.

위치 수집을 켠 경우 목록에서 도시를 한 번 고르면 도시명과 대표 좌표를 상승점 계산에 사용하고, 진태양시를 켰으면 같은 경도로 일·시주를 보정한다. 직접 입력에서는 도시명을 80자 이내로 적을 수 있다. 상승점 계산에는 위도(-90~90)와 경도(-180~180)를 함께 입력한다. 보정용 경도만 입력할 수도 있다. 도시 선택을 비우고 저장하면 기존 위치를 지운다. 시간대는 도시 목록에 연결된 IANA 식별자를 사용하거나 직접 지정할 수 있다.

통합 성향은 사주·자미두수·서양 점성술·베딕 점성술·기문둔갑을 함께 읽고 문장별 계산 근거를 제공한다. 기문둔갑은 출생 시각의 절기와 현지 민간시로 본명국을 계산한다. 질문 시각의 기문국은 별도 API인 `GET /api/qimen`에서 제공하며 `HARUJIDO_WEB_QIMEN_ENABLED=1`일 때만 열린다. 계산 불가·부분 계산·실제 사용 여부를 구분하고 기간별 예측이나 적중률을 만들지 않는다. 파생 자료를 익명 정보라고 부르지 않는다. 외부 모델 호출은 없다.

`GET /api/readings/integrated`의 `lead.personal_fact`는 확인된 연·월·일·시의 간지와 일간의 뜻을 한 문장에 담는다. 일주가 없으면 문장을 생략하고 공유 텍스트에는 추가하지 않는다. 시각 미상이나 절입 경계에서 확정되지 않은 기둥은 표시하지 않는다.

시간 정보와 미리보기는 `/api/chart`에서 받는다. 「내 성향」을 다시 누르거나 화면으로 돌아오면 프로필 시간대의 기준일을 확인한다. 기기의 날짜가 그대로인 경우에도 기존 세션 확인 요청의 `X-Harujido-Reading-Day` 헤더로 서버가 기준일을 넘겼는지 검사한다. 날짜가 바뀌면 원국 기반 본문을 유지하고 차트만 갱신한다. 연간 달력은 프로세스에서 한 번 계산해 재사용한다. 계산 중인 요청은 결과를 공유하며 실패한 달력은 저장하지 않는다.

통합 탭의 한 줄 결론 아래에서 원하는 체계를 하나씩 펼쳐 읽을 수 있다. 각 체계의 요약은 어떤 주제를 읽었는지 밝히고, 펼친 본문은 그 체계가 사용한 계산값과 해석을 주제별로 짝짓는다. 출생시각 미상 등으로 풀이에서 빠진 체계에는 제외 사유를 표시한다. 목차에서 관심 있는 장으로 바로 가면 같은 주제를 여러 체계가 어떻게 읽었는지 비교하고 생활에 맞는 실천 제안을 확인할 수 있다.

선택 환경은 `web/requirements-integrated.txt`다. 서양·베딕 차트와 기문국의 절기 계산은 Skyfield와 JPL DE440s를 공유하고, 베딕 차트에는 내장 Lahiri (Chitra Paksha) 보정과 평균 달 교점을 적용한다. 코드 공개, 기능의 공개 서비스 활성화, 실제 판매를 별도 결정으로 다룬다. [의존성 범위](../docs/PUBLIC_SETUP.md)를 먼저 확인한다.

로컬 임시 미리보기에서 선택 기능을 시험하는 예시다. 운영 활성화 지시가 아니다.

```bash
HARUJIDO_WEB_INTEGRATED_ENABLED=1 HARUJIDO_WEB_BIRTH_LOCATION_ENABLED=1 \
  .venv/bin/python -B web/preview.py --port 8767
```

## 검증과 정적 자료

[개발 환경 설치](../docs/PUBLIC_SETUP.md) 후 공개 후보본에 남아 있는 테스트만 실행한다. 비공개 운영 자료·개인 기준 연구 fixture·그에 의존하는 회귀 테스트는 이 후보본에서 제외했다. 원본의 전체 회귀 범위와 동일하다고 주장하지 않는다.

기본 HTTP·계측·궁합/D-day 검증 예시:

```bash
.venv/bin/python scripts/run_harujido_tests.py tests/test_harujido_web.py \
  tests/test_harujido_web_metrics.py tests/test_harujido_web_situations.py
```

브라우저 검사는 실행 중인 로컬 임시 preview와 가상 프로필만 사용한다. Playwright/Chromium이 필요하다. 기본·공유·샘플·관심·기능 스위치·통합 검사 스크립트가 `scripts/check_harujido_web_*browser.py`에 있다. 각 스크립트의 `--help`로 인자를 확인하고 `--output`은 소스 밖의 임시 산출물 디렉터리로 지정한다. 기능 스위치 기본 검사는 비활성 preview, 통합 검사는 위 선택적 preview에 연결한다.

등록·재방문·삭제 격리, 응답 유실·늦은 응답, PNG 형식·한글 표시와 계측 입력 경계를 검증한다. 네이티브 공유·클립보드는 대역이므로 실제 모바일 앱 게시나 공개 배포까지 검증했다는 뜻은 아니다.

통합 환경의 Playwright 검사에서는 임시 서버와 가상 명식 다섯 개로 같은 장별 결론을 가진 두 쌍과 시각 미상 한 사례를 확인한다. 한 줄 요약·개인별 사실, 대운과 절기월, 미리보기를 390×844px 화면으로 각각 저장한다.

```bash
HARUJIDO_EPHEMERIS_PATH=/path/to/de440s.bsp \
  .venv/bin/python -B scripts/check_harujido_web_money04_browser.py --output /tmp/harujido-money04
```

웹 글꼴은 Pretendard Variable과 Noto Sans CJK KR의 OFL 고지를 함께 배포한다. 재생성에 필요한 원본과 fonttools·brotli 버전은 `scripts/build_harujido_web_font.py`에서 확인한다. 첫 화면의 실제 전송량은 `python scripts/check_harujido_web_font_budget_browser.py`로 측정한다. 공통 OG 이미지 재생성은 `scripts/build_harujido_web_og_image.py`와 Playwright·Pillow를 사용한다. 제3자 고지·출처를 유지한다. 프로젝트 자체 자료에는 루트 [LICENSE](../LICENSE)가 적용된다.

## 개인정보 처리방침과 운영자 정보

공개 페이지 `/privacy`, `/privacy/`는 세션이나 이용 계측 없이 표시합니다.
공개 origin 설정 여부와 관계없이 DB를 열기 전에 설정값에 섞인 제어문자와 다른 환경변수 할당을 검사합니다. 개인정보·운영자 설정의 잘못된 따옴표도 거부합니다. 검증에 실패하면 시작이 중단되고 오류에는 문제 설정 키만 표시됩니다.

`HARUJIDO_WEB_PUBLIC_ORIGIN`을 설정하면 시작 시 아래 환경변수 6개에 모두 유효한 한 줄 값이 필요합니다. 빈 값, 항목명만 나열한 사업자 정보, 자리표시자, WHOIS 프라이버시 프록시 주소는 거부합니다. 공개 origin을 설정하지 않은 환경에서는 빈 값을 “미기재 — 운영 전 입력 예정”으로 표시합니다. 입력값은 HTML에서 이스케이프합니다.

- `HARUJIDO_WEB_OPERATOR_NAME`: 운영자 이름
- `HARUJIDO_WEB_OPERATOR_BUSINESS_INFO`: 상호·대표자·사업자등록번호·주소 (하나의 자유 형식 문자열). 값을 바꾸면 [배포 점검](../docs/WEB_LAUNCH.md#6-공개-직후-확인)으로 기본 글꼴에 없는 글자가 있는지 확인합니다.
- `HARUJIDO_WEB_PRIVACY_OFFICER`: 개인정보 보호책임자
- `HARUJIDO_WEB_PRIVACY_CONTACT`: 권리 요청·문의 연락처
- `HARUJIDO_WEB_HOSTING_INFO`: 호스팅·CDN 업체와 서버 국가
- `HARUJIDO_WEB_PRIVACY_EFFECTIVE_DATE`: 시행일 (실제 날짜인 YYYY-MM-DD만 허용)
- `HARUJIDO_WEB_MAIL_ORDER_NUMBER` (선택): 통신판매업 신고번호. 설정하면 공개 환경에서 자리표시자·제어문자를 거부하고, `HARUJIDO_WEB_OPERATOR_BUSINESS_INFO`·`HARUJIDO_WEB_SUPPORT_PHONE`·`HARUJIDO_WEB_PRIVACY_CONTACT`와 함께 `/`, `/2027`, `/samples`, `/terms`, `/privacy`, `/invite/`, `/preview/concern` 하단 및 `/terms#business`에 표시합니다. 비어 있으면 하단 사업자 줄을 숨기고 `/terms#business`에는 판매 전 안내 목록을 유지합니다.
- `HARUJIDO_WEB_SUPPORT_PHONE` (선택): 대표 전화번호. 설정하면 공개 환경에서 자리표시자·제어문자를 거부하고, `HARUJIDO_WEB_MAIL_ORDER_NUMBER`가 함께 설정된 경우 전 페이지 하단(`대표전화 ...`)과 `/terms#business`에 표시합니다. 모든 항목이 채워지면 `/terms#business` 배지가 `운영 기준`으로 표시됩니다.

공개 전 법률 검토와 운영 정보 입력, 구제 기관 연락처 재확인이 필요합니다.
판매 전 환불 조건과 구매 복구 설계, 런타임 라이선스는 [판매 전 신뢰 정책](../docs/TRUST_AND_REFUND_POLICY.md)에서 확인합니다.
