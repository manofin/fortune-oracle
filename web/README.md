# Fortune Oracle 모바일 웹

기존 사주 계산 엔진을 사용하는 Python/Node 웹이다. 특정 운영 서비스의 배포 상태를 전제로 하지 않는다. [설치·검증·배포 준비](../docs/PUBLIC_SETUP.md)와 [개인정보·비밀 설정](../docs/SECURITY.md)을 함께 확인한다.

화면을 수정할 때는 [웹 디자인 기준](../docs/WEB_DESIGN.md)의 색·타이포그래피·반응형 구성과 검증 범위를 따른다.

## 실행

Python 3.14, Node.js와 npm이 필요하다. 저장소 루트에서 실행한다.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r web/requirements.txt
npm ci --prefix plugins/hermes_ext/fortune_oracle/scripts
.venv/bin/python web/preview.py
```

Node 계산 브리지와 `lunar-javascript`는 잠금 파일에서 복원한다. 기본 웹은 Hermes gateway·Telegram SDK·운영 vendor 없이 실행한다. `node_modules`, venv와 운영 DB는 저장소에 포함하지 않는다.

preview는 `127.0.0.1:8765`만 열고 임시 DB와 비밀키를 사용한다. 종료하면 임시 데이터가 삭제된다. 원격 서버의 loopback 주소는 휴대폰에서 열리는 공개 주소가 아니다. 공개 서비스에는 미리보기 서버를 사용하지 않는다.

## 서비스 설정

| 환경변수 | 용도 |
| --- | --- |
| `FORTUNE_WEB_STORE` | 웹 전용 SQLite의 절대 경로. 기존 Telegram store와 분리한다. |
| `FORTUNE_WEB_SECRET` | 32자 이상 무작위 비밀값. 테스트·다른 앱과 공유하지 않는다. |
| `FORTUNE_WEB_VERSION` | 배포 소스 식별자. |
| `FORTUNE_WEB_PUBLIC_ORIGIN` | 정확한 HTTPS origin. 경로·사용자정보는 허용하지 않는다. |

실제 값은 소스 밖의 private `runtime.env`에 두며 비밀값을 Git·명령 인자·셸 기록·로그에 넣지 않는다. `.env.example`은 값 없는 목록이며 자동 로드되지 않는다. [생성 예시](../docs/PUBLIC_SETUP.md)는 값을 화면에 출력하지 않는다.

`web/deploy/fortune-oracle-web.service`는 별도 user systemd 서비스의 템플릿이다. `@RUNTIME@`, `@NODE_DIR@`, `EnvironmentFile`, DB 쓰기 허용 경로를 자신의 설치에 맞춰야 한다. 기존 gateway 환경을 복사하거나 상속하지 않는다. 템플릿을 제공한다는 사실은 서비스 설치·재시작·외부 노출을 수행했다는 뜻이 아니다.

운영은 HTTPS 앞단과 loopback backend를 사용한다. 기본 쿠키는 Secure/HttpOnly/SameSite=Lax다. CSRF Origin을 설정한 public origin과 비교하며 클라이언트 X-Forwarded-*는 신뢰하지 않는다. Gunicorn은 1 worker와 여러 threads로 실행하고 `--preload`는 사용하지 않는다. 앱 시작 이후 만료 정리 스레드가 실행되어야 한다. 계산 동시 실행은 최대 4개다.

유효한 브라우저 세션은 각각 120회/60초 요청 예산을 갖는다. 세션이 없거나 쿠키가 위조·삭제·만료된 요청은 연결 주소별 120회/60초로 묶는다. 같은 프록시를 거치는 정상 사용자들이 하나의 120회 예산을 공유하지 않는다. DB 조회 앞에는 별도로 연결 주소별 3,600회/60초 상한을 둔다. 이 높은 상한은 프록시 뒤에서 공유되므로, 앞단의 남용 방지와 실제 트래픽 용량 검토를 대신하지 않는다. 클라이언트가 보낸 `X-Forwarded-For`로 제한을 우회하거나 원본 주소를 추정하지 않는다.

두 제한기는 각각 최대 4,096개 항목을 메모리에 보관하며, 세션 키는 원문 쿠키가 아닌 해시다. 차단 응답은 `429`와 남은 창에 맞춘 `Retry-After`를 반환하고, 거절 요청이 창을 연장하지 않는다. 한도와 상태는 프로세스 단위이며 여러 worker/인스턴스 사이에 공유되지 않는다. `create_app`의 정수 설정 `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW`, `RATE_LIMIT_CAPACITY`, `RATE_LIMIT_INGRESS_REQUESTS`로 조정할 수 있다. 다중 사용자 부하·대규모 공개 운영 검증은 별도 과제다. Python/Node subprocess를 실행할 수 없는 Worker 전용 호스팅에는 현재 서버를 그대로 올릴 수 없다.

## 기능과 개인정보 경계

- 입력 폼 → 프로필 저장 → 오늘·내일·월간 흐름을 제공한다. 등록 성공과 계산 성공을 구분한다.
- 계산된 간지·경험적 해석 지수·비계산 상태를 구분한다. 시각 미상이나 절기 경계일은 엔진이 산출한 범위만 표시한다.
- 무료 `/api/chart`는 원국·신살, 현재 대운 한 구간, 입춘 기준 올해 세운과 현재 절기월 한 줄, 자미두수 명궁 카드 한 장을 제공한다. 서버의 `chart_boundary.py`가 JSON 직렬화 전에 전체 계산 결과에서 허용 필드만 고른다. 다른 기간·궁과 대운·세운의 행동·주의 해설은 보내지 않는다. 출생시각·성별이 없어도 일간으로 계산할 수 있는 세운·월운은 제공하고, 대운·명궁은 보류 사유를 표시한다.
- 웹 전용 SQLite와 서버 발급 브라우저 토큰으로 자료를 격리한다. 원문 쿠키는 DB에 저장하지 않으며 클라이언트가 소유자 ID를 선택할 수 없다.
- 현재 브라우저 세션은 90일이다. 계정·기기 간 복원 기능이 없으며 쿠키를 지우면 기존 정보에 접근할 수 없다. 등록 전에 이를 안내한다.
- 삭제 시 프로필과 세션 행을 제거하고 이전 쿠키의 늦은 저장이 이를 되살리지 않게 한다. 유효한 세션 조회는 읽기만 하며, 만료된 쿠키를 조회하면 그 세션과 연결 영수증을 바로 제거한다. 다른 만료 행은 시작·신규 세션 시와 서버 실행 중 기본 60초마다 정리한다. 잠금 때문에 조회가 지연돼도 조회 완료 시각에 만료를 다시 판단한다.
- 같은 브라우저의 다른 탭에서 저장·삭제하면 고정된 `BroadcastChannel` 메시지로 기존 입력·풀이·공유 이미지를 비운다. 메시지에는 식별자·개인정보를 넣지 않으며 `localStorage`·`sessionStorage`에 쓰지 않는다. 전송한 저장·삭제 요청의 완료 확인은 화면 요청 취소와 분리하되 제한시간은 유지하고, 늦은 응답은 지워진 화면을 되살리지 못한다. 화면을 나갈 때 개인정보 상태를 비우고 뒤로 가기 캐시에서 복귀하면 세션을 다시 확인한다. 새 문서로 뒤로 가기를 할 때도 브라우저가 복원한 본인·상대방 입력칸을 비우고 확인된 현재 프로필만 채운다. 채널을 지원하지 않거나 차단한 브라우저에서는 열린 다른 탭의 즉시 초기화를 보장하지 않으며 새로고침이 필요하다. 이미 저장·외부 공유한 PNG를 삭제하는 기능은 아니다.
- SQLite secure_delete가 파일시스템 스냅샷·호스팅 백업까지 지운다는 보장은 없다. 공개 운영 환경의 로그·백업은 [판매 전 신뢰 정책](../docs/TRUST_AND_REFUND_POLICY.md#백업서버-로그-보존과-삭제)에 따라 보존·삭제를 설정한다.
- [백업·복구 도구](../docs/WEB_RECOVERY.md)는 비공개 전체 백업과 **날짜별 합계만의 복구**를 제공한다. 옛 프로필·세션은 복구하지 않으며 모든 브라우저가 다시 등록해야 한다. 운영 파일 교체나 서비스 재시작은 수행하지 않는다.
- 궁합은 내 세션 프로필과 요청의 상대 정보를 즉석 비교한다. 상대 이름·사용자 ID를 받지 않으며 상대 출생정보나 풀이 본문을 DB에 저장하지 않는다. 입력칸은 요청 후 비운다. 시각 미상은 부분 비교로 표시하고 관계 성공 확률은 만들지 않는다.
- D-day는 내 시간대의 오늘부터 365일 뒤까지다. 기존 일일 산식을 사용하고 general/exam/meeting 선택은 성찰 질문만 바꾼다. 시험·발표·만남의 성공률을 제공하지 않는다.
- 개인정보 응답은 no-store, 공개 정적 파일은 ETag 재검증을 허용한다. 외부 폰트·분석 SDK·모델 호출은 없다.

## 공유

오늘·내일·D-day 카드는 브라우저 Canvas로 만드는 1080×1350 PNG다. 날짜·키워드·해석 지수만 담고 이름·출생 원문·팔자는 넣지 않는다. 엔진이 키워드를 더 반환해도 카드에는 기존 순서의 첫 3개만 표시하며 상세 계산은 바꾸지 않는다. 세 키워드는 같은 영역·서체 크기·색으로 묶고 날짜와 한계 설명은 보조정보로 둔다.

미리보기에서 앱 공유·PNG 다운로드·홈 링크 복사를 제공한다. 파일 공유가 없는 브라우저에서는 저장을 주 동작으로 올린다. 휴대폰 버튼 높이는 44px 이상이다. 공유 내용도 출생정보에서 파생된 해석이므로 익명 정보라고 부르지 않는다. 파일 공유를 누르면 선택한 앱에 PNG가 전달될 수 있음을 안내한다.

공통 OG 소개 이미지와 canonical은 `FORTUNE_WEB_PUBLIC_ORIGIN`의 절대 URL을 사용한다. JavaScript 없는 크롤러도 제목·설명·1200×630 PNG를 읽을 수 있다. 개인 이름·출생정보·개인 결과는 넣지 않으며 HTML/이미지 조회 자체로 쿠키·프로필·계측 행을 만들지 않는다. PNG는 체크인된 정적 파일이고 운영 요청마다 생성하지 않는다.

홈 링크 복사는 `/?from=card` 고정 표식만 만든다. 기존 query/hash·개인정보를 복사하지 않는다. 개인 결과 URL·개인 OG·친구 초대 세션·외부 공유 SDK는 없다. 이미지 공유와 별도 링크 복사는 독립 동작이다. 실제 모바일 OS의 앱 전달·게시 여부·공유 앱의 OG 캐시는 플랫폼별로 별도 확인해야 한다.

## 계측 계약

`POST /api/events`는 유효한 세션·CSRF·Origin 검사를 거치고 허용된 `event`/`view` 라벨만 받는다. 자유 문자열·URL·목표 날짜·이름·출생정보·풀이·궁합 본문을 받지 않는다. 서버 이벤트는 클라이언트가 보낼 수 없다. 집계 오류가 계산·등록을 막지 않는 best-effort 방식이다.

집계 단위는 **KST 날짜 × 브라우저 세션 × 이벤트 × 화면당 최대 1회**다. 사람 수·클릭 수가 아니다. 쿠키 삭제·다른 기기는 다른 세션이다. 중복 제거 영수증에는 세션 연결 해시 키가 있으며 삭제·만료 시 제거한다. 식별자 없는 날짜별 합계는 남는다. 해시를 익명화 보장으로 표현하지 않는다.

`GET /api/session`의 `interest`는 요청한 브라우저 세션의 **오늘(KST)** `premium_interest`·`product_sample_interest` 영수증 라벨과 그 날짜만 돌려준다(`Cache-Control: no-store`). 세션 해시·시각·다른 세션 기록은 응답에 없다. 화면의 관심 완료 표시와 이미 완료된 라벨의 재전송 방지에만 쓰며 새 테이블·브라우저 저장소·URL 상태를 만들지 않는다. 삭제·만료 시 영수증이 함께 지워지므로 표시도 사라진다. 샘플 페이지는 로드 시 API를 호출하지 않으므로 샘플을 다시 연 뒤에 표시한다. D-day 날짜·상황은 개인 일정 노출 위험 때문에 주소·브라우저 저장소·서버 DB에 기억하지 않는다(서버에는 화면 라벨 `dday` 집계만 남는다, #29).

| 이벤트 | 의미와 한계 |
| --- | --- |
| `visit` | 서버 세션 조회/생성. 최초 유입 코호트가 아니다. |
| `channel_visit` / `naver·kakao·insta·friend·x·threads` | 채널 표식(`?c=`) 유입. Threads의 키는 `threads`다. `friend`는 지인에게 직접 보낸 링크라 가격 클릭 시험(#22) 집계에서 분리해 무효로 처리한다. 실제 유입처를 보장하지 않으며 URL·referrer·다른 매개변수는 저장하지 않는다. 허용 목록은 `metrics.ENTRY_CHANNELS`에서 관리하며 클라이언트에도 반영한다. |
| `shared_link_visit` / `card` | 고정 표식 링크로 방문한 세션. 게시·발신자·SNS·이미지 열람은 알 수 없다. |
| `form_started`, `profile_saved` | 입력 첫 변경과 저장 성공. 계산 성공과 구분한다. |
| `reading_viewed` | today/tomorrow/month/dday/compat 결과 표시. |
| `share_card_opened` | 미리보기 열기. 이미지 공유 완료가 아니다. |
| `share_requested`, `share_handoff` | 공유 요청과 Web Share Promise 성공. 실제 게시 완료는 아니다. |
| `share_cancelled`, `share_failed` | 취소/실패. 같은 세션의 성공과 함께 집계될 수 있다. |
| `share_download_requested`, `share_link_copied` | 다운로드 요청과 링크 복사. 저장·붙여넣기·유입 완료는 알 수 없다. |

입력 완료 비율 `profile_saved / form_started`와 같은 화면의 카드 진입 비율 `share_card_opened / reading_viewed`는 일별 세션 비율이다. 분모 0이면 산출하지 않는다. 동일 유입 코호트의 전환율이 아니며 여러 공유 동작을 더해 공유율로 표시하지 않는다. D1/D7 유지율·공개 게시율·추천인 전환·바이럴 계수·결제 전환은 산출하지 않는다.

`?from=card`는 메모리에서 판별 후 주소창에서 제거한다. 알 수 없는 표식이나 중복 `from`은 무시하고 원문 URL·referrer·발신자 ID를 통계 API에 보내지 않는다. 처리 전 페이지 오류로 집계가 누락될 수 있고 표식은 위조 가능하다. PNG만 전달하면 링크 유입으로 추적되지 않는다. 별도 localStorage/sessionStorage는 사용하지 않는다.

공개 통계 API는 없다. 운영자가 승인한 DB 사본에서 다음 읽기 전용 명령으로 식별자 없는 날짜별 합계만 확인할 수 있다. 운영 DB를 테스트용으로 가져오지 않는다.

```bash
.venv/bin/python web/metrics_report.py --database /path/to/approved-copy.sqlite3
```

### 클릭 시험 보고

운영 배포 기록에서 같은 커밋이 적용된 온전한 KST 날짜를 확인한 뒤 세 옵션을 함께 입력한다. 시작일과 종료일을 모두 포함한다.

```bash
.venv/bin/python web/metrics_report.py --database /path/to/approved-copy.sqlite3 \
  --from-day 2026-12-01 --to-day 2026-12-07 --deployed-commit "$DEPLOYED_COMMIT"
```

보고서는 `metric_counts`만 읽는다. 배포 SHA는 보고용 태그이며 날짜별 합계에서는 배포를 식별할 수 없다. 날짜·이벤트·화면별 세션 합계와 고유 풀이 세션 수의 하한을 함께 제공한다. 상품별 열람 합계가 100 미만이면 관심/열람 비율을 `표본 부족`으로 표시한다. 계측된 행이 없는 상품·채널·테마는 해당 목록에 나타나지 않는다. 판정 기준과 해석 범위는 [가격 클릭 시험 사전 판정 기준](../docs/PRICING_EXPERIMENT_PROTOCOL.md)을 따른다.

## 상품 샘플·관심 표시

`/samples`는 대표 상품 하나(#20)의 목차, 가설 가격, 1장(서장)을 보여 준다. 서장은 가상 성인 인물 ‘하루’의 가상 출생정보(1992-03-08 09:15 양력·여성·한국 시간, 기준일 2026-12-07)로 `premium_intro`를 계산한 결과를 정적 HTML에 옮긴 것이며, `tests/test_fortune_oracle_web_paywall_boundary.py`가 엔진 출력과 같은지 검사한다. 페이지 조회는 사주·자미두수·서양·베딕·외부 모델을 호출하지 않는다. 샘플 열람에 출생정보나 연락처는 필요하지 않다.

| 버전 라벨 | 상품 | 가설 가격 |
| --- | --- | --- |
| `precise_topic_v1` | 정밀 풀이 · 한 주제 | 9,900원 |

이전 샘플 라벨 `self_manual_v1`(9,900원)·`conversation_guide_v1`(12,900원)·`four_perspectives_v1`(19,900원)은 #20에서 내렸다. 새 이벤트로는 받지 않고, 이미 쌓인 날짜별 합계는 집계 복원에서 그대로 읽는다.

가격은 수요·시장조사 결과가 아닌 실험 가설이다. 결제·예약·출시 알림은 없고 관심 표시도 구매 확정이 아니다. 실제 판매에는 결제·구매 복구와 별도 권한 계약이 필요하다. 네 체계 실제 리포트에는 계산·해석 검수가 선행돼야 한다.

정적 HTML 조회는 세션·집계를 만들지 않는다. 샘플을 열면 브라우저 세션을 준비하고 `product_sample_viewed`를 기록한다. 완독 증거는 아니다. `product_sample_interest`는 같은 날 같은 상품의 열람 영수증과 만 19세 이상 자기확인 후 허용한다. 자기확인은 나이 검증이 아니며 생년월일을 추가 수집하지 않는다.

두 이벤트는 위 버전 라벨만 허용한다. 같은 세션·KST 날짜·상품별로 중복 제거하며 내 프로필은 필요하지 않다. 열람 없이 관심 전송은 409, 세션 없음·만료는 401, 저장 실패는 503이다. 저장 또는 당일 중복 확인에 성공해야 `202 {"ok":true}`를 반환한다. 기록 삭제는 같은 브라우저의 출생정보가 있으면 함께 지우므로 확인 화면에서 설명한다. 가격·내용을 바꾸는 실험은 새 버전 라벨을 사용한다.

무료 풀이 후 네 테마(관계·돈과 생활 습관·일과 진로·공부와 준비)의 `premium_interest`도 제공한다. 서양 점성술·자미두수 상세 테마는 #20에서 뺐다(자미두수 12궁 해설은 대표 상품에 포함, 서양 점성술은 대표 상품 범위 밖). 이 경로는 기존 내 프로필 요구를 유지하고 추가 연락처를 수집하지 않는다. 세션·KST 날짜·테마별 집계이며 새 상품 샘플 관심과 합치지 않는다. 서버 확인 202 이후에만 완료를 표시하고 503·401·8초 확인 제한에는 재시도와 늦은 응답 차단을 제공한다. 관심/열람 비율은 탐색 지표이며 사람 수·구매 전환·알림 구독자 수가 아니다.

## 추가 API

`POST /api/compat`와 `POST /api/readings/date`는 유효 세션·내 프로필·CSRF가 필요하다. 다른 사용자 ID로 프로필을 선택할 수 없다. 입력 오류 400, 세션 없음 401, CSRF/Origin 오류 403, 내 프로필 없음 409, 계산 실패는 `computed:false`와 503이다. 실패 시 가짜 점수를 반환하지 않는다.

- 한국 음력 출생일·윤달 입력, 양력 정규화와 원본 날짜 수정 계약, 지원 범위 및 독립 대조 자료는 [한국 음력 입력](../docs/web-lunar-calendar.md)을 참고한다. 본인과 상대 입력 모두 지원하며, 기존 저장 정보는 양력을 기본으로 읽는다.
- 궁합 입력 구조는 `{"partner":{"birth_date":"1990-01-01","birth_time":"","timezone":"Asia/Seoul"}}`다. 가상 예시이며 상대 시간대는 내 시간대와 독립적이다. 간지·오행 응답도 파생 개인정보다.
- D-day는 ISO 날짜 `date`와 general/exam/meeting의 `scenario`를 받는다. 세션/저장 응답의 `reading_window`를 기준으로 날짜를 선택한다. 이 필드 없는 이전 응답에서는 D-day를 비활성화하고 기존 일일 풀이를 유지한다.

## 통합 성향과 출생 위치 — 기본 비활성

| 환경변수 | 정확히 `1`일 때 허용하는 기능 |
| --- | --- |
| `FORTUNE_WEB_INTEGRATED_ENABLED` | 통합 탭·결과 이미지·`GET /api/readings/integrated` |
| `FORTUNE_WEB_BIRTH_LOCATION_ENABLED` | 선택 출생 도시·위도·경도 입력·저장 |

설정은 앱 생성 시 읽고 서로 독립적이다. 빈 값·`0`·`false`는 활성화하지 않는다. Python 앱 설정 주입 시 각각 `INTEGRATED_ENABLED=True`, `BIRTH_LOCATION_ENABLED=True`를 명시한다. 켜면 해당 앱의 등록 사용자에게 제공되며 결제·유료 권한 검사가 아니다.

통합 비활성 시 세션 유무와 관계없이 API는 404이고 엔진을 호출하지 않는다. 비활성 화면 계측도 거절한다. 위치 비활성 시 위치 키를 포함한 저장은 빈 문자열·null도 거절한다. 기존 위치를 조회·일반 수정으로 자동 삭제하지는 않으며 명시적 정보 삭제는 위치와 세션 연결 기록까지 제거한다.

위치 수집을 켠 경우 도시명은 선택 입력 80자 이내, 좌표는 유한한 숫자 쌍(위도 -90~90, 경도 -180~180)이다. 도시에서 좌표를 추정하지 않는다. 수집 목적과 개인정보 안내를 정리한 뒤 제공해야 한다. 시간대는 한국·일본·미국 동부/서부·영국의 한국어 이름을 IANA 식별자로 정규화하고 그 외 지역은 IANA 직접 입력을 유지한다.

통합 성향은 사주·자미두수·서양·베딕의 출생 성향을 규칙으로 연결하고 문장별 계산 근거를 제공한다. 계산 불가·부분 계산·실제 사용 여부를 구분하고 기간별 예측이나 적중률을 만들지 않는다. 파생 자료를 익명 정보라고 부르지 않는다. 외부 모델 호출은 없다.

선택 환경은 `web/requirements-integrated.txt`다. 서양·베딕 차트는 Skyfield와 JPL DE440s를 공유하고, 베딕 차트에는 내장 Lahiri (Chitra Paksha) 보정과 평균 달 교점을 적용한다. 코드 공개, 기능의 공개 서비스 활성화, 실제 판매를 별도 결정으로 다룬다. [의존성 범위](../docs/PUBLIC_SETUP.md)를 먼저 확인한다.

로컬 임시 미리보기에서 선택 기능을 시험하는 예시다. 운영 활성화 지시가 아니다.

```bash
FORTUNE_WEB_INTEGRATED_ENABLED=1 FORTUNE_WEB_BIRTH_LOCATION_ENABLED=1 \
  .venv/bin/python -B web/preview.py --port 8767
```

## 검증과 정적 자료

[개발 환경 설치](../docs/PUBLIC_SETUP.md) 후 공개 후보본에 남아 있는 테스트만 실행한다. 비공개 운영 자료·개인 기준 연구 fixture·그에 의존하는 회귀 테스트는 이 후보본에서 제외했다. 원본의 전체 회귀 범위와 동일하다고 주장하지 않는다.

기본 HTTP·계측·궁합/D-day 검증 예시:

```bash
.venv/bin/python scripts/run_fortune_tests.py tests/test_fortune_oracle_web.py \
  tests/test_fortune_oracle_web_metrics.py tests/test_fortune_oracle_web_situations.py
```

브라우저 검사는 실행 중인 로컬 임시 preview와 가상 프로필만 사용한다. Playwright/Chromium이 필요하다. 기본·공유·샘플·관심·기능 스위치·통합 검사 스크립트가 `scripts/check_fortune_web_*browser.py`에 있다. 각 스크립트의 `--help`로 인자를 확인하고 `--output`은 소스 밖의 임시 산출물 디렉터리로 지정한다. 기능 스위치 기본 검사는 비활성 preview, 통합 검사는 위 선택적 preview에 연결한다.

등록·재방문·삭제 격리, 응답 유실·늦은 응답, PNG 형식·한글 표시와 계측 입력 경계를 검증한다. 네이티브 공유·클립보드는 대역이므로 실제 모바일 앱 게시나 공개 배포까지 검증했다는 뜻은 아니다.

웹 글꼴은 Noto Sans CJK KR의 OFL 고지를 함께 배포한다. `scripts/build_fortune_web_font.py` 재생성에는 fonttools·brotli가 필요하다. 공통 OG 이미지 재생성은 `scripts/build_fortune_web_og_image.py`와 Playwright를 사용한다. 제3자 고지·출처를 유지한다. 프로젝트 자체 자료에는 루트 [LICENSE](../LICENSE)가 적용된다.

## 개인정보 처리방침과 운영자 정보

공개 페이지 `/privacy`, `/privacy/`는 세션이나 이용 계측 없이 표시합니다.
`FORTUNE_WEB_PUBLIC_ORIGIN`을 설정하면 시작 시 아래 환경변수 6개에 모두 유효한 값이 필요합니다. 누락되거나 공백뿐인 값이 있거나 시행일이 유효하지 않으면 앱 시작이 실패합니다. 공개 origin을 설정하지 않은 환경에서는 빈 값을 “미기재 — 운영 전 입력 예정”으로 표시합니다. 입력값은 HTML에서 이스케이프합니다.

- `FORTUNE_WEB_OPERATOR_NAME`: 운영자 이름
- `FORTUNE_WEB_OPERATOR_BUSINESS_INFO`: 상호·대표자·사업자등록번호·주소 (하나의 자유 형식 문자열)
- `FORTUNE_WEB_PRIVACY_OFFICER`: 개인정보 보호책임자
- `FORTUNE_WEB_PRIVACY_CONTACT`: 권리 요청·문의 연락처
- `FORTUNE_WEB_HOSTING_INFO`: 호스팅·CDN 업체와 서버 국가
- `FORTUNE_WEB_PRIVACY_EFFECTIVE_DATE`: 시행일 (실제 날짜인 YYYY-MM-DD만 허용)

공개 전 법률 검토와 운영 정보 입력, 구제 기관 연락처 재확인이 필요합니다.
판매 전 환불 조건과 구매 복구 설계, 런타임 라이선스는 [판매 전 신뢰 정책](../docs/TRUST_AND_REFUND_POLICY.md)에서 확인합니다.
