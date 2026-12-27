# 제3자 자료 고지

프로젝트 자체 자료에는 루트 [LICENSE](LICENSE)가 적용됩니다. 제3자 자료에는 각각의 라이선스가 적용되며, 아래 표와 [licenses/](licenses/)에서 출처와 고지를 확인할 수 있습니다.

| 자료 | 출처 | 포함된 고지 |
| --- | --- | --- |
| `bazi_reference.py`가 참조한 bazi-skill 자료 | [jinchenma94/bazi-skill](https://github.com/jinchenma94/bazi-skill) | [MIT 고지](licenses/bazi-skill-MIT.txt) |
| Noto Sans CJK KR 글꼴 및 웹용 한자·자모 (홈 코어에 포함된 글리프 포함) | [Noto CJK](https://github.com/notofonts/noto-cjk) | [Sans OFL](plugins/hermes_ext/harujido/fonts/NotoSans-OFL.txt), [웹 글꼴 OFL](web/harujido_web/static/fonts/OFL.txt) |
| Noto Serif CJK KR 글꼴 및 홈 제목용 서브셋(`harujido-serif.woff2`) | [Noto CJK](https://github.com/notofonts/noto-cjk) | [Serif OFL](plugins/hermes_ext/harujido/fonts/NotoSerif-OFL.txt), [웹 글꼴 OFL](web/harujido_web/static/fonts/OFL.txt) |
| Pretendard Variable 웹 글꼴 서브셋 | [orioncactus/pretendard v1.3.9](https://github.com/orioncactus/pretendard/releases/tag/v1.3.9) | [Pretendard OFL](web/harujido_web/static/fonts/Pretendard-OFL.txt) |
| `iztro` 2.5.8 | [SylarLong/iztro](https://github.com/SylarLong/iztro) | MIT |
| `lunar-javascript` 1.7.7 | [6tail/lunar-javascript](https://github.com/6tail/lunar-javascript) | MIT |
| 출생 도시 대표 좌표 (0.01° 단위로 반올림) | 기상청 [단기예보 조회서비스](https://www.data.go.kr/data/15084084/openapi.do) 첨부 격자·위경도표(2610), 시 단위 좌표 보완에 [Wikidata P625](https://www.wikidata.org/wiki/Property:P625)와 [통계청 행정구역별 좌표 (화성시)](https://lib1.mods.go.kr/dl_image2/IMG/01/000000000253/SERVICE/000000000253_01.PDF#page=21) | 기상청 [공공누리 제1유형](https://www.kogl.or.kr/info/licenseType1.do), [Wikidata CC0](https://www.wikidata.org/wiki/Wikidata:Licensing) |
| 홈 별 그림(`star-chart.svg`)의 별 위치 | Yale Bright Star Catalogue 5판(Hoffleit·Warren, 1991)의 [JSON 변환본](https://github.com/brettonw/YaleBrightStarCatalog) | [MIT 고지](licenses/yale-bright-star-catalog-MIT.txt). 그림은 프로젝트에서 작성 |
| 윷점 점사 64개 (『경도잡지』, 저작권 보호기간 만료) | [위키문헌 전사본](https://zh.wikisource.org/wiki/%E4%BA%AC%E9%83%BD%E9%9B%9C%E8%AA%8C/%E5%8D%B7%E4%B9%8B%E4%BA%8C)과 [윷점 - 한국민족문화대백과사전](https://encykorea.aks.ac.kr/Article/E0042795) 대조 | [대조 기록](docs/YUT_SOURCES.md). 번역과 제안은 프로젝트에서 작성 |
| 별자리 27개의 별 위치와 밝기 | [Yale Bright Star Catalogue, 5th ed.](http://tdc-www.harvard.edu/catalogs/bsc5.html) (Hoffleit·Warren, 1991) | 공개 천문 자료. 그림은 프로젝트에서 작성했다. [출처 기록](docs/STAR_SOURCES.md) |
| 『숙요경』 원문 (저작권 보호기간 만료) | [불교기록문화유산아카이브 K1367](https://kabc.dongguk.edu/m/content/view?dataId=ABC_IT_K1367_T_001) | 원문만 인용하고 번역문은 옮기지 않았다. 풀이는 프로젝트에서 작성 |
| `tests/test_harujido_ziwei_solar.py`가 참조한 진태양시 경계 회귀 사례 (`scripts/regression/form-true-solar-day.test.ts`, MIT 코드만 참조) | [Renhuai123/ziwei-doushu](https://github.com/Renhuai123/ziwei-doushu) | MIT (Copyright (c) 2026 紫微研究) |

한국 음력 입력 변환은 [korean-lunar-calendar](https://pypi.org/project/korean-lunar-calendar/) 0.4.0 (MIT)을 사용합니다. 소스나 역법 표를 복사하지 않고 Python 의존성으로 설치합니다. 검증 범위와 한국/중국 달력 차이는 [한국 음력 입력](docs/web-lunar-calendar.md)에 기록합니다.

Python 의존성은 각 requirements 파일, Node 의존성은 [package-lock.json](plugins/hermes_ext/harujido/scripts/package-lock.json)에 선언되어 있습니다. 의존성 배포물은 이 소스 후보본에 복사하지 않습니다. 설치하거나 묶어 배포할 때 해당 배포물의 라이선스·저작권 고지를 함께 확인하고 보존해야 합니다.

선택적 서양·베딕 계산은 [Skyfield](https://rhodesmill.org/skyfield/) (MIT)와 별도로 설치하는 [NASA/JPL DE440s 공개 천체력](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de440s.bsp)을 공유합니다. 베딕 계산은 Lahiri (Chitra Paksha) 세차와 평균 달 교점 공식을 내부에서 계산합니다. [설치 안내](docs/PUBLIC_SETUP.md#선택적-계산과-라이선스-경계)에 커널 검증 절차가 있습니다.
