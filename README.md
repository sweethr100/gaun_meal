# 🍱 가운고 1-3 급식·시간표

가운고등학교 1학년 3반의 **오늘 급식(사진 포함)** 과 **시간표**를 한 화면에서 보는 설치형 웹앱(PWA)입니다.
서버 없이 정적 파일만으로 동작하고, GitHub Actions가 평일 11:00~18:30에 30분마다 데이터를 갱신합니다.

- 서비스 주소: <https://gaun.semll.xyz>
- 설치: 폰 브라우저(크롬·삼성 인터넷)에서 열고 "홈 화면에 추가"

## 구성

| 경로 | 설명 |
| --- | --- |
| `index.html` | 앱 화면. `data/school_data.json`을 읽어 바로 렌더링 |
| `manifest.json` | PWA 매니페스트(이름·아이콘·standalone) |
| `sw.js` | 서비스 워커. 앱 껍데기 캐시, 데이터는 네트워크 우선, 사진은 캐시 우선 |
| `data/school_data.json` | 주별 시간표·급식·사진 경로 (9주치 내외) |
| `data/photos/{YYYY-MM-DD}.jpg` | 급식 사진(최대 800px, 150KB 이하) |
| `scripts/fetch_data.py` | NEIS OpenAPI + 학교 홈페이지 주간 식단표에서 데이터 수집 |
| `scripts/make_icons.py` | 앱 아이콘 PNG 생성(Pillow) |
| `.github/workflows/update-lunch.yml` | 정기 갱신 워크플로 |

## 데이터 출처

- 교육청: 경기도교육청(`J10`), 학교: 가운고등학교(`7530974`), 학년/반: 1학년 3반
- 시간표: NEIS `hisTimetable` — OpenAPI가 응답을 **한 번에 5행까지만** 주기 때문에 날짜별로 따로 조회하고,
  6·7교시는 예비 시간표로 보충합니다. (보충한 날은 `estimated` 표시가 붙고 앱에서는 "예상" 칩으로 보입니다)
- 급식: NEIS `mealServiceDietInfo` 중식만
- 급식 사진: 가운고 홈페이지 [주간 식단표](https://gaun-h.goegn.kr/gaun-h/ad/fm/foodmenu/selectFoodMenuView.do?mi=12442) 의 중식 칸 이미지

## 직접 실행

```bash
pip install -r requirements.txt
python3 scripts/fetch_data.py --bootstrap   # 넓게(6주 전 ~ 2주 후) 수집
python3 scripts/fetch_data.py               # 이번 주 기준 1주 전 ~ 2주 후 갱신
python3 -m http.server 8000                 # http://localhost:8000
```

## 알림(선택)

저장소 Secrets에 아래를 넣으면 **오늘 급식 사진이 처음 올라온 순간** 알림이 갑니다.

- `NTFY_TOPIC` — ntfy.sh 토픽 이름
- `DISCORD_WEBHOOK_URL` — 디스코드 웹훅 주소

## 자동 갱신 워크플로 설치 (처음 한 번)

`.github/workflows/update-lunch.yml` 은 저장소에 이미 들어 있고, GitHub Actions가 그대로 실행합니다.
(설치 권한이 제한된 도구로 푸시하는 경우를 위해 같은 내용을 `scripts/update-lunch.workflow.yml` 에도 두었습니다.)

## 수동 갱신

Actions 탭 → `급식·시간표 데이터 갱신` → *Run workflow*.
`bootstrap`을 체크하면 지난 주까지 다시 수집합니다.
