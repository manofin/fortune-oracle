# 공개 후보본 설치와 검증

이 안내는 개발자가 별도 환경에서 소스를 복원하는 절차다. 특정 운영 호스트, 현재 배포, 사용자 데이터나 비밀 설정을 전제로 하지 않는다. 명령은 저장소 루트에서 실행한다.

## 기본 웹 환경

Linux/Unix 환경에서 Python 3.14, Node.js 22와 npm을 준비한다. 파일 잠금에 `fcntl`을 사용하므로 Windows는 WSL 등 Linux 환경이 필요하다. 기본 웹은 Flask/Gunicorn과 Node 계산 브리지를 사용한다. Hermes gateway 전체 설치, Telegram 계정, 외부 모델은 기본 웹 미리보기에 필요하지 않다. 이전 Hermes/Telegram 플러그인 어댑터는 제거했고, 계산 엔진(`plugins/hermes_ext/harujido/`)만 웹이 사용합니다.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r web/requirements.txt
npm ci --prefix plugins/hermes_ext/harujido/scripts --ignore-scripts
.venv/bin/python web/preview.py
```

미리보기는 `127.0.0.1:8765`에만 바인딩하고 임시 DB와 매번 새 비밀키를 만든다. 종료 시 임시 DB를 지운다. 등록 시험에는 가상 성인 프로필만 사용한다. 운영 DB나 기존 Telegram store를 연결하지 않는다. 다른 포트는 `--port`로 지정할 수 있다.

Python 의존성과 Node 의존성은 별개다. Python 설치만으로 `lunar-javascript`와 `iztro`가 설치되지 않으므로 위 `npm ci --prefix plugins/hermes_ext/harujido/scripts`를 생략하지 않는다. 잠금 파일을 임의로 재생성하거나 `node_modules`를 저장소에 복사하지 않는다.

## 개발 검증

기본 회귀 검사는 Python 3.14와 Node.js 22를 기준으로 한다. 새 venv에 고정된 테스트 의존성을 설치하고, 위의 `npm ci`도 실행한다. 음성 계약 검사는 로컬에서 만든 합성 음원을 `ffmpeg`/`ffprobe`로 확인하므로 두 도구도 필요하다. Ubuntu/Debian에서는 `sudo apt-get install ffmpeg`로 설치할 수 있다. 실제 음성 합성 서비스나 계정은 사용하지 않는다.

```bash
.venv/bin/python -m pip install -r web/requirements-test.txt
.venv/bin/python -B scripts/run_harujido_tests.py --profile core
.venv/bin/python -B scripts/run_harujido_tests.py --profile guard
```

`core`의 백업·복구 테스트에는 OpenSSL 3 이상이 필요하다. macOS에서는 `brew install openssl@3`로 설치하고 `export PATH="$(brew --prefix openssl@3)/bin:$PATH"`를 실행한다. `openssl version`으로 사용 중인 버전을 확인한다.

`core`는 웹 HTTP·세션·삭제·공유·보안 경계와 실제 Node 계산, 엔진·렌더링 계약을 검사한다. Skyfield와 DE440s가 필요한 테스트는 `astronomy`와 `sweep`에서 실행한다. 해당 모듈의 의존성 누락·개인정보·부분 계산 검사들은 계속 core에서 실행된다. 분리 목록의 테스트가 삭제되거나 이름이 바뀌면 collection을 실패시켜 목록 수정을 요구한다. 요구 패키지나 잠금 파일과 일치하는 Node 브리지가 없으면 설치 명령과 함께 중단한다. 테스트용 Python 의존성은 전이 의존성까지 고정하며, Node 설치에서는 패키지 lifecycle script를 실행하지 않는다.

`guard`는 공개 파일·비밀값 검사기의 가상 저장소 회귀를 따로 실행한다. 어떤 프로필도 skip을 허용하지 않으며 skip이 하나라도 있으면 프로필 명령이 실패한다. 각 프로필은 선택·제외 수와 skip 사유를 출력한다. CI의 [Core and guard tests](../.github/workflows/core-tests.yml)는 push/PR마다 Python 3.14 core·guard와 별도 Python 3.14 astronomy job을 실행한다.

일부 파일만 확인할 때는 기존 명령을 쓸 수 있다. 명시적 파일 선택에는 프로필의 분리 목록을 적용하지 않으므로 선택적 실제 계산 assertion도 그대로 실행되어 준비가 안 된 환경에서는 실패할 수 있다.

```bash
.venv/bin/python -B scripts/run_harujido_tests.py tests/test_harujido_web.py \
  tests/test_harujido_web_metrics.py tests/test_harujido_web_situations.py
```

runner는 임시 `HERMES_HOME`과 store를 만들고 종료 시 지운다. 상속된 하루지도 사용자·세션·API 비밀값·pytest 외부 플러그인 설정을 제거하고 checkout의 코드만 import한다. pytest 프로세스의 Python 소켓 연결과 runtime TTS를 차단하며, 코드가 연결 예외를 잡더라도 연결 시도 자체가 있으면 실패한다. 프로세스 재시작 회귀는 별도 자식 프로세스에서만 임시 `127.0.0.1` 서버에 연결한다. 이 HTTP 클라이언트는 고정 API 경로만 허용하고 리디렉션을 거부하므로, 실행 환경에 loopback 소켓 권한이 필요하다. 테스트에는 운영 비밀값이나 실사용자 자료를 준비하지 않는다. matplotlib/Pillow는 PNG 회귀용이며 기본 웹 의존성이 아니다.

브라우저 검사는 별도 추가 항목이다. Playwright/Chromium을 설치한 뒤 별도 터미널에서 실행 중인 로컬 임시 미리보기에만 연결한다.

```bash
.venv/bin/python -m pip install -r web/requirements-dev.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/check_harujido_web_browser.py --output /tmp/harujido-web-browser
```

기본 브라우저는 Chromium이다. 홈·상품 샘플·공유·성장 경로 검사 스크립트에는 `--browser chromium|firefox|webkit`을 지정할 수 있다. 추가 엔진은 `.venv/bin/python -m playwright install firefox webkit`으로 준비하고, 호스트의 브라우저 실행 의존성도 충족해야 한다. 각 실행은 별도 출력 디렉터리를 사용하며, 실제 운영 주소가 아닌 `local-preview` 버전의 loopback 미리보기에만 연결한다. 결과에는 실제 엔진 버전을 기록한다. Linux WebKit의 휴대폰 화면 검사는 실제 iPhone Safari 검증이 아니며, Firefox는 화면 크기·터치만 모사한다. OS 공유와 클립보드는 자동 검사에서 제어한 대역을 사용한다.

여러 탭의 공유 쿠키와 응답 지연은 다음 검사로 확인한다. 같은 브라우저의 다른 탭에서 삭제·변경했을 때 기존 풀이와 PNG가 사라지는지, 늦은 응답이 이를 되살리지 않는지, 응답을 잃은 관심 기록을 다시 시도할 수 있는지 검사한다. 실제 뒤로 가기와 합성 `persisted` 이벤트 검사는 결과에서 구분한다.

```bash
.venv/bin/python scripts/check_harujido_web_multitab_browser.py \
  --url http://127.0.0.1:8765 --browser chromium --output /tmp/harujido-web-multitab
```

이 절차의 안내가 모든 테스트를 실행했다는 증거는 아니며, 테스트 결과는 실행한 환경에서 확인한다.

## 선택적 계산과 라이선스 경계

기본 웹과 선택적 통합 계산 환경을 구분한다. 통합 기능과 출생 위치 수집은 기본 비활성이다. 기존 선택적 runtime 의존성 선언은 `web/requirements-integrated.txt`이며 기본 core 환경에는 설치하지 않는다. 아래 astronomy 회귀용 venv는 별도의 테스트 환경이며 공개 기능 활성화나 runtime 선언 변경을 뜻하지 않는다.

서양·베딕 차트는 `ephemeris-requirements.txt`의 Skyfield와 별도로 준비하는 JPL DE440s를 공유한다. `vedic-requirements.txt`도 같은 의존성 선언을 사용한다. 베딕 계산은 Lahiri (Chitra Paksha) 기준으로 세차와 장동을 반영하고 평균 달 교점을 산출한다. 위치가 주어지고 위도의 절댓값이 89.99° 미만이면 상승점을 계산하고 하우스 기준을 홀사인으로 표시한다.

회귀용 [requirements-astronomy-test.txt](../web/requirements-astronomy-test.txt)는 같은 천체 계산 버전을 사용한다. Node 브리지는 위의 `npm ci --ignore-scripts`로 준비한다.

다음 절차에서 천체력 파일은 checkout 밖에 저장한다. provisioning 명령은 NASA 공개 파일만 명시적으로 내려받고 **32,726,016 bytes**와 SHA-256 `c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2`를 검증한다. 기존 파일은 hash가 맞으면 그대로 쓰고 다르면 덮어쓰지 않는다. 테스트 명령은 네트워크를 사용하지 않으며, `--ephemeris`의 로컬 파일과 Skyfield가 없거나 손상됐으면 pytest 실행 전에 준비 오류로 중단한다. 상속된 `HARUJIDO_EPHEMERIS_PATH`는 신뢰하지 않는다.

```bash
python3.14 -m venv .venv-astronomy
.venv-astronomy/bin/python -m pip install --only-binary=:all: -r web/requirements-astronomy-test.txt
HARUJIDO_TEST_EPHEMERIS_DIR="$(mktemp -d /tmp/harujido-ephemeris.XXXXXX)"
PYTHONPATH=plugins .venv-astronomy/bin/python -m hermes_ext.harujido.ephemeris_setup \
  --output "$HARUJIDO_TEST_EPHEMERIS_DIR/de440s.bsp"
.venv-astronomy/bin/python -B scripts/run_harujido_tests.py --profile astronomy \
  --ephemeris "$HARUJIDO_TEST_EPHEMERIS_DIR/de440s.bsp"
.venv-astronomy/bin/python -B scripts/run_harujido_tests.py --profile sweep \
  --ephemeris "$HARUJIDO_TEST_EPHEMERIS_DIR/de440s.bsp"
```

`astronomy`는 목록에 든 모듈만 수집해 NASA 기준 경도·하우스·시간대, 베딕 항성황도, 실제 통합 풀이의 계산 출처를 검증한다. 24절기는 2024–2027년의 96개 경계 시각에서 겉보기 태양 황경을 확인하고 UTC+8 기준 `lunar-javascript`의 절입 시각과 초 단위로 비교한다. 의존성 부족을 skip이나 성공 결과로 바꾸지 않는다. 공개 NASA fixture의 두 시점·다섯 천체 비교는 최대 경도 잔차 약 `0.0000151°`로 기존 허용치 `0.001°` 안에 들었다. 이는 계산 구현의 회귀 근거이며 운세 해석의 예측 정확도를 검증하지 않는다. 테스트가 끝나면 위 명령이 만든 임시 천체력 디렉터리만 삭제할 수 있다.

통합 리포트의 빠른 경계 사례(명궁 공궁, 오행 동률, 미상 시각, 야자시, 절입일)는 `core`와 `astronomy`에서 모두 실행한다. `sweep`은 12개 시진과 10개 연간을 포함하는 가상 출생 자료로 실제 다섯 엔진을 실행한다. 각 리포트의 네 주제에서 체계별 근거 연결, 카드·문장 중복, 문체를 검사한다. CI는 계산 엔진·어댑터·풀이·검사 코드가 바뀌었을 때 기존 astronomy 환경에서 이 검사를 추가로 실행한다. 문서나 CSS만 수정하면 건너뛴다.

기문둔갑은 저장소에 포함된 순수 Python 엔진 `qimen-chaibu-v1`으로 질문 시각(Asia/Seoul)의 `拆補` 판을 계산한다. 절기는 위에서 준비한 Skyfield와 DE440s 천체력을 사용하므로 별도의 기문 패키지를 설치할 필요가 없다. 천체력을 사용할 수 없으면 계산 실패를 반환한다. `置閏`을 요청하면 미지원으로 응답한다. `astronomy` 테스트는 실제 DE440s로 질문 시각의 판과 한국어 풀이를 함께 검증한다.

프로젝트 자체 자료에는 루트 [LICENSE](../LICENSE)가 적용된다. Node 패키지, 글꼴 등 제3자 자료의 고지와 라이선스도 각각 유지해야 한다.

## 비공개 runtime.env

`.env.example`은 값이 없는 참고 목록이며 앱이 자동으로 읽지 않는다. 실제 비밀값은 **소스 트리 밖의 `runtime.env`**에 두고 소유자만 읽도록 한다. DB·백업·로그도 소스 밖에 보관한다. 테스트에는 운영 비밀값이나 실사용자 자료를 복사하지 않는다.

Caddy 한 대가 루프백(`127.0.0.1:8766`)의 앱으로 요청을 전달할 때는 서비스 시작 전에 비공개 `runtime.env`에 `HARUJIDO_WEB_TRUSTED_PROXY_HOPS=1`을 설정한다. 기본값(빈 값 또는 `0`)은 직접 연결 주소를 사용한다. 이 설정은 앱의 요청 제한에만 `X-Forwarded-For`를 읽으며 IPv6 주소는 `/64` 단위로 묶는다. 앱의 `PUBLIC_ORIGIN`·`TRUSTED_HOSTS`·`Origin` 검사와 기존 WSGI/Gunicorn의 스킴 처리는 그대로 적용된다. 요청 제한은 앱에서 적용하며 Caddy rate-limit 플러그인은 사용하지 않는다.

다음 예시는 새 파일에만 쓰며 비밀값을 화면에 출력하거나 CLI 인자로 전달하지 않는다. 기존 파일이 있으면 중단하므로 덮어쓰지 않는다. 예시 origin은 실제 운영 origin으로 교체하기 전에는 서비스용으로 사용할 수 없다.

```bash
python3.14 - <<'PYENV'
import json
import os
from pathlib import Path
import secrets

runtime = Path.home() / ".local/state/harujido"
runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
runtime.chmod(0o700)
(runtime / "data").mkdir(exist_ok=True, mode=0o700)
values = {
    "HARUJIDO_WEB_SECRET": secrets.token_hex(32),
    "HARUJIDO_WEB_STORE": str(runtime / "data/web.sqlite3"),
    "HARUJIDO_WEB_VERSION": "local-unpublished",
    "HARUJIDO_WEB_PUBLIC_ORIGIN": "https://example.invalid",
    "HARUJIDO_WEB_TRUSTED_PROXY_HOPS": "",  # Set to "1" for a single loopback Caddy proxy.
}
fd = os.open(runtime / "runtime.env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as stream:
    for key, value in values.items():
        stream.write(f"{key}={json.dumps(value)}\n")
PYENV
```

파일은 화면·셸 기록·로그를 공유하지 않는 로컬 편집기로 관리한다. `cat`, 환경 덤프, `set -x`, 비밀값을 포함한 실행 인자, 저장소에 복사한 `.env`는 사용하지 않는다. 서비스 관리자가 `EnvironmentFile`로 파일을 읽게 하고, 앱에는 환경변수로 전달한다. 미리보기는 위 운영 설정이 필요 없다.

## 서비스 준비

1. 소스·venv·Node 의존성과 쓰기 가능한 DB 디렉터리를 분리한다.
2. `web/deploy/harujido-web.service`는 템플릿이다. `@RUNTIME@`과 `@NODE_DIR@`을 자신의 경로로 바꾸고 `EnvironmentFile`이 비공개 `runtime.env`를 가리키는지 확인한다. 쓰기 허용 경로도 실제 DB 위치에 맞춘다.
3. 비밀키는 32자 이상 무작위 값, store는 웹 전용 절대 경로, version은 배포한 소스 식별자로 지정한다. 실제 HTTPS origin은 경로·사용자정보 없는 정확한 origin이어야 한다. 서비스를 시작하기 전에 [운영자 정보 환경변수 6개](../web/README.md#개인정보-처리방침과-운영자-정보)를 `runtime.env`에 추가한다.
4. HTTPS reverse proxy 뒤에서 backend를 loopback에만 바인딩한다. 기본 쿠키는 Secure/HttpOnly/SameSite=Lax다. 단일 루프백 Caddy 구성이라면 위 프록시 홉 값을 시작 전에 설정한다. 시작 후 이 값을 변경하면 `systemctl --user restart harujido-web.service`로 재시작한다.
5. Gunicorn은 하나의 worker와 여러 threads 구성을 사용하며 `--preload`는 사용하지 않는다. 만료 정리 스레드가 앱 시작 후 실행되어야 한다. 접근 로그에는 개인정보가 남지 않도록 한다.

템플릿 설치·서비스 시작·방화벽·외부 노출은 이 문서 작성으로 수행되지 않는다. 개발용 미리보기를 공개 서버로 쓰지 않는다. Python/Node subprocess가 필요한 현재 서버는 Worker 전용 호스팅에 그대로 올릴 수 없다.

### 웹 배포 파일 준비와 용량 확인

다음 명령은 기본 웹 의존성을 설치한 Python으로 실행하며, 새 디렉터리에 `current/`와 `release-manifest.json`을 만든다. 기존 출력 경로는 거부하며 서비스 설치·교체는 수행하지 않는다. Git이 추적하는 웹·엔진 파일의 현재 내용을 복사하고, Node 의존성은 잠금 파일로 새로 설치한다. Python venv와 DE440s는 기존 템플릿처럼 `current/` 밖에서 준비한다. 완성된 배포본의 WSGI 진입점·실제 일일 풀이·차트 계산이 실패하면 새 출력 디렉터리를 지워 불완전한 결과를 남기지 않는다.

```bash
.venv/bin/python scripts/build_harujido_web_release.py \
  --output /tmp/harujido-web-release --revision REVIEWED_SOURCE_ID
```

기본 웹 배포판은 웹에서 사용하지 않는 서버 차트용 OTF 두 개와 Node 진입점에서 사용하지 않는 iztro 브라우저 번들·소스맵을 제외한다. 웹 WOFF2·글꼴 OFL·Node 라이선스와 계산 브리지는 보존한다. 플러그인의 월간·연간 PNG도 함께 사용하는 설치는 `--with-chart-fonts`를 지정해 두 OTF를 포함한다. 원본 저장소 파일은 바꾸지 않는다.

manifest는 같은 런타임 파일과 Node 설치를 기준으로 제외 전·기본 웹·서버 차트 글꼴 포함 배포판의 일반파일 바이트 합을 기록한다. 압축률이나 테스트·개발환경 제외분을 절감으로 세지 않는다. 공용 venv·천체력을 포함한 총량이 필요하면 `--shared-runtime /path/to/venv`와 `--shared-runtime /path/to/de440s.bsp`를 추가한다. 지정 경로는 읽기만 하며 세 비교값에 같은 용량을 더한다. 심볼릭 링크·파일시스템 할당량은 합산하지 않으므로 OS의 공유 Python/Node 실행 파일 용량은 별도다. 이 옵션을 생략한 결과는 `current/`의 크기이며 전체 설치 환경 크기를 뜻하지 않는다.

### Python 환경과 천문력까지 포함하는 Linux 이미지

서비스 호스트가 SquashFS를 읽기 전용으로 마운트할 수 있으면, 웹 배포본 전체와 통합 풀이용 Python 패키지, DE440s를 이미지 한 파일에서 직접 실행할 수 있다. 빌드 머신은 배포 호스트와 같은 OS·아키텍처·Python 설치 경로를 사용한다. 호스트에 필요한 Python·Node 실행 파일은 기존 설치와 같다.

앞 절에서 만든 `/tmp/harujido-web-release`와 검증한 DE440s의 위치를 사용한다. 플러그인 PNG용 한글 글꼴도 필요하면 앞 절의 빌드에 `--with-chart-fonts`를 지정한다. `.venv/bin/python`은 pip가 있는 빌드용 Python이다.

```bash
build_dir=$(mktemp -d)
dist_dir=$(mktemp -d)
release_dir=/tmp/harujido-web-release
mkdir "$build_dir/ephemeris"
cp "${HARUJIDO_EPHEMERIS_PATH:?검증한 DE440s 파일을 지정하세요}" "$build_dir/ephemeris/de440s.bsp"
python3.14 -m venv --without-pip "$build_dir/venv"
.venv/bin/python -m pip --python "$build_dir/venv/bin/python" install \
  --only-binary=:all: -r web/requirements-integrated.txt
mksquashfs "$release_dir/current" "$release_dir/release-manifest.json" \
  "$build_dir/venv" "$build_dir/ephemeris" "$dist_dir/harujido.sqfs" \
  -comp xz -b 1M -processors 2 -noappend
stat -c %s "$dist_dir/harujido.sqfs"
```

호스트에 `harujido.sqfs`를 전송하고 새 빈 디렉터리에 `snapfuse -o ro /path/to/harujido.sqfs /path/to/release`로 연결한다. 서비스 시작 전에 `@RUNTIME@/current`와 `@RUNTIME@/venv`가 각각 이 마운트의 `current`와 `venv`를 가리키게 하고 `HARUJIDO_EPHEMERIS_PATH`는 마운트 안의 `ephemeris/de440s.bsp`로 설정한다. 서비스의 `runtime.env`와 쓰기 가능한 DB 경로는 이미지 밖에 둔다. 템플릿은 해당 환경의 Python으로 `-m gunicorn`을 실행하므로 빌드 머신의 스크립트 경로에 의존하지 않는다. 호스트가 재시작될 때는 마운트를 먼저 준비하고, 배포 교체 시에는 이전 이미지를 쓰는 프로세스가 종료될 때까지 기존 마운트를 유지한다.

이미지 방식의 배포 용량은 `harujido.sqfs` 한 파일의 바이트 수다. 서비스 호스트에 원본을 별도로 복사하거나 압축을 풀 필요가 없다. 디렉터리 방식은 `current/`, 함께 배포하는 manifest, 실제 가상환경, DE440s의 일반 파일 바이트를 각각 한 번 더한다.

## 공개 후보본의 이력

기존 비공개 저장소의 새 브랜치로 공개하지 않는다. 허용 파일만 추린 폴더에서 **부모 커밋이 없는 새 저장소**를 시작하고, 기존 `.git`, 커밋·태그·remote를 옮기지 않는다. 실제 게시 전에는 권리자의 루트 라이선스 선택, 파일 목록·비밀값·개인정보·제3자 고지 검토가 필요하다. 이 후보본에는 운영 확인 보고서와 과거 사고 상세를 포함하지 않는다.
