# 판매 전 신뢰 정책과 구매 복구 설계

[이슈 #21](https://github.com/manofin/fortune-oracle/issues/21)의 판매 준비 기준이다. **PG 계약이 완료되기 전까지 실결제 기능은 비활성 상태이며, 어떤 금액도 청구되지 않는다.** 관심 표시는 현재 구매·예약·출시 알림 신청으로 처리되지 않는다. 공개 문구는 `/terms#terms`, `/terms#refund`, `/privacy`에서 확인할 수 있다.

## 디지털 콘텐츠 청약철회와 환불

| 상황 | 판매 시 적용할 정책 |
| --- | --- |
| 유료 풀이 열람 전 | 전자상거래법 제17조 제1항의 기간 안에 청약철회할 수 있다. 일반적으로 계약내용을 받은 날부터 7일이며, 콘텐츠 제공이 그보다 늦으면 제공이 시작된 날부터 7일이다. |
| 유료 풀이 열람 개시 후 | 콘텐츠 제공을 개시한 경우 제17조 제2항 제5호에 따라 청약철회가 제한될 수 있다. 제6항에 따른 고지·미리보기 등 조치를 하지 않은 경우와 가분적 콘텐츠의 아직 제공되지 않은 부분에는 해당 청약철회 권리가 유지된다. |
| 계산 오류·서비스 시스템 장애 | 구매한 풀이를 정상적으로 열람할 수 없으면 열람 시작 여부와 관계없이 결제 금액 전액을 환불한다. |
| 표시·광고 또는 계약과 다른 제공 | 제17조 제3항에 따라 공급일부터 3개월 이내이면서 그 사실을 알았거나 알 수 있었던 날부터 30일 이내에 청약철회할 수 있다. |

결제 전에 `/terms#refund`와 동일한 조건을 눈에 띄게 표시하고 미리보기를 제공한다. 결제 완료 후에는 별도 동의를 받은 다음 유료 풀이를 처음 제공한다. 동의 항목은 기본적으로 선택 해제하고, 주문별로 고지본 버전·동의 시각·제공 개시 시각을 기록한다. 결제 승인·무료 미리보기는 유료 콘텐츠 제공 개시 기록을 만들지 않는다. 계산이나 전달이 실패해 정상 열람이 불가능하면 전액 환불 정책을 적용한다.

환불 접수 방법, 처리 기간, 결제 오류·중복 결제·미성년자 결제 처리 절차는 `/terms#terms`(제1조~제8조)와 `/terms#refund`에 게시하며, 판매 개시 시 결제 화면에서도 동일하게 고지한다. 청약철회가 접수된 디지털 콘텐츠의 대금은 제18조에 따라 접수일부터 3영업일 이내에 동일 결제수단으로 환급하며, 카드사·결제사 취소 반영은 영업일 기준 3~5일이 추가로 소요될 수 있고 환급 지연 시 법정 지연이자를 지급한다. [전자상거래법 제17조](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1022342001), [제18조](https://www.law.go.kr/법령/전자상거래법/제18조).

## 계정 없는 다시 보기와 구매 복구

판매 전 구현할 설계다. 현재 무료 프로필은 기존 브라우저 세션에 연결되며 세션 생성일부터 기본 90일 동안 유지된다.

1. PG 결제 성공을 서버에서 확인하면 주문에 권한을 한 번 발급한다. 권한은 결제 완료 시점부터 **90일** 동안 유효하다. 같은 브라우저는 구매 전용 보안 쿠키로 다시 열 수 있다. 구매 권한과 유료 풀이를 제공하는 데 필요한 최소 자료는 무료 프로필 세션과 분리한다. 무료 세션 만료나 브라우저 변경으로 다시 보기 기간이 바뀌지 않는다.
2. 결제 완료 화면에서 추측하기 어려운 일회용 복구 코드를 한 번 표시하고 안전한 곳에 보관하도록 안내한다. 계정, 이메일, 전화번호 없이 사용할 수 있다. 서버에는 코드의 검증용 해시만 저장한다. 코드는 복구 화면의 HTTPS 요청 본문으로만 받으며 URL·로그·계측에 넣지 않는다.
3. 새 브라우저에서 코드를 제출하면 서버가 주문의 유효기간·환불 상태를 확인하고 요청 횟수를 제한한다. 기존 코드를 소진하고 기존 브라우저 권한을 폐기하는 작업과 새 브라우저 권한 발급을 한 트랜잭션으로 처리한다. 복구 완료 화면에는 다음 이동에 사용할 새 일회용 코드를 표시한다. 새 코드와 권한에도 최초 주문의 만료일을 적용한다.
4. 코드를 잃고 기존 브라우저에 접근할 수 없으면 운영 문의를 통해 PG 거래 증빙으로 구매를 확인한 뒤 복구할 수 있도록 설계한다. 출생정보를 본인 확인에 사용하지 않는다. 환불 또는 만료 시 브라우저 권한과 복구 코드를 무효화하고 다시 보기에만 필요한 자료를 삭제한다.
5. 유료 자료 삭제 기능과 결과를 결제 전에 고지한다. 삭제된 자료는 복구 코드로 다시 열 수 없게 한다. 법정 거래기록은 유료 풀이 자료와 분리해 적용 기간만 보존한다. 계약·청약철회 및 결제·공급 기록은 5년, 소비자 불만·분쟁처리 기록은 3년, 표시·광고 기록은 6개월을 적용한다. [전자상거래법 시행령 제6조](https://www.law.go.kr/LSW/lsInfoP.do?efYd=20260721&lsiSeq=288143).

## 백업·서버 로그 보존과 삭제

| 자료 | 보존·삭제 기준 |
| --- | --- |
| 운영 DB의 무료 프로필·세션·연결 이용 기록 | 세션 생성일부터 기본 90일이며 저장·수정으로 연장되지 않는다. `DELETE /api/profile` 요청이 성공하면 해당 기록을 즉시 지우고 브라우저 쿠키를 만료시킨다. 세션과 연결되지 않는 날짜별 합계는 남는다. |
| 2027 신년 리포트 개선 의견 | 세션과 분리해 한국 날짜·캠페인 키·본문만 제출일부터 180일간 보관한 뒤 자동 삭제한다. 세션에 연결된 의견 제출 여부는 브라우저 기록을 지우면 삭제하고, 그렇지 않으면 다음 한국 날짜부터 정리한다. |
| 앱·프록시 접속·오류 로그 | 접속 IP, 쿠키, 복구 코드, 원문 URL·요청 본문, 출생정보, 풀이 본문 등 개인정보를 기록하지 않는다. 경로 템플릿·상태 코드 등 운영에 필요한 값만 기록하고 기록일부터 최대 30일 이내에 자동 삭제한다. |
| 암호화한 서버 DB 백업 | 접근 권한을 제한하고 사본을 순환 교체한다. 복제본과 호스팅 스냅샷을 포함해 생성일부터 최대 30일 이내에 파기한다. 삭제 전에 만든 백업의 개별 기록은 백업 파기까지 남을 수 있다. |

로그 필터와 삭제 주기는 공개 운영 환경에서 설정하고 적용 여부를 확인한다. [백업 도구](WEB_RECOVERY.md)는 전체 사본을 공개키로 암호화한다(CMS AES-256-GCM). 복호화 개인키는 서버 밖에 보관하며 운영 환경에서 백업 접근을 제한하고 생성일부터 최대 30일 안에 사본을 순환 폐기한다. 복구에는 날짜별 합계만 가져오므로 삭제·만료된 무료 프로필이나 세션이 되살아나지 않는다. 판매 기능의 주문 저장·복구를 추가할 때에도 삭제·환불·만료가 반영된 상태에서만 구매 권한을 복구할 수 있어야 한다.

공개 운영 전에 [웹 설정 안내](../web/README.md#개인정보-처리방침과-운영자-정보)의 `HARUJIDO_WEB_*` 필수값 6개를 실제 운영 정보로 채우고 위탁·국외 이전 내용을 확인한다. PG 심사·판매 전에는 선택 환경변수 `HARUJIDO_WEB_MAIL_ORDER_NUMBER`, `HARUJIDO_WEB_SUPPORT_PHONE`을 함께 설정해 전 페이지 하단과 `/terms#business`에 실제 사업자·통신판매업·대표전화·문의처를 표시하고, PG 계약, 결제·복구 구현, 약관·개인정보 처리방침 검토를 완료한다.

## 판매 전 런타임 라이선스 점검

기본 웹과 정밀 풀이의 Python 선언 및 Node 잠금 파일, 서양·베딕 계산을 쓰는 선택 환경, 배포 글꼴을 확인했다. 배포 시 실제 설치된 버전과 동봉 파일의 라이선스·저작권 고지를 확인하고 보존한다. [제3자 자료 고지](../THIRD_PARTY_NOTICES.md).

| 범위 | 구성 요소 | 라이선스 | 확인 기준 |
| --- | --- | --- | --- |
| 기본 Python | Flask 3.1.3 | BSD-3-Clause | [기본 requirements](../web/requirements.txt), [PyPI](https://pypi.org/project/Flask/3.1.3/) |
| 기본 Python | Gunicorn 27.0.1 | MIT | [PyPI](https://pypi.org/project/gunicorn/27.0.1/) |
| 기본 Python | korean-lunar-calendar 0.4.0 | MIT | [PyPI](https://pypi.org/project/korean-lunar-calendar/0.4.0/) |
| Flask 의존성 | Blinker | MIT | 설치 배포물의 라이선스 |
| Flask 의존성 | Click, ItsDangerous, Jinja2, MarkupSafe, Werkzeug | BSD-3-Clause | 설치 배포물의 라이선스 |
| 서양·베딕 Python | Skyfield 1.55 | MIT | [천문 requirements](../plugins/hermes_ext/harujido/ephemeris-requirements.txt), [PyPI](https://pypi.org/project/skyfield/1.55/) |
| 서양·베딕 Python | jplephem 2.24, sgp4 2.27 | MIT | [jplephem](https://pypi.org/project/jplephem/2.24/), [sgp4](https://pypi.org/project/sgp4/2.27/) |
| 서양·베딕 Python | NumPy 2.5.5 | BSD-3-Clause | [NumPy 고지](https://numpy.org/doc/stable/license.html), 플랫폼별 wheel 동봉 라이브러리의 고지도 적용 |
| 서양·베딕 Python | certifi 2026.7.22 | MPL-2.0 | [PyPI](https://pypi.org/project/certifi/2026.7.22/) |
| 서양·베딕 데이터 | NASA/JPL DE440s | Public Domain | [JPL 데이터 정책](https://ssd.jpl.nasa.gov/faq.html), [NAIF 배포본](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de440s.bsp). 별도 설치 |
| Node 계산 | lunar-javascript, iztro | MIT | [package-lock.json](../plugins/hermes_ext/harujido/scripts/package-lock.json) |
| Node 전이 의존성 | @babel/runtime, dayjs, i18next, lunar-lite, lunar-typescript | MIT | [package-lock.json](../plugins/hermes_ext/harujido/scripts/package-lock.json) |
| 글꼴 | Noto Sans·Serif CJK KR 및 웹용 Noto Sans 서브셋, Pretendard Variable | SIL OFL 1.1 | [글꼴별 고지](../THIRD_PARTY_NOTICES.md) |
| 프로젝트 자체 자료 | 루트 LICENSE | All Rights Reserved | [LICENSE](../LICENSE). 제3자 자료에는 각자의 라이선스가 적용됨 |
| 제거 확인 | pyswisseph / Swiss Ephemeris | 런타임에서 제거 | [PR #42](https://github.com/manofin/fortune-oracle/pull/42)에서 Skyfield와 JPL DE440s로 전환. 현재 런타임 의존성 선언과 배포 파일에 포함되지 않음 |
