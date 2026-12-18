# 웹 저장소 백업과 복구

이 절차는 운영자가 선택한 SQLite 파일을 다루는 수동 도구다. 자동 백업 일정이나 운영 배포를 설정하지 않는다. 먼저 폐기 가능한 가상 자료로 연습하고, 실제 운영 파일은 담당자가 경로·보관 기간·접근 권한을 확인한 뒤 사용한다.

## 서버 밖에서 키 쌍 만들기

백업과 암호화 복구에 OpenSSL 3 이상이 필요하다. macOS의 Mac Studio 등 서버와 분리된 장비에서는 `brew install openssl@3`로 설치하고 `export PATH="$(brew --prefix openssl@3)/bin:$PATH"`로 그 실행 파일을 선택한다. `openssl version`으로 확인한다. 아래 명령은 **서버 밖에서** 실행한다.

```bash
(
  set -euo pipefail
  umask 077
  KEY_DIR="/path/to/offline-keys/harujido-backup-key-$(date +%Y%m%d-%H%M%S)"
  mkdir -m 0700 "$KEY_DIR" && openssl req -x509 -newkey ec \
    -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
    -subj '/CN=Harujido backup recipient' -days 365 \
    -keyout "$KEY_DIR/backup-private.key" -out "$KEY_DIR/backup-recipient.crt"
)
```

먼저 `/path/to/offline-keys`를 서버 밖의 접근 제한 디렉터리로 준비한다. 같은 이름의 키 디렉터리가 이미 있으면 명령은 중단한다. 서버에는 공개 인증서 `backup-recipient.crt`만 복사하고, 암호 없이 생성된 `backup-private.key`는 서버 밖의 접근 제한 저장소에 둔다. 키를 교체할 때는 이전 공개키로 암호화한 마지막 스냅샷이 만료·폐기될 때까지(생성일부터 최대 30일) 이전 개인키도 오프라인에 보관한다. 인증서와 상위 디렉터리는 백업 실행 사용자 소유여야 하고 그룹과 다른 사용자의 쓰기 권한이 없어야 한다. 지원하는 수신 키는 EC P-256·P-384·P-521 또는 RSA 2048비트 이상이다.

## 백업 파일 만들기

기본 웹 Python 환경에서 저장소 루트의 명령을 실행한다. 아래 경로는 운영자가 바꿀 예시다. 원본은 백업 실행 사용자 소유의 `0600` 파일이어야 하며 원본과 출력 디렉터리는 `0700`으로 미리 준비한다. 원본, 인증서, 출력은 소스 checkout 밖에 둔다.

```bash
.venv/bin/python scripts/harujido_web_snapshot.py backup \
  --source /path/to/private-data/web.sqlite3 \
  --destination /path/to/private-snapshots/snapshot-new.cms \
  --recipient-cert /path/to/certificates/backup-recipient.crt
```

`backup`은 [SQLite Online Backup API](https://www.sqlite.org/backup.html)로 WAL에 커밋된 내용까지 복사하고 스키마와 무결성을 검사한다. 세션·프로필·궁합 초대 기록·집계 영수증·신년 리포트 의견이 담긴 전체 사본을 공개키로 암호화해 CMS AES-256-GCM DER 파일로 게시한다. 대응하는 개인키로 복호화한 SQLite 사본은 WAL 파일 없이 열 수 있다. 운영자는 사본 접근을 제한하고 생성일부터 최대 30일 안에 순환 폐기한다. 스냅샷 안의 개별 기록은 만료 처리하거나 삭제할 수 없다.

출력은 `0600`이다. 기존 출력과 출력 옆의 `-wal`·`-shm`·`-journal`, 심볼릭 링크가 있는 경로는 거부한다. SQLite와 OpenSSL의 기본 작업 예산은 10초이며 `--timeout`으로 최대 60초까지 지정한다. 파일시스템 동기화 호출에는 이 제한시간이 적용되지 않는다. 실패 시 경로나 OpenSSL 오류 원문을 출력하지 않는다. `publication_uncertain`이면 출력의 상태를 비공개로 확인한 뒤 재시도한다.

백업은 평문 SQLite 사본을 메모리에서 만들고 파이프로 OpenSSL에 전달한다. 암호화한 백업의 복구도 메모리로 복호화하고 인증에 성공한 뒤 집계 파일을 준비한다. 작업 중이나 게시 직전·직후에 강제 종료돼도 평문 원본·복호화 SQLite 파일은 스테이징에 남지 않는다. `.harujido-snapshot-*`에는 백업의 암호문과 공개 인증서 또는 복구한 날짜별 합계 DB가 남을 수 있다. 종료된 작업의 스테이징은 비공개로 확인하고 정리한다. 큰 백업을 처리할 때는 DB 전체와 암호화·복호화 버퍼를 담을 메모리가 필요하다.

## 삭제한 프로필을 되살리지 않는 복구

옛 DB를 그대로 교체하면 백업 이후 삭제한 프로필과 세션이 돌아온다. 현재 세션 쿠키는 서버 키로 서명된 구매권이 아니라 DB에서 해시로 찾는 값이므로, `SECRET_KEY`만 교체해도 옛 쿠키가 무효화되지 않는다.

제공하는 복구 명령은 **날짜별 합계만 복구**한다. 새 DB에 허용된 이벤트·화면의 합계만 넣고 세션, 프로필, 초대 기록, 세션별 영수증, 신년 리포트 의견은 복사하지 않는다. 기존 브라우저는 출생정보를 다시 등록해야 하며, 예전 궁합 초대 링크는 다시 사용할 수 없다. 백업 이후의 최신 합계는 복구되지 않으며, 계정·구매 권리 복구 기능도 아니다.

[익명 페이지 조회](../web/README.md#익명-페이지-조회와-방문-집계)가 들어 있는 백업은 `anonymous_page_view`를 허용하는 버전의 복구 도구로 복원한다. 앱을 원복해도 기존 합계 행은 유지된다. DB 스키마 버전이 같아도 이전 도구는 새 이벤트를 인식하지 못해 복구를 중단한다.

```bash
.venv/bin/python scripts/harujido_web_snapshot.py restore-aggregates \
  --source /path/to/private-snapshots/snapshot-new.cms \
  --destination /path/to/private-recovery/recovered-new.sqlite3 \
  --private-key /path/to/offline-key-directory/backup-private.key
```

복구는 개인키가 있는 서버 외부 장비에서 실행한다. 암호화한 입력 파일과 개인키는 실행 사용자 소유의 `0600` 파일로 각각 `0700` 디렉터리에 둔다. 합계만 담긴 결과 파일을 운영 환경으로 옮긴다. 이전 평문 SQLite 백업을 읽을 때는 `--private-key`를 생략한다.

일반 복구에는 위 `restore-aggregates --private-key` 명령을 사용한다. GCM 인증에 실패하면 출력 파일을 만들기 전에 중단한다. 원본 전체를 별도로 점검해야 할 때만 서버 밖의 비공개 장비에서 다음 예시를 실행한다. 점검용 평문은 새 소유자 전용 임시 디렉터리에만 쓰며, 복호화 실패 시 즉시 삭제한다. `sqlite3` CLI로 무결성을 확인한 뒤 점검한다.

```bash
(
  set -euo pipefail
  umask 077
  INSPECT_DIR="$(mktemp -d /path/to/private-recovery/inspect.XXXXXXXX)"
  trap 'rm -f -- "$INSPECT_DIR/inspection.sqlite3"; rmdir -- "$INSPECT_DIR"' EXIT
  if ! openssl cms -decrypt -binary -inform DER \
    -in /path/to/private-snapshots/snapshot-new.cms \
    -inkey /path/to/offline-key-directory/backup-private.key \
    -out "$INSPECT_DIR/inspection.sqlite3"; then
    rm -f -- "$INSPECT_DIR/inspection.sqlite3"
    exit 1
  fi
  test "$(sqlite3 -readonly "$INSPECT_DIR/inspection.sqlite3" 'PRAGMA integrity_check;')" = ok
  sqlite3 -readonly "$INSPECT_DIR/inspection.sqlite3" '.tables'
)
```

복구 대상은 서비스가 사용하지 않는 새로운 경로여야 한다. 이 명령은 서비스를 멈추거나 설정을 바꾸지 않는다. 세션을 포함한 완전 복구는 지원하지 않는다. 백업 이후의 삭제·만료를 반영할 별도 기록과 검증 절차가 없기 때문이다.

새 파일을 운영에 연결하기 전에는 다음을 확인한다.

1. 격리된 앱에서 옛 쿠키를 넣어도 프로필이 돌아오지 않는지 확인한다.
2. 새 등록·조회·삭제가 작동하고 날짜별 합계만 보존됐는지 확인한다.
3. 서비스 중지·전환·실패 시 원복 절차를 정한 뒤 운영 경로를 변경한다. 사용 중인 DB 파일 위에 복사하지 않는다.
4. 실제 삭제 요청은 원복용 DB에도 반영돼야 한다. 전환 실패를 이유로 삭제 전 프로필을 포함한 옛 DB를 그대로 재연결하지 않는다.

## 가상 자료 회귀 검사

```bash
.venv/bin/python -B scripts/run_harujido_tests.py \
  tests/test_harujido_web_snapshots.py \
  tests/test_harujido_web_storage_contention.py \
  tests/test_harujido_process_faults.py
```

전체 백업의 WAL 반영, 손상·스키마 오류 거부, 출력 충돌·권한·시간 제한·실패 정리, 합계 복구 후 옛 쿠키의 프로필 접근 거부를 확인한다. 가상 자료 검사 통과가 운영 백업의 존재나 실제 장애 복구 완료를 뜻하지 않는다.

프로세스 검사는 실제 자식 프로세스에 `SIGKILL`을 보내 트랜잭션 커밋 전후의 집계·삭제 원자성, 파일 게시 전후의 완성 여부와 권한, HTTP 서버 재시작 후 쿠키·중복 집계를 확인한다. 느린 Node 자식의 제한시간 종료와 회수도 확인한다. POSIX 프로세스와 loopback 소켓이 필요하며, 전원 손실이나 Node가 추가로 만든 후손 프로세스의 종료를 검증하는 테스트는 아니다.
