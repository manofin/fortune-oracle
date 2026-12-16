# 2027 신년 리포트 PDF (MONEY-02)

`scripts/build_harujido_newyear_pdf.py`는 프로필 하나로 A4 PDF 한 부를 로컬에서 만든다. 웹 서버, 결제, 외부 모델을 호출하지 않고 프로필을 저장하지 않는다. 판매 절차와 개인정보 처리 방식은 MONEY-03에서 따로 정한다.

## 구성

| 부 | 계산 체계 | 내용 |
| --- | --- | --- |
| 1부 성향 | 사주·자미두수·서양 점성술·베딕 점성술·기문둔갑 | 통합 성향 리포트(`build_integrated_report`)의 한 줄 결론, 체계별 계산 기준, 기질·관계·일·학습·자원 관리 네 장. 문단마다 서버가 붙인 체계 표시(`paragraph_blocks`)로 배지와 왼쪽 선을 그린다. |
| 2부 시기 | 사주 | 현재 대운과 대운 표, 해당 연도 세운(입춘~다음 입춘 전날), 절기로 나눈 열두 달의 간지·십성·핵심 실천, 실천 기록장 |

성향은 출생 순간의 배치로 읽고 날짜에 따라 바뀌지 않는다. 시기는 사주만으로 계산한다. 다섯 체계를 나란히 놓는 것은 **교차 해석**이며, 결과를 맞춰 정답을 가리는 검증이 아니다.

## 실행

```bash
export HARUJIDO_EPHEMERIS_PATH=/path/to/de440s.bsp   # docs/PUBLIC_SETUP.md의 검증 절차를 따른 파일
python scripts/build_harujido_newyear_pdf.py --profile profile.json --output report.pdf [--html report.html] [--year 2027]
```

`profile.json`: `{"name": "하루", "birth_date": "YYYY-MM-DD", "birth_time": "HH:MM", "gender": "female", "timezone": "Asia/Seoul", "latitude": 37.57, "longitude": 126.98}`. 이름은 20자 이하이며 생략하면 "읽는 분"으로 적는다. Python 의존성은 `web/requirements-integrated.txt`와 Playwright Chromium이다.

종료 코드와 출력:

- `0`: PDF 작성. 표준 출력에 쪽수·바이트·계산된 체계 수·짧은 연결 문장 반복 수를 JSON 한 줄로 적는다.
- `2` (`REFUSED`): 출생 시각 없음(`unknown_time` 포함), 성별이 `male`/`female`이 아님, 음력 입력, 다섯 체계 중 하나라도 계산되지 않음(천체력·Skyfield 미설치 등), 대운·세운 계산 실패. 메시지에 입력값을 되풀이하지 않는다.
- `3` (`BLOCKED`): 문서에 출생일·출생시각 원문이 있거나, `교차 검증` 표현이 있거나, 30자 이상 문장이 두 번 이상 나오거나, 쪽수가 `--min-pages`~`--max-pages`(기본 12~16) 밖이다.

## 문장 반복과 분량

같은 문단은 한 번만 싣는다. 장마다 붙는 엔진의 `계산 범위:` 문장은 체계별 계산 기준 쪽에 한 번만 둔다. 같은 십성이 다시 오는 달은 앞 달의 실천을 이어 가도록 적고 같은 문장을 다시 쓰지 않는다. 분량을 맞추려고 문장을 덧붙이지 않는다. 엔진 문단 끝의 짧은 연결 문장(예: "그래서 ‘탐구’ 쪽으로 봐요.")은 서로 다른 문단 안에서 반복될 수 있으며, 그 개수를 실행 결과에 따로 적는다.

## 한계

- 글꼴은 저장소의 Noto Sans/Serif CJK KR(OFL)을 쓴다. Chromium은 이 CFF 기반 OTF를 PDF 안에 Type 3 글꼴로 넣는다. 화면 표시와 텍스트 추출은 확인했지만, 인쇄소 납품용 PDF/A나 글꼴 서브셋 요건은 확인하지 않았다.
- 절기 시각은 엔진과 같이 UTC+8 표 기준이며 실제 절입일과 하루 차이가 날 수 있다. 진태양시 보정은 하지 않는다.
- 대운·세운·월운 문장은 십성별 고정 문장이다. 사람이 읽어 보는 평가는 아직 하지 않았다.
