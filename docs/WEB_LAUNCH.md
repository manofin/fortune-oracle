# 모바일 웹 공개 출시 절차

무료 모바일 웹을 공개 HTTPS 주소로 여는 순서다. 결제는 PG 계약 전까지 비활성이며 이 절차에 포함하지 않는다([판매 전 신뢰 정책](TRUST_AND_REFUND_POLICY.md)). 각 단계는 운영자가 직접 실행한다. 이 문서는 서버 설치·DNS 변경·서비스 시작을 수행했다는 뜻이 아니다.

## 0. 출시 전에 정할 것

| 항목 | 내용 | 확인 |
| --- | --- | --- |
| 서버 | Linux(Ubuntu 24.04 등) 1대. Python/Node subprocess가 필요하므로 Worker 전용·서버리스 호스팅은 쓸 수 없다. 계산 동시 실행은 최대 4개이므로 작은 VPS로 시작할 수 있다. | 서버 국가를 `HARUJIDO_WEB_HOSTING_INFO`에 적는다. |
| 도메인 | 공개 origin 하나(예: `https://harujido.example.com`). 경로·포트 없이 정확한 origin만 허용한다. | DNS A/AAAA 레코드가 서버를 가리킨다. |
| 운영자 정보 6개 (+ 선택 2개) | 필수: `HARUJIDO_WEB_OPERATOR_NAME`, `_OPERATOR_BUSINESS_INFO`, `_PRIVACY_OFFICER`, `_PRIVACY_CONTACT`, `_HOSTING_INFO`, `_PRIVACY_EFFECTIVE_DATE` / 선택(PG 심사·판매 대비): `_MAIL_ORDER_NUMBER`, `_SUPPORT_PHONE` | 공개 origin을 설정하면 필수 6개 중 하나라도 비어 있거나 선택 항목에 자리표시자·제어문자가 있을 때 앱이 시작되지 않는다([설명](../web/README.md#개인정보-처리방침과-운영자-정보)). |
| 법률 검토 | 처리방침·약관 문구, 권익침해 구제 기관 연락처 | 이슈 #21 체크리스트 |

## 1. 서버 준비

```bash
sudo apt-get update && sudo apt-get install --yes git caddy
# Python 3.14과 Node.js 22를 배포판 또는 공식 배포본으로 설치한다.
sudo useradd --create-home harujido      # 서비스 전용 계정, 비밀번호 로그인 없음
sudo loginctl enable-linger harujido     # 로그아웃 후에도 user 서비스 유지
```

방화벽은 22(관리), 80, 443만 연다. Gunicorn 포트 8766은 외부에 열지 않는다.

## 2. 소스와 의존성

2~4단계는 `sudo -iu harujido`으로 들어간 셸에서 실행한다. 소스 밖의 runtime 디렉터리를 쓰며, 아래 `RUNTIME`은 예시다.

```bash
RUNTIME=/home/harujido/.local/state/harujido
git clone https://github.com/manofin/fortune-oracle "$RUNTIME/current"
python3.14 -m venv "$RUNTIME/venv"
"$RUNTIME/venv/bin/python" -m pip install -r "$RUNTIME/current/web/requirements.txt"
npm ci --prefix "$RUNTIME/current/plugins/hermes_ext/harujido/scripts" --ignore-scripts
```

배포한 커밋을 `git -C "$RUNTIME/current" rev-parse --short HEAD`로 확인해 `HARUJIDO_WEB_VERSION`에 쓴다.

## 3. 비공개 runtime.env

[생성 예시](PUBLIC_SETUP.md#비공개-runtimeenv)로 `runtime.env`를 만든 뒤, 로컬 편집기로 다음을 채운다. 비밀값을 화면·셸 기록·로그에 남기지 않는다.

- `HARUJIDO_WEB_PUBLIC_ORIGIN`: 실제 HTTPS origin
- `HARUJIDO_WEB_VERSION`: 위에서 확인한 커밋
- 운영자 정보 6개 (PG 심사·판매 대비 시 `HARUJIDO_WEB_MAIL_ORDER_NUMBER`, `HARUJIDO_WEB_SUPPORT_PHONE` 추가)

Caddy 한 대가 루프백(`127.0.0.1:8766`)의 앱으로 요청을 전달할 때는 서비스 시작 전에 비공개 `runtime.env`에 `HARUJIDO_WEB_TRUSTED_PROXY_HOPS=1`을 설정한다. 기본값(빈 값 또는 `0`)은 직접 연결 주소를 사용한다. 이 설정은 앱의 요청 제한에만 `X-Forwarded-For`를 읽으며 IPv6 주소는 `/64` 단위로 묶는다. 앱의 `PUBLIC_ORIGIN`·`TRUSTED_HOSTS`·`Origin` 검사와 기존 WSGI/Gunicorn의 스킴 처리는 그대로 적용된다. 요청 제한은 앱에서 적용하며 Caddy rate-limit 플러그인은 사용하지 않는다. 설정을 나중에 바꾸면 `systemctl --user restart harujido-web.service`로 재시작한다.

파일 권한은 `0600`, 디렉터리는 `0700`이다.

## 4. 서비스 등록

Gunicorn은 **워커 1개(`--workers 1`)**로 유지한다. 첫 쓰기 전 세션 해시와 만료 시각은 최대 4,096건까지 프로세스 메모리에만 있다. 워커가 다르면 첫 쓰기에서 세션을 확인할 수 없다. 재시작이나 한도 초과로 미저장 세션이 사라지면 새로고침이 필요할 수 있다. 기존 DB 세션은 유지된다.

템플릿의 자리표시자를 바꿔 user unit으로 설치한다.

```bash
export XDG_RUNTIME_DIR="/run/user/$(id -u)"   # sudo -iu 셸에서 systemctl --user 연결용
NODE_DIR="$(dirname "$(command -v node)")"
mkdir -p ~/.config/systemd/user
sed -e "s#@RUNTIME@#$RUNTIME#g" -e "s#@NODE_DIR@#$NODE_DIR#g" \
  "$RUNTIME/current/web/deploy/harujido-web.service" \
  > ~/.config/systemd/user/harujido-web.service
systemctl --user daemon-reload
systemctl --user enable --now harujido-web.service
```

`systemctl --user status harujido-web`에서 실행 중인지, 시작 실패라면 운영자 정보 누락 오류인지 확인한다.

## 5. HTTPS 앞단

[`web/deploy/Caddyfile.example`](../web/deploy/Caddyfile.example)의 호스트를 실제 도메인으로 바꿔 `/etc/caddy/Caddyfile`에 둔다.

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Caddy가 인증서를 자동 발급·갱신한다. 예시에는 접근 로그가 없다. 로그를 켜려면 처리방침의 로그 항목과 30일 삭제 기준을 먼저 맞춘다.

## 6. 공개 직후 확인

다섯 체계를 점검하려면 서버에 [통합 풀이 의존성과 DE440s](../docs/PUBLIC_SETUP.md)를 준비하고 `HARUJIDO_WEB_INTEGRATED_ENABLED=1`, `HARUJIDO_WEB_BIRTH_LOCATION_ENABLED=1`을 설정해야 한다. 점검에 쓰는 `COMMIT`은 배포한 `HARUJIDO_WEB_VERSION`과 정확히 일치해야 한다.

```bash
ORIGIN=https://harujido.example.com
cd "$RUNTIME/current"
COMMIT=$(git rev-parse --short HEAD)
python3 scripts/smoke_harujido_web_deploy.py --base-url "$ORIGIN" --expected-version "$COMMIT"
curl -sS -o /dev/null -w '%{http_code}\n' "$ORIGIN/"                         # 200
curl -sS -I "$ORIGIN/" | grep -i 'strict-transport-security'                 # HSTS 있음
curl -sS "$ORIGIN/assets/manifest.webmanifest" | head -c 80                  # 매니페스트
curl -sS "$ORIGIN/privacy" | grep -c '미기재'                                # 0
```

스크립트는 가상 성인 프로필로 다섯 체계가 모두 통합 풀이에 쓰였는지, 오늘 풀이와 명식이 계산되는지 확인한다. 점검에 실패해도 프로필 삭제를 시도한다. 삭제까지 모두 성공해야 종료 코드 0을 반환한다. 질문 시각용 `/api/qimen`은 기본적으로 404를 기대한다. 이 API도 공개한 경우에만 `--expect-qimen`을 붙인다.

마지막으로 운영 홈의 글자가 모두 기본 글꼴(`pretendard-core.woff2`)에 있는지 대조한다. 하단 사업자 정보는 서버 설정에만 있어 저장소의 검사로는 알 수 없고, 빠진 글자가 하나라도 있으면 처음 온 방문자가 120~150KB짜리 글꼴을 더 받는다. 빠진 글자가 나오면 그 글자가 든 일반 낱말을 `scripts/build_harujido_web_font.py`의 `ADDRESS_WORDS`에 더하고 글꼴을 다시 만든다. 실제 상호나 주소는 저장소에 적지 않는다. 사업자 정보를 바꾼 뒤에도 다시 점검한다.

휴대폰에서 직접 확인한다.

1. Android Chrome: 메뉴의 **홈 화면에 추가** 또는 **앱 설치**가 보이고, 설치 후 어두운 바탕(`#141B1E`)에 오방색 나침반이 있는 아이콘으로 주소창 없이 열린다.
2. iOS Safari: 공유 → **홈 화면에 추가** 후 흰 바탕의 오방색 나침반 단순판과 같은 앱 이름이 표시된다.
3. 가상 성인 프로필을 등록하고 오늘·내일 풀이, 공유 카드, 정보 삭제가 동작한다.
4. 필수 운영자 정보 6개만 설정한 경우 `/privacy`에 운영자 정보 6개가 표시된다. 여기에 `HARUJIDO_WEB_MAIL_ORDER_NUMBER`를 추가하면 `/terms#business`와 전 페이지 하단에 사업자 정보가 표시되고, `HARUJIDO_WEB_SUPPORT_PHONE`까지 채우면 `/terms#business` 배지가 `운영 기준`으로 전환된다.

### 신년 미리보기 배포 기록

`/2027` 미리보기의 첫 쪽을 12개월 흐름에서 주요 시기로 바꿀 때 **실제 서비스 전환 시각(KST)과 전후 배포 SHA**를 운영 배포 기록과 해당 PR에 남긴다. 위 점검에서 `/healthz`의 버전이 일치하면 아래 명령으로 미리보기를 열지 않고 첫 쪽을 확인한다. 출력은 확인 시각이므로 나중에 재실행한 날짜나 PR 병합일로 전환일을 대신하지 않는다.

```bash
page=$(curl -fsS "$ORIGIN/2027") &&
  grep -qF 'id="pick-11" name="preview-page" checked' <<<"$page" &&
  grep -qF '11쪽 <span>주요 시기</span>' <<<"$page" &&
  printf '%s  %s  /2027  주요 시기 우선 확인\n' "$(TZ=Asia/Seoul date -Iseconds)" "$COMMIT"
```

전환일과 원복 등으로 버전이 섞인 날을 제외하고 전후 각각 온전한 한국 날짜로 [클릭 시험 보고](../web/README.md#클릭-시험-보고)를 실행한다. `new_year_2027_v1`의 열람 수와 관심 수, 관심/열람 비율을 비교한다. 열람은 브라우저 세션당 하루 한 번이며 쪽별 조회는 세지 않는다. 리포트 구성과 안내 문구도 함께 바뀌므로 결과를 첫 쪽만의 효과로 해석하지 않는다.

### 별자리 페이지 공개

`runtime.env`에 `HARUJIDO_WEB_STARS_ENABLED=1`을 넣고 `systemctl --user restart harujido-web`으로 다시 시작한다. 값을 지우고 다시 시작하면 비공개로 돌아간다. 처리방침에 별자리 페이지 항목이 함께 나타나므로 `HARUJIDO_WEB_PRIVACY_EFFECTIVE_DATE`도 확인한다. `/stars` 확인도 페이지 조회에 포함된다.

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$ORIGIN/stars"      # 공개 200, 비공개 404
curl -sS "$ORIGIN/sitemap.xml" | grep -c "$ORIGIN/stars<"      # 공개 1, 비공개 0
curl -sS "$ORIGIN/" | grep -c 'href="/stars"'                  # 공개 1, 비공개 0
```

## 7. 운영 중

[익명 페이지 조회와 방문 집계](../web/README.md#익명-페이지-조회와-방문-집계)를 구분한다. `/2027` 배포 점검용 GET도 페이지 조회에 포함된다. 알려진 검색 로봇·링크 미리보기 제외 변경(코드 반영일 `2026-12-29` KST)을 배포할 때는 실제 배포 날짜(KST)와 전후 배포 SHA를 운영 배포 기록에 남기고, 배포일 당일을 비교 구간에서 제외한다. [신년 페이지 조회 대비 관심 비율](../web/README.md#신년-페이지-조회-대비-관심-비율)은 변경 후 온전한 한국 날짜로 계산한다. 기존 DB 스키마와 `user_version=2`는 유지된다. 앱을 원복해도 새 집계 행은 남는다. 해당 행이 들어 있는 백업은 `anonymous_page_view`를 인식하는 버전의 집계 복원 도구로 복구한다.

모바일의 기본 배치는 근거가 초대보다 먼저 나오는 한 가지 순서다. 360×740과 390×844의 오늘 풀이에서 초대 버튼이 하단 메뉴 위에 온전히 보이는지 확인한다. 집계는 [오늘 풀이의 근거 펼침과 초대 생성](../web/README.md#오늘-풀이의-근거-펼침과-초대-생성)을 따른다.

실제 iPhone Safari에서 `오늘 · 내 성향 · 궁합 · 더보기`와 더보기 하단 시트가 `safe-area-inset-bottom`만큼 홈 표시줄 위에 놓이는지 확인한다. 입력에 초점을 맞추고 가상 키보드를 열었을 때 하단 메뉴가 숨고, 입력을 마치면 돌아오는지 확인한다. 내 성향 마지막 장의 `#read-cta`는 본문에서 넘기기 버튼 다음에 보인다.

- 업데이트: `git -C "$RUNTIME/current" pull`, 의존성이 바뀌었으면 2단계 반복, `HARUJIDO_WEB_VERSION` 갱신 후 `systemctl --user restart harujido-web`.
- 백업: [백업·복구 도구](WEB_RECOVERY.md)로 공개키로 암호화한 사본을 만들고 30일 안에 폐기한다.
- 이용 합계: [web/README.md](../web/README.md)의 읽기 전용 명령으로 확인한다.
