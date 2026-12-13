# 모바일 웹 공개 출시 절차

무료 모바일 웹을 공개 HTTPS 주소로 여는 순서다. 결제는 PG 계약 전까지 비활성이며 이 절차에 포함하지 않는다([판매 전 신뢰 정책](TRUST_AND_REFUND_POLICY.md)). 각 단계는 운영자가 직접 실행한다. 이 문서는 서버 설치·DNS 변경·서비스 시작을 수행했다는 뜻이 아니다.

## 0. 출시 전에 정할 것

| 항목 | 내용 | 확인 |
| --- | --- | --- |
| 서버 | Linux(Ubuntu 24.04 등) 1대. Python/Node subprocess가 필요하므로 Worker 전용·서버리스 호스팅은 쓸 수 없다. 계산 동시 실행은 최대 4개이므로 작은 VPS로 시작할 수 있다. | 서버 국가를 `FORTUNE_WEB_HOSTING_INFO`에 적는다. |
| 도메인 | 공개 origin 하나(예: `https://fortune.example.com`). 경로·포트 없이 정확한 origin만 허용한다. | DNS A/AAAA 레코드가 서버를 가리킨다. |
| 운영자 정보 6개 | `FORTUNE_WEB_OPERATOR_NAME`, `_OPERATOR_BUSINESS_INFO`, `_PRIVACY_OFFICER`, `_PRIVACY_CONTACT`, `_HOSTING_INFO`, `_PRIVACY_EFFECTIVE_DATE` | 공개 origin을 설정하면 하나라도 비어 있을 때 앱이 시작되지 않는다([설명](../web/README.md#개인정보-처리방침과-운영자-정보)). |
| 법률 검토 | 처리방침·약관 문구, 권익침해 구제 기관 연락처 | 이슈 #21 체크리스트 |

## 1. 서버 준비

```bash
sudo apt-get update && sudo apt-get install --yes git caddy
# Python 3.14과 Node.js 22를 배포판 또는 공식 배포본으로 설치한다.
sudo useradd --create-home fortune      # 서비스 전용 계정, 비밀번호 로그인 없음
sudo loginctl enable-linger fortune     # 로그아웃 후에도 user 서비스 유지
```

방화벽은 22(관리), 80, 443만 연다. Gunicorn 포트 8766은 외부에 열지 않는다.

## 2. 소스와 의존성

2~4단계는 `sudo -iu fortune`으로 들어간 셸에서 실행한다. 소스 밖의 runtime 디렉터리를 쓰며, 아래 `RUNTIME`은 예시다.

```bash
RUNTIME=/home/fortune/.local/state/fortune-oracle
git clone https://github.com/manofin/fortune-oracle "$RUNTIME/current"
python3.14 -m venv "$RUNTIME/venv"
"$RUNTIME/venv/bin/python" -m pip install -r "$RUNTIME/current/web/requirements.txt"
npm ci --prefix "$RUNTIME/current/plugins/hermes_ext/fortune_oracle/scripts" --ignore-scripts
```

배포한 커밋을 `git -C "$RUNTIME/current" rev-parse --short HEAD`로 확인해 `FORTUNE_WEB_VERSION`에 쓴다.

## 3. 비공개 runtime.env

[생성 예시](PUBLIC_SETUP.md#비공개-runtimeenv)로 `runtime.env`를 만든 뒤, 로컬 편집기로 다음을 채운다. 비밀값을 화면·셸 기록·로그에 남기지 않는다.

- `FORTUNE_WEB_PUBLIC_ORIGIN`: 실제 HTTPS origin
- `FORTUNE_WEB_VERSION`: 위에서 확인한 커밋
- 운영자 정보 6개

파일 권한은 `0600`, 디렉터리는 `0700`이다.

## 4. 서비스 등록

템플릿의 자리표시자를 바꿔 user unit으로 설치한다.

```bash
export XDG_RUNTIME_DIR="/run/user/$(id -u)"   # sudo -iu 셸에서 systemctl --user 연결용
NODE_DIR="$(dirname "$(command -v node)")"
mkdir -p ~/.config/systemd/user
sed -e "s#@RUNTIME@#$RUNTIME#g" -e "s#@NODE_DIR@#$NODE_DIR#g" \
  "$RUNTIME/current/web/deploy/fortune-oracle-web.service" \
  > ~/.config/systemd/user/fortune-oracle-web.service
systemctl --user daemon-reload
systemctl --user enable --now fortune-oracle-web.service
```

`systemctl --user status fortune-oracle-web`에서 실행 중인지, 시작 실패라면 운영자 정보 누락 오류인지 확인한다.

## 5. HTTPS 앞단

[`web/deploy/Caddyfile.example`](../web/deploy/Caddyfile.example)의 호스트를 실제 도메인으로 바꿔 `/etc/caddy/Caddyfile`에 둔다.

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Caddy가 인증서를 자동 발급·갱신한다. 예시에는 접근 로그가 없다. 로그를 켜려면 처리방침의 로그 항목과 30일 삭제 기준을 먼저 맞춘다.

## 6. 공개 직후 확인

다섯 체계를 점검하려면 서버에 [통합 풀이 의존성과 DE440s](../docs/PUBLIC_SETUP.md)를 준비하고 `FORTUNE_WEB_INTEGRATED_ENABLED=1`, `FORTUNE_WEB_BIRTH_LOCATION_ENABLED=1`을 설정해야 한다. 점검에 쓰는 `COMMIT`은 배포한 `FORTUNE_WEB_VERSION`과 정확히 일치해야 한다.

```bash
ORIGIN=https://fortune.example.com
cd "$RUNTIME/current"
COMMIT=$(git rev-parse --short HEAD)
python3 scripts/smoke_fortune_web_deploy.py --base-url "$ORIGIN" --expected-version "$COMMIT"
curl -sS -o /dev/null -w '%{http_code}\n' "$ORIGIN/"                         # 200
curl -sS -I "$ORIGIN/" | grep -i 'strict-transport-security'                 # HSTS 있음
curl -sS "$ORIGIN/assets/manifest.webmanifest" | head -c 80                  # 매니페스트
curl -sS "$ORIGIN/privacy" | grep -c '미기재'                                # 0
```

스크립트는 가상 성인 프로필로 다섯 체계가 모두 통합 풀이에 쓰였는지, 오늘 풀이와 명식이 계산되는지 확인한다. 점검에 실패해도 프로필 삭제를 시도한다. 삭제까지 모두 성공해야 종료 코드 0을 반환한다. 질문 시각용 `/api/qimen`은 기본적으로 404를 기대한다. 이 API도 공개한 경우에만 `--expect-qimen`을 붙인다.

휴대폰에서 직접 확인한다.

1. Android Chrome: 메뉴의 **홈 화면에 추가** 또는 **앱 설치**가 보이고, 설치 후 `日` 아이콘으로 주소창 없이 열린다.
2. iOS Safari: 공유 → **홈 화면에 추가** 후 같은 아이콘과 이름으로 열린다.
3. 가상 성인 프로필을 등록하고 오늘·내일 풀이, 공유 카드, 정보 삭제가 동작한다.
4. `/privacy`, `/terms`에 운영자 정보가 표시된다.

## 7. 운영 중

공개 이관 후에는 `FORTUNE_WEB_TODAY_INVITE_FIRST`를 비워 두거나 `0`으로 두고 좁은 화면에서 근거가 먼저 보이는지 확인한다. 공개 후 첫 온전한 한국 날짜부터 **최소 7일과 좁은 화면의 오늘 풀이 누적 200세션을 모두 채울 때까지** #134를 유지한다. 7일째에 표본이 부족하면 시작일을 고정하고 하루씩 연장한다.

기준 구간을 확정한 뒤 #135로 전환한다. #135도 별도로 같은 두 조건을 채워야 근거 펼침률과 초대 생성률을 비교한다. 내부망 점검일과 배치가 섞인 전환일은 제외한다. [표본 계산과 연장 절차](../web/README.md#오늘-풀이의-근거-펼침과-초대-생성-비교)를 따른다.

- 업데이트: `git -C "$RUNTIME/current" pull`, 의존성이 바뀌었으면 2단계 반복, `FORTUNE_WEB_VERSION` 갱신 후 `systemctl --user restart fortune-oracle-web`.
- 백업: [백업·복구 도구](WEB_RECOVERY.md)로 비공개 사본을 만들고 30일 안에 폐기한다.
- 이용 합계: [web/README.md](../web/README.md)의 읽기 전용 명령으로 확인한다.
