---
version: alpha
name: 하루지도
description: 한국어 모바일 풀이를 위한 한지·먹녹·숲녹색 디자인 기준
colors:
  light:
    paper: "#f6f4ed"
    white: "#fffdf7"
    ink: "#192f29"
    green: "#174d3d"
    muted: "#53675c"
    line: "#c9cfc2"
    accent: "#a6422d"
    soft: "#e8ede3"
    control: "#748374"
    on-green: "#fffdf5"
    chart-down: "#35577a"
    dock-bg: "#e7e2d5"
    bazi: {accent: "#b4442a", bg: "#fcebe5", ink: "#8c2a14", border: "#b5523a"}
    ziwei: {accent: "#7a4fa8", bg: "#f3edf9", ink: "#5b3487", border: "#8a68b2"}
    western: {accent: "#2f5fae", bg: "#ebf1fa", ink: "#1f4a8f", border: "#5b7fbf"}
    vedic: {accent: "#a07a00", bg: "#fcf5d8", ink: "#6e5600", border: "#9c7c10"}
    qimen: {accent: "#1f7f76", bg: "#e5f4f1", ink: "#145e57", border: "#3d8c82"}
  dark:
    paper: "#17231f"
    white: "#202f29"
    ink: "#f0f1e7"
    green: "#a3d5b8"
    muted: "#b4c4b7"
    line: "#4a5d50"
    accent: "#ffab8e"
    soft: "#2c3e34"
    control: "#819789"
    on-green: "#142c21"
    chart-down: "#9bcaff"
    dock-bg: "#0e1714"
    bazi: {accent: "#f2806a", bg: "#36211d", ink: "#ffb8a6", border: "#c0624e"}
    ziwei: {accent: "#c4a0f0", bg: "#2b2436", ink: "#ddc8fa", border: "#8e6fb8"}
    western: {accent: "#86b0f5", bg: "#1d2a3b", ink: "#bcd3fb", border: "#5f84bf"}
    vedic: {accent: "#f0c43a", bg: "#302b14", ink: "#f8dc84", border: "#b0921e"}
    qimen: {accent: "#6fd0c3", bg: "#18302d", ink: "#a6e6dc", border: "#4c9a90"}
  primary: "{colors.light.green}"
  elements:
    wood: "#34734f"
    fire: "#a64835"
    earth: "#80602b"
    metal: "#52646b"
    water: "#35577a"
  hero-sample:
    table-rule: "#507166"
    ink: "#fff9e9"
    bg: "#163f33"
    caption: "#c5d8c8"
    pillar-label: "#bbd1c2"
    glyph: "#fbefcf"
    glyph-reading: "#d5dcca"
    fire: "#f7b399"
    earth: "#e8c281"
  pillar-divider: "#ffffff45"
  dialog-backdrop: "#10241cca"
typography:
  ui:
    fontFamily: 'Pretendard, -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", sans-serif'
  ideographs:
    fontFamily: "Pretendard, serif"
  headline-display:
    fontWeight: 770
    lineHeight: 1.06
    letterSpacing: "-.068em"
  heading:
    lineHeight: 1.2
    letterSpacing: "-.045em"
  paragraph:
    lineHeight: 1.55
  daily-body:
    fontSize: "1rem"
    lineHeight: 1.6
  long-body:
    fontSize: "1rem"
    lineHeight: 1.75
  small:
    fontSize: ".875rem"
  cross-summary:
    fontSize: "18px"
    fontWeight: 620
    lineHeight: 1.6
spacing:
  side: "clamp(1rem, 4vw, 3.5rem)"
  read-measure: "40rem"
  read-cta-space: "0px"
  touch-target: "44px"
  toc-row: "48px"
  badge-gap: "6px"
  badge-gap-narrow: "4px"
rounded:
  system-badge: "4px"
  toc-row: "8px"
  cross-summary: "10px"
  daily-practice: ".6rem"
  pill: "999px"
components:
  primary-button:
    backgroundColor: "{colors.light.green}"
    textColor: "{colors.light.on-green}"
    height: "46px"
  toc-row:
    backgroundColor: "{colors.light.white}"
    textColor: "{colors.light.ink}"
    rounded: "{rounded.toc-row}"
    height: "{spacing.toc-row}"
  cross-summary:
    backgroundColor: "{colors.light.white}"
    textColor: "{colors.light.ink}"
    typography: "{typography.cross-summary}"
    rounded: "{rounded.cross-summary}"
---

# 하루지도 디자인 가이드

## Authority / Single Source of Truth (정본 선언)

**시각 디자인·색상 토큰·다크모드·타이포그래피·여백·레이아웃·명암 대비·접근성(#25 비색상 표식 포함)·AI 느낌 제거 규칙의 유일한 정본(Single Source of Truth)은 저장소 루트의 `DESIGN.md`이다.**

과거 PR 본문·리뷰 기록·다른 문서와 이 문서가 어긋나면 **`DESIGN.md`와 실행 코드/자동화 테스트를 우선한다.** 시각 규칙을 바꿀 때 규칙을 적는 문서는 `DESIGN.md` 한 곳만 수정하고, 실행 코드와 자동화 테스트를 함께 맞춘다.

서버 API 경계의 정본은 [chart_boundary.py](web/harujido_web/chart_boundary.py), 무료·유료 상품 범위의 정본은 [제품 명세](docs/HARUJIDO_PRODUCT_SPEC.md), 법무·환불의 정본은 [판매 전 신뢰 정책](docs/TRUST_AND_REFUND_POLICY.md)이다. 웹 화면의 구조·흐름·회귀 검증 범위는 [웹 화면 구성과 검증](docs/WEB_DESIGN.md)에서 확인한다.

## Overview

한지 바탕, 먹녹 글자, 숲색 주요 버튼, 오방색 나침반로 종이 해설집처럼 차분하게 읽히는 화면을 만든다. 날짜와 키워드, 입력한 사실과 계산 근거, 일상에서 참고할 해석이 한눈에 구분되어야 한다. 첫 시선은 일일 키워드나 통합 리포트의 `교차 요약`처럼 화면마다 한 곳에 모은다.

## Colors

- `light`와 `dark`의 기본 키는 [style.css](web/harujido_web/static/style.css)와 [theme-dark.css](web/harujido_web/static/theme-dark.css)의 `--paper`, `--white`, `--ink`, `--green`, `--muted`, `--line`, `--accent`, `--soft`, `--control`, `--on-green`, `--chart-down`, `--dock-bg`에 대응한다. `--white`는 테마별 문서 바탕이다. `--line`은 장식 구분선이고 `--control`은 구분 자체가 중요한 입력·버튼 윤곽에 쓴다. 주홍 `--accent`는 포커스·핵심 강조선처럼 면적이 작은 곳에 쓴다.
- `--dock-bg`는 모바일 하단 메뉴 바(`#bottom-menu`) 전용 표면색이다. 라이트 모드에서는 한지를 한 톤 짙게 낮춘 `#e7e2d5`, 다크 모드에서는 먹녹을 가라앉힌 `#0e1714`를 쓴다. 메뉴 바를 `--paper` 배경, `--white` 풀이 카드, `--soft` 패널과 구분해 풀이 카드가 먼저 눈에 들어오게 한다.
- 처음에는 기기의 `prefers-color-scheme`을 따른다. 헤더 오른쪽의 달 버튼을 누르면 다크 모드로, 해 버튼을 누르면 라이트 모드로 바뀐다. 직접 고른 모드는 같은 브라우저의 다른 페이지와 탭에도 적용한다. 입력 컨트롤의 `color-scheme`, 상단 바 색상, 엠블렘, 파비콘도 함께 바꾼다. `--paper` → `--white` → `--soft` 순으로 면의 명도를 높이고, 테마마다 본문·강조색과 대비를 확인한다. 새 화면의 넓은 면과 일반 텍스트에는 브랜드 색조가 있는 토큰을 쓰고, 필터 반전과 네온 발광은 피한다.
- 체계별 색은 `--sys-<체계>-accent`, `-bg`, `-ink`, `-border` 네 값으로 한 벌이다. 사주(`bazi`)는 테라코타, 자미(`ziwei`)는 자수정, 점성술(`western`)은 사파이어, 베딕(`vedic`)은 사프란, 기문(`qimen`)은 비취다. 양쪽 테마에서 사주와 베딕의 색조 차이를 유지하고, 색을 구별하기 어려워도 이름으로 식별할 수 있게 한다. 통합 리포트의 출생 시각 기문국 근거에 비취색을 쓴다.
- `elements`는 두 테마가 공유하는 `--wood`, `--fire`, `--earth`, `--metal`, `--water`다. 명식과 오행 표에는 한글·한자 또는 오행 이름을 함께 표시한다. `hero-sample`, `pillar-divider`, `dialog-backdrop`은 메인 CSS에서 해당 요소에만 쓰는 색이다. 샘플 페이지는 [samples.css](web/harujido_web/static/samples.css)의 자체 면색과 테두리로 같은 브랜드를 이어 간다.

### 명암 대비

- 밝은 테마와 어두운 테마에서 일반 본문·배지·보조 설명·플레이스홀더·용어 링크는 실제 바탕 대비 **4.5:1 이상**으로 표시한다. 긴 본문은 7:1 이상을 목표로 한다. 큰 글자, 상태를 식별하는 아이콘·입력/버튼 경계·좌측 강조선·포커스 표식은 인접 면 대비 **3:1 이상**으로 표시한다. 장식 구분선은 `--line`을 사용한다.
- 다섯 체계의 `ink`는 각 `bg`와 `--white` 위에서 4.5:1 이상, `accent`·`border`는 각 `bg`와 `--paper` 위에서 3:1 이상을 확인한다. 실제 문단도 확인한다. 본문과 용어 링크는 틴트 면, 배지 글자와 테두리는 배지 배경, 좌측 선은 틴트와 바깥 면에서 각각 대비를 잰다.

## Typography

- 모든 페이지는 같은 출처의 `fonts.css`를 사용한다. 브라우저는 `unicode-range`에 따라 화면에 쓰인 글자에 해당하는 WOFF2만 받는다. 익명 홈의 문구와 예시 명식의 한자는 `pretendard-core.woff2`에 담는다. 나머지 KS X 1001 음절, 드문 현대 한글 음절, 자모, 풀이용 한자는 별도 파일에 담아 현대 한글 11,172자를 모두 지원한다. 한자 글리프는 Noto Sans CJK KR에서 가져온다. 모든 서브셋에 `font-display: swap`을 적용하고 메인 화면은 `font-synthesis: none`을 유지한다.
- 메인 입력란과 기본 풀이 본문에는 `1rem`을 쓴다. 짧은 해석·실천·주의 문장은 행간 `1.6`, 원문·통합 풀이·기본 풀이 계산 근거는 `1.75`다. 일일 카드의 계산 근거는 `35rem` 이하에서만 `1.65`를 쓴다. 주요 입력 라벨과 도움말에는 `--small`(`.875rem`) 이상을 쓰고, 기본 풀이 상세와 긴 원문은 `--read-measure`(`40rem`)로 읽기 폭을 제한한다.
- 홈 제목 크기는 `clamp(2.6rem, 5.4vw, 4.7rem)`, `35rem` 이하에서는 `clamp(2.4rem, 9.6vw, 3.3rem)`이다. 제목은 `text-wrap: balance`로 줄을 고르고, 기본 한국어 본문은 `word-break: keep-all`과 `overflow-wrap: anywhere`로 배치한다. 날짜·도수·지수·가격처럼 나란히 읽는 숫자는 `tabular-nums`를 쓴다. 본문을 작은 글자나 말줄임으로 줄여 정해진 높이에 끼워 맞추지 않는다.

### 첫 화면 전송량

“첫 화면 예산 300KB 안팎”에서 출발해 300 KiB에 2.5% 반올림 여유를 더한 307.5 KiB를 상한으로 정한다. 계산식은 `int(300 * 1024 * 1.025) = 314,880 B`이다. [Issue #12](https://github.com/manofin/fortune-oracle/issues/12)

- 정적 자산 검사에서는 gzip으로 압축한 텍스트 자산에 120 KiB(122,880 B), `pretendard-core.woff2`에 140 KiB(143,360 B) 상한을 각각 적용한다.
- 익명 첫 방문(`/`) 콜드 로드는 총 전송량이 314,880 B 이하여야 한다. 글꼴은 `pretendard-core.woff2`만 로드해야 하며 외부 요청은 0건이어야 한다. 하나라도 어기면 검사는 실패한다.
- 희귀 별명(`힣뷁`) 재방문 콜드 로드는 필요한 글꼴 청크만 선택 로드하고, 제목의 모든 글자를 자체 호스팅 글꼴로 렌더링하며, 외부 요청 0건을 충족해야 통과한다. 총 전송량은 참고 수치로 기록하고, 400 KiB(409,600 B)를 초과하면 전송량 증가를 알아볼 수 있도록 표준 오류에 비차단 경고를 출력한다.

글꼴이나 문구를 바꿀 때는 `scripts/check_harujido_web_font_budget_browser.py`로 두 시나리오를 캐시가 빈 Chromium에서 확인한다. 측정에는 문서·정적 파일·API 응답이 모두 들어간다.

## Layout

- 좁은 화면은 왼쪽으로 정렬한 한 열을 기본으로 한다. 홈의 입력·풀이 배치는 `60rem` 이하, 예시·소개 배치는 `45rem` 이하에서 한 열로 전환한다. 홈 입력 창의 시진과 주요 도시는 같은 4열 버튼 격자를 쓴다. 외곽 좌우 여백은 `--side`를 쓰고, 같은 역할의 형제 간격은 `gap`, 묶음 사이의 간격은 `margin`으로 잡는다. 소제목은 바로 아래 문단에 더 가깝게 붙인다.
- 일일 풀이에는 세 묶음을 둔다. 날짜·키워드·일진·해석이 첫 초점이고, `실천 제안`과 `주의할 점`은 함께 하나의 `--soft` 면에 들어간다. 해석 지수·근거 펼치기·공유는 보조색으로 아래에 둔다. 세 묶음은 여백으로 구분하고 키워드 영역에는 왼쪽 강조선을 넣지 않는다. 좁은 폭의 상세에서는 소제목과 첫 구절을 한 줄에서 시작할 수 있게 하고 음절 단위 줄바꿈을 허용한다. 제목·문단의 DOM과 근거 묶음별 줄 구분은 유지한다.
- 45rem 이하의 풀이 화면은 `오늘 · 내 성향 · 궁합 · 더보기` 하단 메뉴를 쓴다. 더보기는 하단 시트로 열리고, 선택한 탭의 아이콘에 녹색 배경을 표시한다. iOS의 `safe-area-inset-bottom`만큼 메뉴와 시트에 여백을 둔다. 입력이나 가상 키보드가 활성화되면 하단 메뉴를 숨긴다. 내 성향의 `#read-cta`는 모바일에서 장 넘기기 바로 아래 본문에 놓인다.
- `#bottom-menu`는 `--dock-bg` 표면색, `1px solid var(--control)` 상단 경계선, 위쪽 그림자로 두 테마에서 본문과 뚜렷하게 구분한다. 라이트 모드에는 `0 -4px 16px rgb(25 47 41 / 10%)`, 다크 모드에는 `0 -6px 18px rgb(0 0 0 / 38%)` 그림자를 쓴다.
- 긴 리포트는 결론부터, 계산 근거는 뒤에서 필요할 때 펼쳐 읽게 한다. 통합 리포트의 `풀이에 사용한 체계`는 장 탐색과 용어 모음 뒤에 접힌 행으로 둔다. 낮거나 좁은 화면에서도 대화상자 내부를 스크롤하고 마지막 조작까지 도달할 수 있어야 한다.

## Elevation & Depth

구분이 필요하면 여백 → `--line` 1px 선 → `--soft` 면 → 독립 카드 순으로 필요한 만큼만 쓴다. 신살의 활용 제안처럼 함께 읽는 문장은 옅은 면으로 묶는다. 그림자는 독립적인 초점을 드러내는 데만 쓰고, 다크모드에선 면의 명도와 선을 먼저 활용한다.

통합 리포트의 첫 화면(`#reading-lead`)은 카드 하나로 둔다. 테마별 `--white`, 1px `--line` 테두리, 숲색 4px 좌측 선, `10px` 모서리를 이 카드에 쓰고, 그림자는 라이트 `0 6px 18px rgb(25 47 41 / 12%)`, 다크 `0 6px 18px rgb(0 0 0 / 38%)`다. 카드 맨 위에 `한 줄 요약` 머리말과 결론을 둔다. 일주가 확인되면 바로 아래에 `나만의 사실` 한 문장을 두고 390×844px에서도 하단 메뉴 위에 보이게 한다. 장별 결과를 짚는 문장을 잇고, 같은 카드에서 `교차 요약 보기`를 펼치면 체계별 요약과 입력·계산·해석 안내를 읽을 수 있다. 아래 체계별 문단에는 그림자를 두지 않는다.

닫힌 `교차 요약 보기` 행은 1px `--line` 구분선 아래에 둔다. 펼치면 `교차 요약` 머리말, 체계 배지, `18px`·굵기 `620` 본문이 카드의 바탕 위에 이어진다. `교차 요약` 본문은 줄 높이 `1.6`을 쓰고, 서버가 지정한 인용 성향 키워드를 `.cross-pole`로 강조한다. 키워드에는 체계별 `--sys-<체계>-bg` 배경, `--sys-<체계>-ink` 글자색, `--sys-<체계>-accent` 2px 밑줄, 굵기 `760`, `white-space: nowrap`을 적용한다. 동률 키워드는 각각 강조하고 연결 조사와 구분 기호는 본문 서식을 따른다. 본문 내 체계명, 상단 체계 배지, 굵은 글씨와 밑줄로 색 없이도 강조를 구분할 수 있게 한다. 강제 색상 모드의 밑줄은 `CanvasText`를 쓴다.

## Shapes

모서리에는 용도에 맞는 기존 값을 쓴다. 체계 배지는 `4px`, 목차 행은 `8px`, 교차 요약은 `10px`, 일일 실천 면은 `.6rem`이다. `읽는 중`처럼 짧은 상태 표식에는 `999px` 알약형을 쓴다.

웹 헤더와 공유 카드, OG 이미지, PDF 표지, 앱 아이콘은 [오방색 나침반 SVG](web/harujido_web/static/icons)의 큰 판을 쓴다. 헤더는 기존 크기를 유지한다. 그 밖의 40px 이하 표시와 파비콘, Apple 터치 아이콘은 눈금과 영침을 뺀 단순판을 쓴다. 다크 배경은 `#141B1E`, 라이트 배경은 `#FFFFFF`다. 다크 단순판의 북쪽 조각만 테두리 두께를 `7`로 지정한다.

## Motion & Micro-interaction

- 읽기 진행 막대는 `.12s linear`, 목차 열림 표식은 `.15s ease`, 목차 행의 배경·테두리 변화는 `.12s ease`다. 조작에 반응하는 짧은 전환을 쓰고, `prefers-reduced-motion: reduce`에서 이동을 줄인다. 섹션마다 등장 애니메이션을 반복하거나 자동 펄스를 넣지 않는다.
- 주요 입력·버튼·체크 라벨은 44px 이상의 조작 영역을 확보하고 목차 링크 높이는 48px로 둔다. 새 포인터 호버 효과는 `@media (hover: hover)`로 제한한다. 키보드 `:focus-visible`은 주홍 3px 윤곽선을 사용하고, 텍스트 선택과 링크 밑줄에서도 구분을 유지한다. 새 조작은 기본·호버·포커스·비활성·로딩 상태에서 확인한다.

## Voice & Content Strategy

- 계산값이 보여 주는 성향은 독자에게 말을 거는 현재형 해요체로 쓴다. `~쪽으로 봐요`, `~편에 가까워요`, `실천 제안`처럼 뜻이 바로 읽히는 말을 쓰고, `~나옵니다`·`여기에 가깝습니다` 같은 보고서체 합쇼체는 덜어낸다. 별명을 입력한 독자에게는 통합 리포트 요약 머리말, 장별 결과 안내, 1장 본문과 마지막 장 맺음말에서 `OO님`으로 부르고, 별명이 없으면 빈 `님` 없이 같은 온도의 문장으로 쓴다. 별명은 공유 이미지·요약·로그에 넣지 않는다. `주제였습니다`, `읽힌다는 뜻입니다`, `이 장은 ~근거를 담았습니다`, `해볼 일`처럼 작업 과정이나 글 자체를 설명하는 표현은 덜어낸다.
- 일간·시진·명궁 등 실제 계산 근거에서 출발한다. 사례는 업무 도구가 바뀌거나 대화 뒤에 메모를 남기는 장면처럼 독자가 겪을 법한 상황을 조건형으로 쓴다. 강·등불 같은 비유, 상투적인 제목, 한 문장에 이어 붙인 중점과 긴 줄표를 덜고 짧은 문장으로 쓴다. 계산의 한계와 빠진 체계의 사유는 명시한다.
- 버튼은 실행할 행동을 이름에 넣는다. 비활성·오류·빈 화면에서는 이유와 지금 할 수 있는 일을 알려 준다. 무료·유료 안내는 지금 얻는 내용에 이어 유료에서 추가되는 내용을 말한다. 가격·상품 범위·법적 안내의 문구와 조건은 제품 명세와 판매 전 신뢰 정책을 따른다.

### 풀이를 다 쓴 뒤 읽어 볼 것

초고는 독자 한 사람에게 말을 건네듯 쓴다. 퇴고할 때는 제목부터 실천 문장까지 이어 읽는다. 한 문장이 근사해도 다음 줄이 같은 말을 되풀이하면 둘 중 한 줄을 덜어낸다.

- **부사를 빼 보고, 돌려놓아 본다.** ‘다시 시계를 보니 분침은 고작 두 눈금 움직였다’에서 ‘다시’는 앞선 행동을, ‘고작’은 더 지났으리라는 기대를 전한다. ‘시간이 천천히 흘렀다’에 없던 시계도 생겼다. 하루지도에서는 독자가 기다린 시간이나 실망을 짐작해 쓰지 않는다. ‘친구가 벌써 도착했다면’처럼 짧은 말이 장면을 살리면 남긴다.
- **누가 무엇을 했는지 짚는다.** ‘먼저 골라졌어요’는 기준을 밝히고 ‘먼저 골랐어요’로 쓴다. ‘약속에 늦게 되면’은 ‘약속에 늦으면’으로 줄인다. 다만 ‘혼자 남았다’와 ‘혼자 남겨졌다’는 다른 이야기다. ‘이제 혼자 갈 수 있게 됐다’에는 전과 달라진 사정이 있다. 피동이나 ‘-게 되다’를 일괄 치환하지 않는다. 누가 했는지 모를 때는 주어도 지어내지 않는다.
- **독자가 자기 경험을 떠올릴 자리를 둔다.** ‘상대에게 세심하게 관심을 보여 주세요’보다 ‘지난번에 친구가 준비하던 일이 있다면 “그 일은 어떻게 됐어?” 하고 물어보세요’가 어울릴 때가 있다. 이때 대사는 제안이고, 친구의 사정이나 속마음은 추측하지 않는다. 이미 행동이 보이면 설명을 더 붙이지 않는다.
- **화면에서 마저 퇴고한다.** 오늘 풀이의 두 문장과 이어지는 실천·주의를 소리 내어 읽는다. 동률인 두 관점은 같은 상황에 놓아 본다. 빵집에서 늘 사던 빵부터 집는 사람과 지난번에 얼마나 남겼는지 떠올린 뒤 고르는 사람처럼 행동이 갈리는 순간을 보여 준다. 점수의 한계·개인정보·동의 문구는 줄이더라도 뜻과 책임의 주체를 보존한다.

## Components

새 화면을 설계할 때는 용도가 가장 비슷한 기존 화면과 구현을 먼저 살핀다. 여러 체계의 풀이를 한데 보여 줄 때는 통합 리포트의 `교차 요약`을 참고하고, 체계 배지의 이름과 표시 순서는 [`systemBlock()` 구현](web/harujido_web/static/reading-flow.js#L85)을 재사용한다.

### 체계 배지와 문단

| 체계 | 화면 배지 | 접근 가능한 이름과 툴팁 |
| --- | --- | --- |
| `bazi` | 사주 | 사주팔자 |
| `ziwei` | 자미 | 자미두수 |
| `western` | 점성술 | 서양 점성술 |
| `vedic` | 베딕 | 베딕 점성술 |
| `qimen` | 기문 | 기문둔갑 |

- 서버가 표시할 체계를 제공하면 화면 배지와 `aria-label`·`title`에 표의 이름을 쓴다. 320px와 390px에서 교차 요약과 복수 체계 문단의 배지를 `사주 → 자미 → 점성술 → 베딕 → 기문` 순서로 한 줄에 표시한다. 360px 이하에서는 배지의 `column-gap`을 `4px`, 좌우 패딩을 `6px`로 둔다.
- 단일 체계 문단에는 이름 배지, 체계 틴트, 4px 좌측 선을 함께 둔다. 복수 체계 문단에는 같은 순서의 배지와 중립 면·선을 사용한다. 공통 문단은 평문으로 둔다. 체계별 계산 근거 행과 방법 카드도 이름과 색을 함께 표시한다. 방법 카드·근거 행의 강조선은 4px, 펼친 체계별 해석의 강조선은 3px다.
- 통합 리포트에서 2~5장 외의 장은 풀이 문단 → `생활 장면 예시` → `실천 제안` → 맺음말 → `원국 근거` 순서로 읽는다. 장 맨 끝의 `원국 근거`(`.chapter-basis-foot`)는 조용한 각주로 두어, 체계 틴트와 4px 강조선 대신 투명 면과 2px `--line` 장식선, `13px`·행간 `1.5`·`--muted` 글자, `11px` 배지를 쓴다. 체계는 배지 이름으로 식별하고, 글자는 바탕 대비 4.5:1 이상을 유지한다. 평문 리포트도 같은 순서를 따른다.

- 통합 성향 기능을 켜면 프로필 저장 후와 재방문 시 기본 탭은 `통합 성향`이다. 다음 보기는 오늘 → 내일 → 이번 달 흐름으로 이어진다. 직접 지정한 탭으로 이동할 수 있고 기능을 끄면 오늘부터 시작한다.
- 1장 `이 리포트 읽는 법`에서 살펴본 장면과 계산에 쓴 체계 수를 안내한다. 2~5장은 `장면: 결론` 제목에 이어 체계 배지, 해당 장이 다른 장면과 갈릴 때의 안내, 생활 속 행동이나 동률 설명, 한 줄 `근거`, `해 볼 것` 순서로 읽는다. 닫힌 `근거 보기` 행에는 실제 체계 수를 적는다. 펼치면 상세 근거와 동률의 방향별 비교, 체계별 해석, 생활 장면 예시, 맺음말, 13px 원국 근거 각주가 이어진다. 각 체계는 한 번만 다루고 배지는 320px에서도 한 줄을 유지한다.
- 6장과 7장은 제목 아래에 한 줄 요약을 두고 상세 근거와 한계를 기본으로 접는다. 키보드로도 펼침 상태를 바꿀 수 있게 한다.

### 월간 차트와 해석 지수

월간 흐름의 방향에는 `▲ 상승`(`--accent`), `● 보합`(`--muted`), `▼ 하락`(`--chart-down`)을 쓴다. 막대 위에는 모양, 범례·선택 날짜·전체 날짜 목록에는 모양과 이름을 함께 표시한다. 선택한 날의 날짜와 마감 지수는 `aria-live="polite"`로 알리고, 전체 날짜 목록에서 월초부터 월말까지 날짜·마감 지수·방향을 텍스트로 읽을 수 있게 한다. 해석 지수는 숫자와 설명으로 표시하고 완료율이나 확률처럼 보이는 원형 게이지는 피한다. [#25 비색상 표식 원칙](https://github.com/manofin/fortune-oracle/issues/25)

### 두 종류의 목차

- 통합 리포트의 일반 장은 `--control` 윤곽과 `›`를 둔 링크다. 현재 장에는 `aria-current="location"`, `--green` 바탕, `--on-green` 글자, 주홍 6px 좌측 선, `읽는 중` 표식을 두고 320px에서도 표식을 유지한다. 일반 행의 글자와 `읽는 중` 표식은 4.5:1 이상, 일반 행의 윤곽과 현재 장의 바탕은 목차 면에 대해 3:1 이상으로 확인한다. 현재 장의 제목·상태는 자체 바탕 대비 7:1을 목표로 한다. 전 장이 무료인 통합 리포트는 목차 위 안내에 `전 장 무료`를 표시한다.
- 정밀 풀이·샘플 목차의 `미리보기`와 `무료`는 `--soft` 면과 `--green` 글자로, `잠김`은 `--paper` 면과 `--muted` 글자, 점선 윤곽으로 표시한다. 홈의 점선은 `--control`, 샘플은 `--muted`를 쓴다. 장 제목과 상태 배지는 좁은 폭에서도 남긴다. 홈의 600px 이하에서는 한 줄 설명만 `장마다 다루는 내용 보기` 뒤로 접고, 기본 목차와 개인정보 안내까지 390×844px 화면의 하단 메뉴 위에 보이게 한다. 미리보기와 기존 안내는 한 카드에 모은다. 대운 요약 첫 단락만 본문으로 표시하고 잠긴 본문을 내려받거나 흐림 효과로 그리지 않는다.

### 행동과 공유

- 한 화면이나 대화상자에는 채운 주 버튼 하나를 기본으로 둔다. 보조 동작은 윤곽 또는 텍스트 버튼으로 표시한다. 정밀 풀이의 가격과 관심 등록·결제 동작은 한 카드에서 찾을 수 있게 하고, 가격을 상세 문서 끝까지 미루지 않는다. 홈의 요약 카드에서는 관심 주제를 칩으로 고르고 정책 안내로 이동하는 링크를 하나로 모은다.
- 일일 키워드 [공유 카드](web/harujido_web/static/share-card.js)는 Canvas의 한지 `paper`, 오방색 나침반, 숲색 `panel`, 세이지 번호를 쓴다. 키워드는 같은 면·글자 크기·색으로 묶고, 날짜와 해석 지수의 한계는 보조 정보로 둔다. 공유 대화상자에서도 버튼과 대체 동작의 위계를 유지한다.

## Do's and Don'ts

- 시선의 초점을 정한 뒤 불필요한 장식과 제목을 덜어낸다. 번호는 실제 장·읽기 순서·입력 단계에 쓰고, 영문 대문자 키커나 장식용 번호를 관성적으로 붙이지 않는다.
- 같은 크기의 아이콘·제목·설명 카드를 반복하거나 카드를 겹겹이 쌓지 않는다. 보라·분홍 그라데이션, 유리 효과, 네온, 이모지 아이콘 대신 브랜드 색·오방색 나침반·용도에 맞는 기호나 알아볼 수 있는 텍스트를 쓴다.
- UI 변경을 검토할 때 라이트·다크와 320px·390px에서 실제 렌더링을 확인한다. 배지 줄바꿈, 차트의 색각 시뮬레이션과 텍스트 대체, 목차·컨트롤 대비, 키보드 포커스, 긴 글·대화상자 넘침, 글리프와 전송량을 바뀐 화면에 맞춰 확인한다. 대비의 수치 기준은 [명암 대비](#명암-대비)를 적용하고, 통합 리포트의 대비·배지·목차는 [브라우저 검사](scripts/check_harujido_web_integrated_browser.py)로 검증한다.

### 참고한 지침

[Google Labs DESIGN.md 명세](https://github.com/google-labs-code/design.md/blob/main/docs/spec.md)의 토큰 형식과 섹션 순서를 따른다. 초안의 시각 방향과 검토 항목은 [UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill), [Frontend Design](https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md), [Impeccable](https://github.com/pbakaus/impeccable/tree/b49177d32788f2dc585c42831d845dacf1ebed2c), [Hallmark](https://github.com/Nutlope/hallmark)를 참고했다.
