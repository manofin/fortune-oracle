# 공개 이력 회귀 검증 현황

2026-12-11에 공개 커밋 `ffb7a70`의 수정 이력과 현재 테스트를 대조했다. 각 항목에는 재현한 문제, 확인할 수 있는 테스트, 그 테스트가 다루는 입력 범위를 기록했다.

`git log ffb7a70 --no-merges --format='%h %s'`의 **제목**을 대소문자 무시 `^fix`로 걸러내면 23개다. `git log ffb7a70 --no-merges -i --grep='^fix'`는 본문도 검색하여 25개를 반환한다. 이 25개, 제목에 `fix`가 없는 대표 수정 6개, 뒤에서 분류한 나머지 101개로 공개 비병합 커밋 132개를 모두 대조했다.

강도: **생성**은 고정 seed 등으로 만든 입력의 속성 검사, **전수**는 명시한 유한 집합 전체 검사, **예시**는 지정 fixture/경계값 회귀, **브라우저**는 Playwright 시나리오, **정적**은 소스·마크업 계약이다. 전수 검증도 그 범위를 벗어나는 일반 증명이 아니며, 브라우저 테스트의 존재가 모든 브라우저·화면 크기 검증을 뜻하지 않는다.

## 제목이 fix로 시작하는 23개

| 커밋 | 버그 또는 변경 성격 | 현재 근거와 강도 |
| --- | --- | --- |
| `b41094e` | 辛 대한 사화의 화과·화기 별 오류 | [ziwei_report](../../tests/test_fortune_oracle_ziwei_report.py), `test_decadal_sihua_matches_iztro_natal_sihua_for_all_stems`: 辛 기대값 **예시**, 두 어댑터의 10천간을 iztro 원국 사화와 비교하는 기존 **전수**. 라이브러리와 다른 독립 천문 검증은 아님. |
| `df719db` | 페이지 모드 초기화, 실패·삭제 중 pager, 뒤로/앞으로 및 장 hash 복원 | [pager 브라우저](../../scripts/check_fortune_web_pager_browser.py), `test_chart_mode_reset`, `test_failed_reading`, `test_delete_during_request`, `test_back_forward`, `test_chapter_hash`: **브라우저**. |
| `ae505d2` | 동률 수 오표기, 후속 행동의 주제 이탈, 안전 문구가 원래 주의를 덮음 | [reading_story](../../plugins/tests/test_fortune_oracle_reading_story.py)에서 다섯 방향 중 길이 0~5인 모든 3,906개 근거 순서를 생성해 승자·동순위 표시 순서·동률 수를 확인한다. 기존 문장·장면 검사와 [일진 엔진](../../plugins/tests/test_daily_fortune_engine.py)의 60×60 간지 및 강제 150관계 셀 검사도 유지한다. |
| `fd3993f` | 공유 렌더 대기·중첩 summary 선택자 안정화와 모바일 기본 풀이 높이 개선 | [multitab](../../scripts/check_fortune_web_multitab_browser.py)의 공유 준비 대기·`#compat-details > summary`, [basic_reading](../../scripts/check_fortune_web_basic_reading_browser.py)의 화면 시나리오: **브라우저**. 테스트 도구 수정과 제품 CSS 변경이 함께 있음. |
| `2cbce6c` | 새로고침 후 오늘의 관심 완료 표시 소실 | KST 자정, 삭제·만료는 기존 [서버 회귀 사례](../../tests/test_fortune_oracle_web_interest_restore.py)에서 확인한다. 이번 [브라우저 검사](../../scripts/check_fortune_web_interest_restore_browser.py)는 네 주제를 중복 없이 선택하는 65가지 순서에서 새로고침과 중복 클릭 후에도 완료 표시와 영수증이 일치하는지 확인한다. |
| `412f969` | 선택 시진이 절입을 걸쳐도 정확한 시각 재입력 안내가 없었음 | [birth_clock](../../plugins/tests/test_fortune_oracle_birth_clock.py), `test_shichen_boundary_preserves_representative_pillars`: 실제 절입·자정 **예시** 유지. 이번 [birth_clock_properties](../../plugins/tests/test_fortune_oracle_birth_clock_properties.py)는 하위 UTC 구간 계약에 **생성·전수**를 추가했으며 절입 UI 전체를 생성형으로 바꾼 것은 아님. |
| `5f218c7` | 계산 슬롯이 잠깐 차면 즉시 503 | [web_calculation_wait](../../tests/test_fortune_oracle_web_calculation_wait.py), `test_chart_waits_for_a_slot_instead_of_reporting_busy`, `test_calculation_wait_stays_bounded`: 슬롯 해제·대기 상한 **예시**. |
| `36037d5` | 보완·주의 오행 중복 | [phase17_yongshen_strength](../../tests/test_fortune_oracle_phase17_yongshen_strength.py), `test_balanced_yongshen_keeps_dominant_earth_in_caution`: 반례 **예시**. `test_yongshen_element_selection_across_synthetic_pillars`: 기존 seed 17의 4,096 명식 **생성**, 교집합·중복·평균 기준 검사. 이번에 새로 전환한 테스트는 아님. |
| `b6a3cd7` | 폐지한 관심 주제 합계의 복원 거부 | [집계 복원 검사](../../tests/test_fortune_oracle_web_snapshots.py)에서 폐지된 이벤트·라벨 8쌍 각각에 0·1·SQLite 최댓값·생성한 집계값을 넣는다. 복원을 두 번 거쳐도 날짜별 값이 같고 세션·영수증은 비어 있어야 한다. |
| `308349b` | 자미두수 요약에서 기준일·허세 누락 | [ziwei_report](../../tests/test_fortune_oracle_ziwei_report.py), `test_ready_payload_covers_twelve_palaces_and_current_daxian`; [web_ziwei](../../tests/test_fortune_oracle_web_ziwei.py), `test_chart_selects_current_daxian_with_iztro_horoscope_of_local_today`: 값의 **예시**. 현재 무료 화면은 명궁 중심으로 축소되어 옛 현재 대한 요약 화면의 동일한 시각 회귀는 유지하지 않음. |
| `a038fdc` | 현재 대한을 iztro 기준일 허세 대신 연 나이로 선택 | [ziwei_report](../../tests/test_fortune_oracle_ziwei_report.py), `test_current_daxian_follows_iztro_nominal_age_not_calendar_year_age`, `test_real_iztro_current_daxian_switches_at_lunar_new_year`: **예시**. 이번 `test_current_decade_tracks_nominal_age_independently_of_row_order`: 특정 12구간 fixture의 1~126세 **전수**. |
| `341bdb3` | 궁 간지·대한 간지 혼동 및 누락 궁 천간을 대한 천간으로 대체 | [ziwei_report](../../tests/test_fortune_oracle_ziwei_report.py), `test_current_daxian_ganzhi_stays_separate_from_palace_ganzhi`, `test_missing_palace_stem_is_not_filled_from_daxian_stem`: **예시**. 이번 인덱스 변형·12궁 누락 검사와 120간지 조합 **전수** 추가. [ziwei 브라우저](../../scripts/check_fortune_web_ziwei_browser.py)는 현재 명궁 행의 두 간지 구분을 검사. |
| `c1112c1` | 현재 대한 요약에 궁 간지를 표시 | [ziwei_report](../../tests/test_fortune_oracle_ziwei_report.py), `test_current_daxian_ganzhi_stays_separate_from_palace_ganzhi`: 요약에 辛卯 포함·己卯 제외 **예시**. 현재 무료 API는 `current_daxian`을 제외하므로 옛 요약 UI의 동일한 브라우저 검사는 아님. |
| `12a40dc` | 세운 행동 제안 중복·잘못된 요소 ID | [web_seun](../../tests/test_fortune_oracle_web_seun.py), `test_markup_and_script_wire_the_period_to_the_chart_response`: **정적**. [seun 브라우저](../../scripts/check_fortune_web_seun_browser.py): 현재 월 정보 표시·`올해의 실천` 부재 **브라우저**. 무료 범위 변경 후 옛 행동 제안은 제공하지 않음. |
| `bbda327` | 대운 연 나이를 만 나이로 표기 | [dayun_precision](../../tests/test_fortune_oracle_dayun_precision.py), `test_note_shows_term_period_and_not_approximation`, `test_deep_review_summary_uses_precise_start`; [dayun_report](../../tests/test_fortune_oracle_dayun_report.py), `test_precise_timeline_is_ready_and_marks_the_current_cycle`: `연 나이` 기대 문구 **예시**. |
| `6aa710a` | 대운 시작 나이를 고정 7세로 사용 | [대운 정밀도 테스트](../../tests/test_fortune_oracle_dayun_precision.py)에서 기존 브리지 사례를 유지하고, 출생 연도 4개 × 시작 나이 0~12세 × 순행·역행으로 만든 104개 시간표 각각에 대해 첫 구간 직전부터 마지막 구간 직후까지 현재 대운을 확인한다. |
| `bb80e67` | 입력 폼 이동 후 필수 생년월일에 포커스가 가지 않음 | [web_form_regressions](../../tests/test_fortune_oracle_web_form_regressions.py), `test_form_jump_uses_card_and_preserves_input_focus`: Node DOM 대역에서 다음 프레임의 포커스 호출 **예시·정적**. 실제 레이아웃은 [reading_flow 브라우저](../../scripts/check_fortune_web_reading_flow_browser.py)의 폼 이동 시나리오. |
| `e569bff` | 시간대 직접 입력·필드별 오류 안내 부족 | [web_form_regressions](../../tests/test_fortune_oracle_web_form_regressions.py), `test_timezone_select_and_saved_custom_zone`: 기본·프리셋·사용자 시간대와 aria 오류 **예시·정적**. [web](../../tests/test_fortune_oracle_web.py), `test_invalid_profile_identifies_field`: 서버 오류 필드 **예시**. |
| `a464a53` | 폼 이동 시 카드 일부만 보임·알려진 출생시각 누락 저장 | [web_form_regressions](../../tests/test_fortune_oracle_web_form_regressions.py), `test_form_jump_uses_card_and_preserves_input_focus`, `test_missing_known_time_blocks_save_and_success_refills`: **예시·정적**. [reading_flow 브라우저](../../scripts/check_fortune_web_reading_flow_browser.py): 모바일 폼 편집·복귀 **브라우저**. |
| `84481f8` | 마지막 장 밖에서 읽기 행동 바 노출 | [web_reading_flow_contract](../../tests/test_fortune_oracle_web_reading_flow_contract.py), `test_the_bar_waits_for_the_end_of_the_report`: **정적**. [reading_flow 브라우저](../../scripts/check_fortune_web_reading_flow_browser.py): 마지막 주제 전후 노출·역이동 숨김 **브라우저**. |
| `378b874` | 풀이의 체계 귀속·범위 표기와 읽기 위치/하단 바 흐름 | [reading_story](../../plugins/tests/test_fortune_oracle_reading_story.py), `test_theme_opening_names_only_the_systems_that_read_the_leading_pole`, `test_input_and_computed_boundaries_are_labelled`: **예시**. [web_reading_flow_contract](../../tests/test_fortune_oracle_web_reading_flow_contract.py): **정적**, [reading_flow 브라우저](../../scripts/check_fortune_web_reading_flow_browser.py): 위치 복원·다른 탭·하단 줄 가림 **브라우저**. |
| `dc9e40e` | 다른 탭 삭제·수정 및 히스토리 복귀 후 개인정보 잔존 | [multitab 브라우저](../../scripts/check_fortune_web_multitab_browser.py): 지연 응답·교차 탭·히스토리 복귀 **브라우저**. [process_faults](../../tests/test_fortune_oracle_process_faults.py), `test_http_process_restart_preserves_revocation_and_metric_deduplication`: 서버 재시작 **예시**이며 클라이언트 전체 상태 공간의 증명은 아님. |
| `dedadd7` | 평가 자료에서 선택 상황의 맥락·제품 후보 revision 혼동 | 제품 계산 수정이 아닌 평가 프로토콜 수정. [build_basic_reading_evaluation](../../scripts/build_basic_reading_evaluation.py)의 `UI_CONTEXT` 일치·고정 후보 파일 hash assertion과 [operator-manifest](evaluation/operator-manifest.json): **스크립트 계약**. 전용 현재 pytest 및 이번 재생성 실행은 **미확인**; 오래된 고정 후보를 현 HEAD에 그대로 실행해 통과한다고 주장하지 않음. |

## 본문 검색으로 추가되는 2개

| 커밋 | 변경 성격 | 현재 근거와 강도 |
| --- | --- | --- |
| `463e155` | 공유 카드 렌더 전에 브라우저 검사가 진행되는 race 수정 | [client_state 브라우저](../../scripts/check_fortune_web_client_state_browser.py)의 `expect_share_card_rendered`와 준비 완료 후 버튼 검사: **브라우저**. 테스트 동기화 수정이며 별도의 제품 계산 버그 아님. |
| `f4c17dd` | 월간 차트 접근·공유 글자 크기·모바일 안내와 화면 주소 복원 개선 | [web_mobile_ux](../../tests/test_fortune_oracle_web_mobile_ux.py): 방향 범례·전체 날짜 목록·360px 환산 14px·주소 허용 목록 **정적/Node 예시**. [client_state 브라우저](../../scripts/check_fortune_web_client_state_browser.py): 화면 전환·복원 **브라우저**. |

## fix 제목이 아닌 확인한 대표 수정과 이력 경계

| 커밋 | 수정 | 현재 근거와 강도 |
| --- | --- | --- |
| `6b892e5` | D-day 행동과 주의가 선택 상황 대신 원래 금전 주제로 어긋남 | [web_situations](../../tests/test_fortune_oracle_web_situations.py), `test_wealth_date_situation_keeps_action_and_caution_on_the_same_topic`: 만남·시험 **예시**. [channel_reading](../../plugins/tests/test_fortune_oracle_channel_reading.py), `test_detailed_practice_override_is_labelled_without_mutating_or_using_positions`: 원문 불변 **예시**. |
| `7935ad7` | 명궁 공궁이면 통합 자미 풀이 누락 | [integrated_report](../../plugins/tests/test_fortune_oracle_integrated_report.py), `test_empty_ming_claims_link_to_opposite_palace_evidence`, `test_ming_borrowed_star_fallback_requires_absent_opposite_key`, `test_real_iztro_empty_ming_keeps_five_perspectives_in_both_chapters`: 주입·실제 iztro **예시**. 생성형 전환 아님. |
| `78893ff` | 출생시각 미상인데 시주·대운 등 계산 범위를 과장 | [unknown_time_copy](../../plugins/tests/test_fortune_oracle_unknown_time_copy.py), `test_unknown_stable_day_reports_six_actual_characters_without_hour_or_cycle`: **예시**. 이번 입력 형식 전수 검사는 아래 별도 항목. |
| `ab33bac` | 모순 오행·부적격 체계 근거를 통합 풀이에 사용 | [integrated_boundary](../../tests/test_fortune_oracle_integrated_boundary.py), `test_contradictory_or_malformed_counts_cannot_be_repaired_into_resource_claims`, `test_unknown_time_blocks_stale_cards_before_extract_and_keeps_bazi_partial`: 변형 fixture **예시**. |
| `4f2e37b` | 공유 미리보기 실패·기능 probe 예외·닫힌 dialog의 늦은 결과 상태 불일치 | [client_state 브라우저](../../scripts/check_fortune_web_client_state_browser.py): 실패·재시도·닫기 시나리오 **브라우저**. |
| `80ea466` | 읽기가 SQLite 쓰기 잠금을 기다림·복원으로 옛 세션 부활 위험 | [web_storage_contention](../../tests/test_fortune_oracle_web_storage_contention.py)의 쓰기 중 조회·만료 재검사, [web_snapshots](../../tests/test_fortune_oracle_web_snapshots.py)의 집계 전용 복원: 동시성·장애 **예시**. |
| `afb707b` 이전 | 최초 공개 소스 스냅샷 이전의 버그 이력 | **검토 범위 밖**. 비공개 보관본의 이력·객체를 열거나 가져오지 않았다. 공개 스냅샷 안에 테스트가 존재해도 그 이전 수정의 완전한 이력을 복원했다고 볼 수 없음. |

## 이번에 추가한 속성 검사와 남은 범위

| 파일 | 이번 추가 범위 | 독립성·한계 |
| --- | --- | --- |
| [birth_clock_properties](../../plugins/tests/test_fortune_oracle_birth_clock_properties.py) | seed 고정 날짜·시각 1,000개와 균시차 표시 시간대 불변 500개 **생성**. 고정 UTC 오프셋 27개×300 시간 구간 **전수**. 7 전환일의 UTC 초 1,814,400개를 순방향 투영하여 2,100 시간 구간·10,080 분 입력 대조. | 고정 오프셋 오라클은 `UTC = wall − offset` 산술. 전환일 오라클은 생산 코드의 역변환·fold 선택을 사용하지 않지만 IANA 자료를 공유한다. 모든 시간대·연도·전환 패턴의 증명 아님. Abidjan 1912-01-01의 유효 52초 누락을 발견·수정했고 Amsterdam의 28초 gap도 포함. |
| [ziwei_report](../../tests/test_fortune_oracle_ziwei_report.py) | 12궁 각각의 비정규 인덱스/누락, 10천간×12지지의 120조합, 역순 대한 행에서 1~126세 **전수** | 간지의 음양 parity는 60주기 두 바퀴의 동시 전진이라는 별도 조건. 나이 선택은 6세 시작 fixture의 산술 기대값과 비교. 모든 명반을 생성한 것은 아님. |
| [routing_evidence](../../plugins/tests/test_fortune_oracle_routing_evidence.py) | 모든 1,440분×지원 형식 2개 **전수**, 날짜 양끝 공백 4종×시각 접미 3종 **예시 조합** | 시각 미상과 명시 자정의 구분을 입력 변환 전후 확인. 모든 날짜·문자열·시간대의 증명 아님. |

기존 검사에는 용신 4,096개 생성 사례, 일진 관계 조합, 10천간 사화 비교가 있다. 이번 [천체 위치 재사용 검사](../../plugins/tests/test_fortune_oracle_ephemeris_reuse.py)는 계산 범위, 반환값의 독립성, 실패 시 재시도, 동시 요청, 서머타임이 끝나며 한 시각이 두 번 나타나는 경우를 확인한다.

## 두 계산 규칙의 증명

[정수 모델](fortune-invariants.smt2)을 `z3 docs/reviews/fortune-invariants.smt2`로 실행하면 간지 홀짝의 필요성, 역방향 구성, 60주기 내 유일성, 정밀 대운 구간의 상호 배타성, 단일 요청 창의 허용 횟수 상한을 차례로 검증한다. Z3 5.5.0에서 다섯 반례 질의가 모두 `unsat`이었다. 모델과 실제 Python의 연결은 간지·대운 속성 검사와 [요청 제한 검사](../../tests/test_fortune_oracle_web_request_limits.py)가 확인한다. 후자는 정해진 입력 순서로 생성한 도착 1,800건의 판정·재시도 시간을 별도 모형과 대조하며, 동시 호출은 실제 스레드로 검사한다.

**60갑자.** 천간과 지지의 인덱스를 각각 `s ∈ [0, 9]`, `b ∈ [0, 11]`로 둔다. 주기에서 위치가 `n`이면 `s = n mod 10`, `b = n mod 12`이므로 두 인덱스의 홀짝이 같다. 역으로 홀짝이 같으면 `k = ((s − b) / 2) mod 5`와 `n = b + 12k`를 택할 수 있다. 이때 `0 ≤ n < 60`이고 두 합동식을 모두 만족한다. 두 해의 차는 10과 12의 공배수이므로 이 범위에서 해는 하나다. 자미두수 보고서 검사는 120개 천간·지지 조합 모두에서 실제 판정이 이 조건과 일치하는지 확인한다.

**정밀 대운의 유일성.** 입력 검사는 각 구간에서 시작 연도 ≤ 끝 연도, 인접한 두 구간에서 앞 구간의 끝 연도 < 뒤 구간의 시작 연도를 확인한다. 부등식을 이어 붙이면 앞선 어느 구간의 끝도 이후 구간의 시작보다 이르다. 따라서 한 연도가 속할 수 있는 구간은 최대 하나다. 출생 연도를 양 끝에서 똑같이 빼도 부등식이 보존되므로 연 나이로 찾을 때도 같다. 이 성질은 절입 계산 자체의 정확성과 별도로 확인할 수 있다.

출생시각의 두 테스트 파일은 로컬 DE440s 파일을 지정해 다시 실행할 수 있다.

```bash
PYTHONPATH=plugins FORTUNE_EPHEMERIS_PATH="$FORTUNE_TEST_EPHEMERIS_DIR/de440s.bsp" \
.venv-astronomy/bin/python -m pytest \
plugins/tests/test_fortune_oracle_birth_clock_properties.py \
plugins/tests/test_fortune_oracle_birth_clock.py -q
```

## 성능과 회귀 검사 결과

같은 로컬 장비에서 합성 프로필로 측정한 중앙값이다. 홈 문서와 통합 API는 Flask 테스트 클라이언트를 썼다. 오늘 풀이 표시는 390px Chromium에서 매번 새 브라우저 컨텍스트를 열고 두 버전을 번갈아 측정했다.

| 측정 구간 | 비교 조건 | 기존 | 변경 후 |
| --- | --- | ---: | ---: |
| 홈 HTML 응답 | 예열 5회 뒤 100회, 압축 없음 | 5.33ms | 0.29ms |
| 홈 HTML 응답 | 예열 5회 뒤 100회, gzip | 6.05ms | 1.26ms |
| 통합 풀이 API | 서울 합성 프로필, 천체 위치 재사용을 끄고 켜며 각 15회 | 321.62ms | 307.51ms |
| 통합 풀이 API | UTC 합성 프로필, 같은 조건 | 319.30ms | 307.46ms |
| 폼 제출부터 오늘 풀이 본문이 보이는 프레임까지 | 서울 합성 프로필, 버전별 10회 | 248.40ms | 249.05ms |

통합 API의 응답은 서울·UTC·시각 미상 프로필에서 기준 커밋과 바이트 단위로 일치했다. 홈 HTML 응답도 동일한 인코딩끼리 비교해 SHA-256이 일치했다. 코드 규모는 `web/`와 `plugins/hermes_ext/`에서 Git이 추적하는 Python·JS·MJS·CSS·HTML의 물리적 줄 수로 집계했다. 기준 36,680줄에서 36,621줄로 줄었다.

첫 작업 시점의 회귀 결과는 기본 프로필 3,172건, 천문 34건, 다섯 엔진을 함께 돌리는 검사 29건, 공개 검사 143건 통과다. 관심 주제의 65개 선택 순서를 검증한 Chromium 검사도 통과했다. 공개 검사에는 소스와 Git 이력에 대한 기존 회귀 테스트가 포함된다.

제품 범위 변경으로 사라진 화면, 평가 자료 재생성, 브라우저 이벤트 순서의 전체 조합과 전 세계 시간대 전환의 전체 범위는 추가 검증이 필요하다.


## 동시 처리량과 배포 파일 총용량

2026-12-11에 기준 커밋 `ffb7a70`의 기존 디렉터리 배포와 변경 후 읽기 전용 Linux 이미지를 비교했다. 두 환경의 Python 패키지와 DE440s 내용은 같고, SQLite는 실행마다 새 임시 파일을 썼다. 호스트 Python·Node와 운영 데이터는 양쪽에서 제외했다.

| 단기 부하 측정 | 변경 전 | 변경 후 |
| --- | ---: | ---: |
| 정확한 오늘 풀이 완료 건수/초, 6회 중앙값 | 63.07 | 790.03 |
| 각 회차 95백분위 응답시간의 중앙값 | 236.1ms | 18.8ms |
| 정상 계산·전체 JSON 일치 | 2,304/2,304 | 2,304/2,304 |

[HTTP 벤치마크](../../scripts/bench_fortune_web_throughput.py)를 기준→변경, 변경→기준 순서로 돌렸다. 각 실행은 독립된 Gunicorn 1워커·6스레드·계산 슬롯 4개와 고유 생일의 합성 세션 12개를 사용한다. 세션마다 1회 예열한 뒤 32회씩 3번 요청한다. 기준의 12개 정답과 모든 풀 응답의 정규화 JSON SHA-256을 대조했다. 위 결과는 한 호스트의 loopback HTTP에서 얻은 **12.53배** 단기 처리량이다. 전송 구간에 TLS·브라우저 렌더링은 들어가지 않는다.

기본 정책은 한 세션에 60초당 120개, 같은 연결 주소에 60초당 3,600개의 API 요청을 허용한다. 창의 시작 간격이 최소 60초이고 창당 허용량이 고정이므로, 같은 12개 세션의 장기 허용률 상한은 초당 24개이고 한 연결 주소의 전체 상한은 초당 60개다. 프로필 저장 등 다른 API도 이 예산을 쓴다. 초당 790건은 이 정책의 허용량이 남은 짧은 구간에서의 계산 성능이다.

120초 고정 시험도 두 버전에서 각각 실행했다. 각 세션은 한도에 도달하면 429 응답의 `Retry-After`만큼 기다렸다. **양쪽 모두 정상 풀이 2,856건, 제한 응답 24건, 정상 처리량 초당 23.8건**이었다. 기준과 다른 풀이 본문은 없었다.

| 통합 웹 배포 파일의 구성 | 바이트 | 기존 디렉터리 대비 감소 |
| --- | ---: | ---: |
| 기준 커밋, 기존 디렉터리 방식 | 163,658,764 | — |
| 변경 후 일반 디렉터리, 기본 웹 | 121,080,558 | 26.0% |
| 변경 후 마운트해 직접 실행한 이미지, 기본 웹 | 50,606,080 | 69.1% |
| 같은 이미지에 서버 PNG용 OTF 두 개도 포함 | 80,023,552 | 51.1% |

기존 합계는 `current/` 50,778,589B, 동일하게 새로 설치한 통합 venv 80,154,159B, DE440s 32,726,016B다. 새 파일 목록에는 배포 manifest도 포함했다. 패키징 방식의 효과를 구분하기 위해 **기준도 동일 XZ·1MiB 블록 SquashFS로** 만들어 보았을 때는 80,326,656B였다. 이 기준에서 기본 웹 이미지는 37.0%, 서버 글꼴까지 보존한 이미지는 0.38% 작다. 실제 설치된 다른 버전의 디렉터리와 공용 venv·천문력의 일반 파일 합계는 150,843,786B였다. 이 설치를 기준으로 한 감소율은 기본 웹 66.5%, 서버 글꼴 포함 46.9%다.

마운트한 기본 이미지의 일반 파일 3,438개와 심볼릭 링크 5개가 원본과 일치했다. 서버 글꼴 포함판도 일반 파일 3,440개와 링크 5개에서 차이가 없었다. 두 배포본 각각에서 압축 전후 실제 WSGI의 14개 응답 상태와 본문을 대조했다. 통합 API가 다섯 엔진의 근거 20개를 반환했고, 잘못된 입력·삭제·삭제 후 접근 응답도 일치했다. 별도로 Matplotlib를 제공한 환경에서 마운트된 한글 글꼴로 월간 PNG도 생성했다. 기본 웹 배포본을 대상으로 한 Chromium 홈·공유 이미지 시나리오 30개가 통과했다. [배포 빌드와 마운트 절차](../PUBLIC_SETUP.md#python-환경과-천문력까지-포함하는-linux-이미지)

이 변경까지 반영한 회귀 결과는 기본 3,196건, 천문 34건, 다섯 엔진 조합 검사 29건, 공개 검사기 회귀 143건 통과다.

## 추가 공개 이력 전수 분류: 나머지 101개

앞 절의 25개와 대표 수정 6개 외에 남은 **101개**를 분류했다. 합계는 `git log ffb7a70 --no-merges`의 **132개**와 일치한다. 제목·본문·변경 파일 목록을 대조하고, 아래에서 수정으로 다룬 주요 경계/계산/브라우저 항목은 diff도 확인했다. 표의 커밋 링크가 원자료다. 이 절은 앞 절의 “나머지 커밋 조사 필요”를 제목·본문 수준에서 보완하며, 모든 diff의 모든 분기나 과거 버그 재실행 완료를 뜻하지 않는다.

분류는 주된 성격이다: **R 수정·개선**(확인된 오류와 문구/사용성 개선을 함께 포함), **F 기능·정책**(경계 강화나 작은 수정이 섞일 수 있음), **T 검증·도구**, **D 문서**, **S 최초 스냅샷**. 기능 추가를 전부 버그 수정으로 세지 않고, `docs` 접두어도 코드 변경 여부와 대조했다.

분류 수: R 33개, F 45개, T 13개, D 9개, S 1개.

| 커밋 | 실제 제목 | 분류 | 확인한 범위 |
| --- | --- | --- | --- |
| [f3b2525](https://github.com/manofin/fortune-oracle/commit/f3b2525) | Use everyday Korean labels and give each tied chapter one reflection | R | 생활어 라벨과 동률 장별 성찰 중복 정리. |
| [e7f0f40](https://github.com/manofin/fortune-oracle/commit/e7f0f40) | Vary reading endings and move free period/Ming copy to 해요체 | R | 동일 어미 연속 반복·차성 조사 수정; 통합 copy 검사. |
| [faa989e](https://github.com/manofin/fortune-oracle/commit/faa989e) | Open single-system cards with the observation, land on the pole last | R | 체계별 카드 첫 문장 반복과 이중 ‘에서’ 수정. |
| [3b25550](https://github.com/manofin/fortune-oracle/commit/3b25550) | Vary multi-pole openers and say the caveat once per report | R | 복수 강조점 도입·맺음·주의 문구의 반복 제거. |
| [7a779ec](https://github.com/manofin/fortune-oracle/commit/7a779ec) | Localize browser network errors in the Korean UI | R | fetch 실패 영문 노출을 한국어 안내로 전환; AbortError 보존. |
| [4aaca8a](https://github.com/manofin/fortune-oracle/commit/4aaca8a) | Guard all twenty integrated reading cells across five engines | R | 20셀 검증에 각도 반올림·60갑자 검증·시진 경계 안내 수정이 섞임. 아래 속성 보강. |
| [7834227](https://github.com/manofin/fortune-oracle/commit/7834227) | Give each system one card per chapter, in its own voice | R | 한 체계의 중복 카드 병합·체계 간 동일 해석 문장 제거. |
| [3850215](https://github.com/manofin/fortune-oracle/commit/3850215) | Polish reading UX: natural daily copy, limits title, quiet natal basis | R | 일진 문체·한계 제목·계산 근거 위치 개선; 계산 규칙 변경 아님. |
| [3644bc0](https://github.com/manofin/fortune-oracle/commit/3644bc0) | Add birth-time Qimen to the five-perspective natal report | F | 출생시각 기문을 다섯 체계 통합 풀이에 추가. |
| [aac1c1e](https://github.com/manofin/fortune-oracle/commit/aac1c1e) | Finalize prelaunch privacy policy copy | D | 출시 전 개인정보 문구 확정 및 문구 검사. |
| [17faf75](https://github.com/manofin/fortune-oracle/commit/17faf75) | Clarify first-screen cold-load transfer budgets | T | 첫 화면 전송량의 측정 범위·도구 보정; 제품 속도 개선과 구별. |
| [eb720cb](https://github.com/manofin/fortune-oracle/commit/eb720cb) | Serve full Hangul on demand and verify cold font transfers | R | 글꼴 누락/전체 한글 전달 방식·공유 폰트 대기·전송량 검증 개선. |
| [9036fc5](https://github.com/manofin/fortune-oracle/commit/9036fc5) | Warm 해요체 voice with optional nickname and a single hero card | R | 이름 정제·익명 공유 경계와 반복 문체/중첩 히어로 카드 개선. |
| [977dc36](https://github.com/manofin/fortune-oracle/commit/977dc36) | Make DESIGN.md the visual design source of truth | D | 디자인 문서의 기준·상호 링크 정리. |
| [e319465](https://github.com/manofin/fortune-oracle/commit/e319465) | Clarify shichen solar time and astrology badge | R | 시진 입력 시 진태양시 적용 범위 및 점성 배지 안내 개선. |
| [8d53a7d](https://github.com/manofin/fortune-oracle/commit/8d53a7d) | Rewrite integrated report copy in plain present-tense Korean | R | 과거형 메타 설명·막연한 비유·무료/유료 설명 개선. |
| [a3f5d41](https://github.com/manofin/fortune-oracle/commit/a3f5d41) | Use natural Korean labels for reading guidance | R | 제품·보고서의 부자연스러운 한국어 안내 라벨 정리. |
| [1e8e375](https://github.com/manofin/fortune-oracle/commit/1e8e375) | feat(qimen): add default-off question-time board API | F | 기본 비활성 질문시각 기문 API와 구조 값만 공개하는 경계 추가. |
| [637a285](https://github.com/manofin/fortune-oracle/commit/637a285) | feat(web): COLOR-02 polish — short canonical badges, distinct Bazi/Vedic, cross-summary anchor | R | 배지 순서·접근성 이름·체계 색 구분·교차 요약 위계 개선. |
| [f0141a5](https://github.com/manofin/fortune-oracle/commit/f0141a5) | docs(review): COLOR-02 body colour captures (synthetic profile, 390px light/dark) | D | 합성 화면의 색상 검토 캡처만 추가. |
| [daec88a](https://github.com/manofin/fortune-oracle/commit/daec88a) | docs(web): record server-tagged body system colours (COLOR-02) | D | 서버 체계 태그 색상 규칙 문서화. |
| [ef1690a](https://github.com/manofin/fortune-oracle/commit/ef1690a) | feat(web): tint integrated body paragraphs by server system tags (COLOR-02) | F | 체계 태그 기반 본문 색상·배지 추가와 불일치 태그 fallback. |
| [e31c45a](https://github.com/manofin/fortune-oracle/commit/e31c45a) | feat(integrated): tag each body paragraph with the system that wrote it (COLOR-02) | F | 문단별 출처 태그 계약 추가; 기존 문자열 유지. |
| [cf1c329](https://github.com/manofin/fortune-oracle/commit/cf1c329) | Stop the natal summary's strength and tension lines from echoing each other | R | 강점·양면성 반복 제거. natal_summary에 이미 천간×집합×표식 전수 검사 있음. |
| [9a4a7b9](https://github.com/manofin/fortune-oracle/commit/9a4a7b9) | Give each reading system its own colour so descriptions read as separate lenses | F | 체계별 색상과 대비 검사 추가. |
| [f665c99](https://github.com/manofin/fortune-oracle/commit/f665c99) | Fold method detail below the reading and make the TOC read as controls | R | 방법 카드가 목차를 밀어내는 문제·목차 식별성/터치 대상 개선. |
| [d9fe44f](https://github.com/manofin/fortune-oracle/commit/d9fe44f) | Ask for birth city after birth time in the entry wizard | F | 입력 wizard에 출생 도시 질문 추가. |
| [15689bb](https://github.com/manofin/fortune-oracle/commit/15689bb) | Unify birth city selection for solar time and ascendant calculations | F | 진태양시·상승점 좌표용 출생 도시 선택을 통합. |
| [72a9967](https://github.com/manofin/fortune-oracle/commit/72a9967) | Measure warm Qimen latency separately from thread contention | T | 기문 예열 성능과 스레드 경쟁 시간을 분리해 측정 왜곡 수정. |
| [1e83dd1](https://github.com/manofin/fortune-oracle/commit/1e83dd1) | Calculate Qimen question-time charts with qimen-chaibu-v1 | F | 기문 질문시각 어댑터를 실제 계산 엔진으로 연결. |
| [df92beb](https://github.com/manofin/fortune-oracle/commit/df92beb) | Add the qimen-chaibu-v1 engine and two-source golden boards | F | 차보법 기문 엔진과 두 출처 golden board 추가. |
| [4a166bb](https://github.com/manofin/fortune-oracle/commit/4a166bb) | Find DE440s solar terms and compare four years with lunar-javascript | F | DE440s 절기 검색과 네 연도 비교 검사 추가. |
| [99525de](https://github.com/manofin/fortune-oracle/commit/99525de) | Allow-list natal markers in the free chart API | R | 무료 신살 응답의 미래 필드 유출 방지 allowlist 추가. |
| [059a247](https://github.com/manofin/fortune-oracle/commit/059a247) | Add versioned Ziwei formations to the full report and enforce the Ming-only projection | F | 자미 격국 기능 추가와 명궁 전용 공개 경계 강화. |
| [6abbf9e](https://github.com/manofin/fortune-oracle/commit/6abbf9e) | Add versioned Western astrology special markers | F | 서양 점성 특별 표식과 근거 추가. |
| [eaf6f36](https://github.com/manofin/fortune-oracle/commit/eaf6f36) | Add twelve Bazi natal marker rules and their reading basis | F | 사주 신살 12규칙 및 설명 근거 추가. |
| [d6776ad](https://github.com/manofin/fortune-oracle/commit/d6776ad) | Instrument single-question sample views and interest | F | 질문 하나 상품의 열람·관심 집계 추가. |
| [4a60c36](https://github.com/manofin/fortune-oracle/commit/4a60c36) | Enforce a five-read lifetime limit on compatibility invitations | F | 궁합 초대 평생 5회 제한을 새 제품 계약으로 추가. |
| [afc0568](https://github.com/manofin/fortune-oracle/commit/afc0568) | Add private, revocable compatibility invite links | F | 비공개·취소 가능한 궁합 초대 기능 추가. |
| [0931b66](https://github.com/manofin/fortune-oracle/commit/0931b66) | Add opt-in true solar time and show Bazi pillar changes | F | 진태양시 선택 적용 및 변경 주 표시; 기존 clock 회귀도 확장. |
| [8536e6f](https://github.com/manofin/fortune-oracle/commit/8536e6f) | Align story order and astronomy inventory regressions with cross-reading | T | 변경된 교차 풀이 순서·천문 검사 목록에 테스트 기대값 정렬. |
| [ea16dd7](https://github.com/manofin/fortune-oracle/commit/ea16dd7) | Lead integrated readings and sample comparisons with a sourced cross-summary | F | 계산 출처를 드러내는 교차 요약을 첫 문단에 추가. |
| [62f7fd2](https://github.com/manofin/fortune-oracle/commit/62f7fd2) | feat(samples): add real-calculated "같은 상황, 다른 사주" comparison to /samples | F | 실제 계산한 합성 인물 비교 샘플과 재생성 검증 추가. |
| [23ebd6f](https://github.com/manofin/fortune-oracle/commit/23ebd6f) | Add a calculation-grounded three-line summary to the free natal chart | F | 계산 근거에 연결된 원국 세 줄 요약 추가. |
| [8b97896](https://github.com/manofin/fortune-oracle/commit/8b97896) | Restore expandable integrated method cards | R | 펼칠 수 있는 방법 카드 복원 및 근거 ID의 체계 귀속 검증 강화. |
| [cfddd80](https://github.com/manofin/fortune-oracle/commit/cfddd80) | test: drop channel 400-character budget assertions (no product requirement) | T | 제품 요구가 아닌 채널 400자 제한 테스트 제거. |
| [50098b3](https://github.com/manofin/fortune-oracle/commit/50098b3) | docs(copy): list three or more system names without a 와/과 chain | R | docs 제목이지만 reading_narrative의 다중 체계 조사 연결 실제 수정. |
| [08b7361](https://github.com/manofin/fortune-oracle/commit/08b7361) | docs(copy): apply Clarity rewrites to integrated report and daily card | R | docs 제목이지만 일진·통합 풀이 본문과 동률 설명 실제 수정. |
| [2bab7fb](https://github.com/manofin/fortune-oracle/commit/2bab7fb) | test: reproduce tie-count, daily follow-up topic and safety-override defects | T | 동률·주제 이탈·안전 문구 덮어쓰기의 실패 재현 테스트 선행 추가. |
| [cfb31ca](https://github.com/manofin/fortune-oracle/commit/cfb31ca) | Add click experiment decision protocol and aggregate report | F | 가격 클릭 실험 판단 규칙과 집계 보고 추가. |
| [2cf9d91](https://github.com/manofin/fortune-oracle/commit/2cf9d91) | Document pre-launch trust and refund policies | D | 판매 전 신뢰·환불 정책 문서. |
| [ca1f3f7](https://github.com/manofin/fortune-oracle/commit/ca1f3f7) | Make paged navigation controls look tappable | R | 페이지 버튼이 일반 텍스트처럼 보이는 조작 인지 문제 개선. |
| [9c75a25](https://github.com/manofin/fortune-oracle/commit/9c75a25) | Read every view one page at a time | F | 모든 읽기를 한 페이지씩 넘기는 모드 추가. |
| [11554c6](https://github.com/manofin/fortune-oracle/commit/11554c6) | Unify share card brand and regroup daily card by Gestalt zones | R | 공유 브랜드 통일과 통합 accent가 일진 영역으로 번지는 CSS 범위 수정. |
| [cf7eb7f](https://github.com/manofin/fortune-oracle/commit/cf7eb7f) | Hide the full birth form until a visitor opens it | F | 사용자가 열 때까지 전체 출생 입력 폼을 접는 제품 흐름 변경. |
| [4e024b9](https://github.com/manofin/fortune-oracle/commit/4e024b9) | feat(daily): 십신·지지 오행 관계·출생 일지 충합으로 해볼 일 다양화 | F | 일진 행동을 십신·오행·일지 충합으로 다양화. |
| [b5597bf](https://github.com/manofin/fortune-oracle/commit/b5597bf) | Vary free daily actions using calculated pillars | F | 계산 간지별 일진 행동 변형 추가. |
| [bbde80a](https://github.com/manofin/fortune-oracle/commit/bbde80a) | 무료 원국에 십성·납음·십이운성과 귀인 배치 추가 | F | 무료 원국 십성·납음·십이운성·귀인 추가. |
| [71bdf3c](https://github.com/manofin/fortune-oracle/commit/71bdf3c) | docs: 대표 상품 경계와 정밀 풀이 서장 규칙 기록 (#20) | D | 대표 상품 및 서장 범위 규칙 기록. |
| [f5ce721](https://github.com/manofin/fortune-oracle/commit/f5ce721) | feat(web): /samples를 대표 상품 「정밀 풀이 · 한 주제」 하나로 (#20) | F | 대표 상품을 한 주제 풀이 하나로 변경; 폐지 라벨 복원 계약 포함. |
| [de4f027](https://github.com/manofin/fortune-oracle/commit/de4f027) | feat(web): 관심 주제에서 서양 점성술·자미두수 상세 제외 (#20) | F | 대표 상품 관심 주제 허용 목록에서 western/ziwei 제거. |
| [58c65ef](https://github.com/manofin/fortune-oracle/commit/58c65ef) | feat(web): 서장을 읽는 중에만 「질문 하나 풀이」 제안 (#20) | F | 질문 하나 상품 제안을 서장 열람 중에만 표시. |
| [77ae7c6](https://github.com/manofin/fortune-oracle/commit/77ae7c6) | feat(web): 정밀 풀이 1장을 무료 풀이와 다른 서장으로 (#20) | R | 유료 서장이 무료 통합 첫 장을 재사용하던 범위 혼동을 전용 서장으로 수정. |
| [68839e9](https://github.com/manofin/fortune-oracle/commit/68839e9) | feat(web): one-question entry wizard on the home CTA | F | 홈 질문형 입력 wizard 추가. |
| [4cd8f15](https://github.com/manofin/fortune-oracle/commit/4cd8f15) | docs: 홈 정밀 풀이 요약 카드 규칙 기록 (#18) | D | 홈 유료 안내 요약 카드 규칙 문서. |
| [549ca3f](https://github.com/manofin/fortune-oracle/commit/549ca3f) | feat(web): 정밀 풀이 안내를 요약 카드 한 장으로 접기 (#18) | F | 홈 유료 안내 6카드를 한 장으로 접는 제품 디자인 변경. |
| [5ad9ad9](https://github.com/manofin/fortune-oracle/commit/5ad9ad9) | Keep empty Ming palace readings within the free chart boundary | R | 공궁 차성 정보의 무료 응답 유출·빈 대운 결과 예외 수정. 아래 속성 보강. |
| [e2aa838](https://github.com/manofin/fortune-oracle/commit/e2aa838) | Project free chart responses before JSON serialization | R | 브라우저에서 숨기는 대신 직렬화 전 무료 범위만 반환. 아래 속성 보강. |
| [25c25e8](https://github.com/manofin/fortune-oracle/commit/25c25e8) | feat: prepare commercial web release (Skyfield Vedic, drop plugin, LICENSE, privacy guard) | F | 천문 백엔드 교체·플러그인 제거·라이선스·운영 개인정보 설정 강제. |
| [2296503](https://github.com/manofin/fortune-oracle/commit/2296503) | docs(web): 자미두수 현재 대한 나이 기준(iztro 허세) 명시 (ZW12-01) | D | 현재 대한 허세 기준을 문서화. |
| [7740607](https://github.com/manofin/fortune-oracle/commit/7740607) | feat(web): 자미두수 12궁 생활 영역 계산·화면 연결 (이슈 #20 후속) | F | 자미두수 12궁 보고서와 웹 표시 최초 연결. |
| [22a6a00](https://github.com/manofin/fortune-oracle/commit/22a6a00) | feat(web): 월운 목록과 이번 달 줄에 천간 오행을 함께 표시 | F | 월운 행과 현재 월에 천간 오행 표시 추가. |
| [a827a93](https://github.com/manofin/fortune-oracle/commit/a827a93) | feat(web): 세운과 12개월 월운을 팔자 화면에 연결 (이슈 #20 후속) | F | 정밀 세운·12개월 월운 계산 및 웹 표시 추가. |
| [ef45a29](https://github.com/manofin/fortune-oracle/commit/ef45a29) | feat(web): 대운 타임라인과 십이신살 표식을 팔자 화면에 연결 | F | 정밀 대운 타임라인과 십이신살 표시 추가. |
| [a600a0c](https://github.com/manofin/fortune-oracle/commit/a600a0c) | feat(web): allow x and threads channel markers; keep friend out of price tests | F | 채널 허용값 확장·지인 유입을 가격 실험에서 제외하는 정책. |
| [58ba812](https://github.com/manofin/fortune-oracle/commit/58ba812) | copy(web): say the hypothetical price is under test and not charged | R | 가설 가격이 실제 청구로 오인되지 않도록 문구 수정. |
| [8d7a9b5](https://github.com/manofin/fortune-oracle/commit/8d7a9b5) | feat(web): record an allowlisted entry channel marker (?c=) | F | 허용 목록 기반 유입 채널 집계 추가. |
| [961be5c](https://github.com/manofin/fortune-oracle/commit/961be5c) | Add web privacy policy page with operator info placeholders | F | 개인정보 페이지·환경 설정·미기재 표시 추가 및 보존 기간 설명 정정. |
| [7af763d](https://github.com/manofin/fortune-oracle/commit/7af763d) | feat(web): mark the free/paid boundary and the payment notice (issue #13) | F | 무료/잠김 구간과 결제 전 안내·약관 페이지 추가. |
| [f225c28](https://github.com/manofin/fortune-oracle/commit/f225c28) | test(web): install brotli so the woff2 font checks can read their files | T | woff2 테스트에 필요한 누락 Brotli 의존성 추가. |
| [e9bae96](https://github.com/manofin/fortune-oracle/commit/e9bae96) | test(web): park the last line above the bottom bar and capture the share page | T | 하단 바가 마지막 줄을 가리지 않는지와 공유 페이지 캡처 검사 보강. |
| [420c47c](https://github.com/manofin/fortune-oracle/commit/420c47c) | test(web): cover the list-layout fallback when a server has no story payload | T | 구형 서버 응답의 story 부재 fallback 브라우저 검사 추가. |
| [69fe97e](https://github.com/manofin/fortune-oracle/commit/69fe97e) | feat(web): long-report reading flow for phones (issue #12) | F | 장별 읽기·진행률·위치 저장·용어 풀이 추가. |
| [b1a26f7](https://github.com/manofin/fortune-oracle/commit/b1a26f7) | feat(fortune): read the natal report as a story (issue #11) | F | 이야기형 보고서 추가에 중복 문단·체계 반복 호명 정리도 포함. |
| [355ca66](https://github.com/manofin/fortune-oracle/commit/355ca66) | Show evidence for natal branch markers and refine reading copy | F | 신살 근거 기능 추가와 trace/생활 문구 정리 혼합. |
| [e6978f4](https://github.com/manofin/fortune-oracle/commit/e6978f4) | Refine Fortune Oracle reading and sample layouts for mobile and desktop | R | 모바일·데스크톱 풀이와 샘플 레이아웃 개선. |
| [fef5e35](https://github.com/manofin/fortune-oracle/commit/fef5e35) | test: compare every displayed keyword with shared canvas | T | 표시한 모든 키워드를 공유 canvas와 대조하도록 검사 보강. |
| [2cd5125](https://github.com/manofin/fortune-oracle/commit/2cd5125) | design: refine Oracle reading and form layouts | R | 입력 폼·풀이 카드 레이아웃 개선. |
| [ba7fefb](https://github.com/manofin/fortune-oracle/commit/ba7fefb) | Verify three browser engines and defer chart resize rendering | R | WebKit ResizeObserver 렌더 루프를 다음 프레임으로 지연; 3엔진 검사 추가. |
| [f7288f3](https://github.com/manofin/fortune-oracle/commit/f7288f3) | Wait for captured deletion response in browser regression | T | 삭제 응답 캡처 전에 단언하던 브라우저 검사 race 수정. |
| [8bc7f93](https://github.com/manofin/fortune-oracle/commit/8bc7f93) | Quote astronomy installer command as a YAML block | T | 천문 설치 명령을 YAML block으로 바꿔 workflow 구문 수정. |
| [3b9d75c](https://github.com/manofin/fortune-oracle/commit/3b9d75c) | Improve mobile sample reading and keyboard navigation | R | 모바일 샘플 읽기·키보드 조작 개선. |
| [e5783b2](https://github.com/manofin/fortune-oracle/commit/e5783b2) | Separate verified-session limits and preserve HTTP error headers | R | 검증 세션/유입 제한을 분리하고 Retry-After 등 HTTP 오류 헤더 보존. |
| [2709268](https://github.com/manofin/fortune-oracle/commit/2709268) | Run reproducible offline core and isolated astronomy checks | T | 오프라인 core와 격리 천문 검사의 실행 환경 재현성 개선. |
| [76fbf5c](https://github.com/manofin/fortune-oracle/commit/76fbf5c) | Guard all introduced Git history before public pushes | T | 새로 유입되는 Git 이력 전체를 공개 검사하도록 보강. |
| [c1ce2f1](https://github.com/manofin/fortune-oracle/commit/c1ce2f1) | feat: support validated Korean lunar birth dates | F | 검증한 한국 음력 생일 입력·양력 변환 추가. |
| [103cea0](https://github.com/manofin/fortune-oracle/commit/103cea0) | Show basic reading guidance before expanding evidence | F | 상세 근거를 펴기 전 행동·주의 안내가 보이는 기본 UI 추가. |
| [05460a0](https://github.com/manofin/fortune-oracle/commit/05460a0) | Address reading review with concise channel output and D-day fixes | R | D-day 단일 행동/원문 보존·입력 변경 중 늦은 응답 및 채널 출력 수정. |
| [587ab85](https://github.com/manofin/fortune-oracle/commit/587ab85) | Improve Korean basic reading structure and add review samples | R | 기본 한국어 풀이 구조·문구 및 검토 샘플 개선. |
| [2f10b1e](https://github.com/manofin/fortune-oracle/commit/2f10b1e) | Document the canonical public development repository | D | 공개 개발 저장소 경로·원격 안내 정리. |
| [afb707b](https://github.com/manofin/fortune-oracle/commit/afb707b) | Prepare standalone public source snapshot | S | 공개 최초 스냅샷. 그 이전 수정의 원인·완전한 이력은 범위 밖. |

### 이번에 강화한 두 회귀 유형

- **별자리 내부 각도 표시 (`4aaca8a`)**: [astro_method_card 테스트](../../plugins/tests/test_fortune_oracle_astro_method_card.py)의 `test_generated_and_finite_grid_positions_never_round_into_the_next_sign`을 추가했다. 소수 1·2자리 각각 `[0, 30)`의 0.001도 격자 30,000개를 전수 확인하고, 고정 seed의 실수 2,000개와 `nextafter(30, 0)`를 더했다. 표시값이 30도 미만이며 단조 증가하고, 일반 반올림은 반 단위·말줄임으로 경계를 표시한 값은 한 단위 이내인지 검사한다. 유효 입력 범위의 표시 불변조건이며 천체 위치 계산 자체의 정확성을 증명하는 검사는 아니다. 공개 부모 커밋의 실제 `WesternPlanet.format_kr()`가 `태양 양자리 30.0°`, 현재가 `태양 양자리 29.9…°`를 반환하는 구체적 회귀도 대조했다.
- **무료 응답의 정보 격리 (`e2aa838`, `5ad9ad9`)**: [web_chart_boundary 테스트](../../tests/test_fortune_oracle_web_chart_boundary.py)에 `test_generated_free_period_projection_ignores_private_fields_and_row_order`와 `test_generated_ming_projection_cannot_leak_borrowed_or_other_palace_readings`를 추가했다. 대운·월운 각각 12개 현재 인덱스와 미선택 × 8개 생성 순서/비공개 필드 변형으로 208개, 명궁 12개 행 위치 × 주성 유무 × 8변형으로 192개를 검사한다. 허용된 현재 구간/명궁만 남고, 비공개 필드·유료 본문 변경과 행 순서가 출력에 영향을 주지 않으며 입력을 변형하지 않아야 한다. 선택 인덱스는 별도 기대값으로 확인하고, 출력 불변성은 깨끗한 입력과의 변형 관계로 확인한다. 모든 JSON이나 12! 순열을 전수 검사한 것은 아니다. 공궁 검사는 공개 `5ad9ad9^`의 실제 projection에 연결하면 출력 불변 assertion이 실패한다. 기존 HTTP 예제 회귀는 유지했다.

두 테스트 파일을 함께 실행한 결과는 **28 passed**다. 새 생산 코드 수정은 없으며, 새 테스트가 현재 구현에서 드러낸 추가 반례도 없다. 다음 명령으로 재실행할 수 있다.

```bash
.venv/bin/python -m pytest \
  plugins/tests/test_fortune_oracle_astro_method_card.py \
  tests/test_fortune_oracle_web_chart_boundary.py -q
```

### 기존 검사와 추가로 남은 항목

추가 분류의 **R 33개 중 위 3개 커밋이 두 회귀 유형의 신규 속성 검사 대상**이다. 나머지 30개를 이번에 새 속성으로 전환했다고 세지 않는다. 기존 `cf1c329`의 [natal_summary](../../tests/test_fortune_oracle_natal_summary.py)는 이미 천간·십성 집합·표식·보완 문구 조합을 열거한다. 문장/카드 관련 수정은 [integrated_invariants](../../tests/integrated_invariants.py), [integrated_copy_clarity](../../tests/test_fortune_oracle_integrated_copy_clarity.py), [reading_story](../../plugins/tests/test_fortune_oracle_reading_story.py)에 기존 검사들이 있으며 각 검사의 유한 범위에 한정된다.

네트워크 한국어 오류 `7a779ec`는 [web 브라우저 검사](../../scripts/check_fortune_web_browser.py)의 저장 실패 안내 assertion, `8b97896`의 방법 카드 복원은 [integrated 브라우저 검사](../../scripts/check_fortune_web_integrated_browser.py), `ba7fefb`의 ResizeObserver 변경은 [web 브라우저 검사](../../scripts/check_fortune_web_browser.py)의 페이지 오류 수집과 관련된다. 이 절 작성에서 이 브라우저 묶음을 다시 실행하지 않았고, 모든 브라우저 이벤트 순서가 보장된다고 주장하지 않는다. 요청 제한 수정 `e5783b2`의 현재 근거는 [web_request_limits](../../tests/test_fortune_oracle_web_request_limits.py)이며 해당 강화 결과는 앞 절의 별도 검증 기록을 따른다.

남은 검토 목록은 다음과 같다.

1. **기능·정책 F 45개에 섞인 세부 수정**: 이번에는 제목·본문·변경 경로로 주성격을 분류했다. 예를 들어 `059a247`의 유료 격국 격리, `25c25e8`의 천문 백엔드 전환, `355ca66`의 trace 정리, `b1a26f7`의 문단 중복 제거를 완전한 독립 속성 증명으로 바꾸지는 않았다.
2. **이번 신규 속성 검사 밖의 R 30개**: `f3b2525`, `e7f0f40`, `faa989e`, `3b25550`, `7a779ec`, `7834227`, `3850215`, `eb720cb`, `9036fc5`, `e319465`, `8d53a7d`, `a3f5d41`, `637a285`, `cf1c329`, `f665c99`, `99525de`, `8b97896`, `50098b3`, `08b7361`, `ca1f3f7`, `11554c6`, `77ae7c6`, `58ba812`, `e6978f4`, `2cd5125`, `ba7fefb`, `3b9d75c`, `e5783b2`, `05460a0`, `587ab85`. 기존 예제·전수·브라우저 검사가 있는 항목과 없는 세부 조건을 구분해 추가 검토할 수 있다.
3. **검증·도구 T 13개와 문서 D 9개**: CI 설치, YAML, 테스트 동기화, 평가·문서 내용의 변화다. 제품 계산의 버그 수나 새 생성형 테스트 수로 합산하지 않았다. 과거 브라우저/CI 환경의 실제 실패를 전부 재현하지 않았다.
4. **공개 스냅샷 경계와 병합 커밋**: 최초 스냅샷 이전 비공개 이력 및 이 집계에서 제외한 merge commit 자체의 충돌 해결은 이번 132개 목록의 보장 범위 밖이다.

따라서 공개 비병합 커밋의 **목록 분류는 132/132개**, 모든 역사적 버그의 재현·속성화·증명은 미완료로 구분한다.
