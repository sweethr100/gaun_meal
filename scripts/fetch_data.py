#!/usr/bin/env python3
"""가운고 1학년 3반 급식·시간표 정적 데이터 수집기.

- NEIS OpenAPI: 시간표(hisTimetable), 급식(mealServiceDietInfo) — 학교코드 7530974, 교육청 J10
- 가운고 홈페이지 주간 식단표: 급식 사진
- 결과물: data/school_data.json, data/photos/{YYYY-MM-DD}.jpg

실행 예:
    python3 scripts/fetch_data.py                 # 이번 주 기준 1주 전 ~ 2주 후 갱신
    python3 scripts/fetch_data.py --bootstrap     # 처음 만들 때 넓게(6주 전 ~ 2주 후) 수집
    python3 scripts/fetch_data.py --date 2026-12-07
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin

import requests

try:
    from PIL import Image, ImageOps
except Exception:  # Pillow 없이도 동작(원본 저장)
    Image = None
    ImageOps = None

KST = timezone(timedelta(hours=9))
ATPT_CODE = "J10"
SCHUL_CODE = "7530974"
GRADE = "1"
CLASSES = [str(c) for c in range(1, 12)]
DEFAULT_CLASS = "3"

NEIS_TT = "https://open.neis.go.kr/hub/hisTimetable"
NEIS_MEAL = "https://open.neis.go.kr/hub/mealServiceDietInfo"
SCHOOL_MENU_URL = (
    "https://gaun-h.goegn.kr/gaun-h/ad/fm/foodmenu/selectFoodMenuView.do?mi=12442"
)
SCHOOL_HOST = "https://gaun-h.goegn.kr"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
PHOTO_DIR = os.path.join(DATA_DIR, "photos")
JSON_PATH = os.path.join(DATA_DIR, "school_data.json")

WEEKDAYS = ["월", "화", "수", "목", "금"]

# NEIS에서 시간표가 비어 있을 때만 쓰는 예비 시간표(2026 2학기 1-3반, 10월 마지막 주 기준).
FALLBACK_TIMETABLE = {
    0: ["공통국어2", "미술", "통합과학2", "공통수학2", "체육2", "한국사2"],
    1: ["과학탐구실험2", "공통수학2", "통합사회2", "공통영어2", "한문", "공통국어2", "미술"],
    2: ["한문", "공통영어2", "한국사2", "공통수학2", "미술", "통합과학2"],
    3: ["통합사회2", "공통영어2", "한국사2", "공통국어2", "한문", "체육2", "통합과학2"],
    4: ["진로활동", "공통수학2", "공통국어2", "통합사회2", "자율·자치활동", "자율·자치활동"],
}

PHOTO_MAX_PX = 800
PHOTO_MAX_BYTES = 150_000

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA})


# ---------------------------------------------------------------- 날짜 도우미
def today_kst() -> date:
    return datetime.now(KST).date()


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def parse_ymd(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


# ---------------------------------------------------------------- NEIS
def _neis_rows(url: str, params: dict) -> list[dict]:
    """NEIS 응답에서 row 배열만 꺼낸다. 결과 코드가 정상이 아니면 빈 목록."""
    for attempt in range(3):
        try:
            r = SESSION.get(url, params=params, timeout=15)
            data = r.json()
            break
        except Exception as exc:  # 네트워크·JSON 오류
            if attempt == 2:
                print(f"  ! NEIS 요청 실패 {url}: {exc}", file=sys.stderr)
                return []
            time.sleep(1.5 * (attempt + 1))
    rows: list[dict] = []
    for block in data.get(url.rsplit("/", 1)[-1], []) or []:
        if isinstance(block, dict) and "row" in block:
            rows.extend(block["row"])
    if not rows:
        head = (data.get(url.rsplit("/", 1)[-1]) or [{}])
        code = ""
        try:
            code = head[0]["head"][1]["RESULT"]["CODE"]
        except Exception:
            pass
        if code and code not in ("INFO-000", "INFO-200"):
            print(f"  ! NEIS 응답 코드 {code}", file=sys.stderr)
    return rows


MOGYO_TT = "https://mogyo.kr/schools/J10/7530974-%EA%B0%80%EC%9A%B4%EA%B3%A0%EB%93%B1%ED%95%99%EA%B5%90/timetable"


def _mogyo_timetable_day(d: date, class_nm: str) -> list[dict]:
    """mogyo.kr에서 하루치 전체 교시(1~7교시)를 가져온다."""
    ymd = d.strftime("%Y%m%d")
    try:
        r = SESSION.get(
            MOGYO_TT,
            params={"tt_date": ymd, "tt_grade": GRADE, "tt_class": class_nm},
            timeout=12,
        )
        if r.status_code != 200:
            return []
        periods: dict[int, str] = {}
        for tr in re.findall(r"<tr[^>]*>.*?</tr>", r.text, re.S):
            cells = [
                re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip()
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)
            ]
            if len(cells) >= 2 and cells[0].isdigit():
                p = int(cells[0])
                subj = cells[1]
                if 1 <= p <= 8 and subj:
                    periods[p] = subj
        return [{"period": p, "subject": s} for p, s in sorted(periods.items())]
    except Exception:
        return []


def fetch_timetable_day(d: date, class_nm: str = DEFAULT_CLASS) -> list[dict]:
    """하루치 시간표 (특정 반). mogyo.kr에서 전체 교시를 우선 조회하고, 실패 시 NEIS OpenAPI로 보완."""
    mogyo_items = _mogyo_timetable_day(d, class_nm)
    if mogyo_items:
        return mogyo_items

    ymd = d.strftime("%Y%m%d")
    rows = _neis_rows(
        NEIS_TT,
        {
            "Type": "json",
            "pIndex": 1,
            "pSize": 100,
            "ATPT_OFCDC_SC_CODE": ATPT_CODE,
            "SD_SCHUL_CODE": SCHUL_CODE,
            "GRADE": GRADE,
            "CLASS_NM": class_nm,
            "TI_FROM_YMD": ymd,
            "TI_TO_YMD": ymd,
        },
    )
    periods: dict[int, str] = {}
    for row in rows:
        try:
            period = int(row.get("PERIO") or 0)
        except ValueError:
            continue
        subject = (row.get("ITRT_CNTNT") or "").strip()
        if period and subject:
            periods[period] = subject
    items = [{"period": p, "subject": s} for p, s in sorted(periods.items())]

    # 3반의 경우 5행에서 잘린 경우만 예비 시간표로 보충
    if class_nm == "3":
        holiday = any(
            re.search(r"휴업|시험일|개교기념|재량|방학|행사일", subject)
            for subject in periods.values()
        )
        if len(items) == 5 and not holiday:
            base = FALLBACK_TIMETABLE.get(d.weekday(), [])
            present = {subject for subject in periods.values()}
            for idx in range(6, len(base) + 1):
                subject = base[idx - 1]
                if idx in periods or subject in present:
                    continue
                items.append({"period": idx, "subject": subject})
                present.add(subject)
            items.sort(key=lambda x: x["period"])
    return items


def fetch_timetable_day_all(d: date) -> dict[str, list[dict]]:
    """모든 반(1~11반)의 하루 시간표."""
    by_class: dict[str, list[dict]] = {}
    for c in CLASSES:
        by_class[c] = fetch_timetable_day(d, class_nm=c)
        time.sleep(0.04)
    return by_class


def fetch_timetable(monday: date) -> dict[str, dict[str, list[dict]]]:
    """월~금 시간표를 날짜(YYYYMMDD)별, 반별로.
    반환: {YYYYMMDD: {"1": [...], "2": [...], ..., "11": [...]}}
    """
    by_day: dict[str, dict[str, list[dict]]] = {}
    for i in range(5):
        d = monday + timedelta(days=i)
        by_day[d.strftime("%Y%m%d")] = fetch_timetable_day_all(d)
        time.sleep(0.08)
    return by_day


def fetch_meals(monday: date) -> dict[str, dict]:
    """월~금 중식만. {YYYYMMDD: {"items": [...], "cal": "..."}}"""
    friday = monday + timedelta(days=4)
    rows = _neis_rows(
        NEIS_MEAL,
        {
            "Type": "json",
            "pIndex": 1,
            "pSize": 100,
            "ATPT_OFCDC_SC_CODE": ATPT_CODE,
            "SD_SCHUL_CODE": SCHUL_CODE,
            "MLSV_FROM_YMD": monday.strftime("%Y%m%d"),
            "MLSV_TO_YMD": friday.strftime("%Y%m%d"),
        },
    )
    by_day: dict[str, dict] = {}
    for row in rows:
        if str(row.get("MMEAL_SC_CODE")) != "2":  # 중식만
            continue
        ymd = row.get("MLSV_YMD") or ""
        if not ymd:
            continue
        raw = (row.get("DDISH_NM") or "").replace("<br/>", "\n")
        items = [x.strip() for x in re.split(r"\n|<br\s*/?>", raw) if x.strip()]
        cal = re.sub(r"\s+", " ", (row.get("CAL_INFO") or "")).strip()
        by_day[ymd] = {"items": items, "cal": cal}
    return by_day


# ---------------------------------------------------------------- 학교 홈페이지 사진
def fetch_week_photos(anchor: date) -> dict[str, str]:
    """anchor가 속한 주(일~토)의 급식 사진 경로. {YYYYMMDD: '/upload/...jpg'}"""
    photos: dict[str, str] = {}
    try:
        r = SESSION.get(
            SCHOOL_MENU_URL,
            params={"mi": "12442", "schDt": anchor.strftime("%Y-%m-%d")},
            timeout=20,
        )
        if r.status_code != 200:
            print(f"  ! 학교 식단표 HTTP {r.status_code}", file=sys.stderr)
            return photos
        html = r.text
    except Exception as exc:
        print(f"  ! 학교 식단표 요청 실패: {exc}", file=sys.stderr)
        return photos

    head = re.search(r"<thead[^>]*>(.*?)</thead>", html, re.S)
    body = re.search(r"<tbody[^>]*>(.*?)</tbody>", html, re.S)
    if not head or not body:
        return photos
    dates = re.findall(r"(\d{4}-\d{2}-\d{2})", head.group(1))
    if len(dates) != 7:
        return photos

    lunch_row = ""
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body.group(1), re.S):
        if ">중식<" in row:
            lunch_row = row
            break
    if not lunch_row:
        return photos
    tds = re.findall(r"<td[^>]*>(.*?)</td>", lunch_row, re.S)
    for idx, td in enumerate(tds):
        if idx >= len(dates):
            break
        m = re.search(r"""(/upload/common/fm/images/[^"'\s>]+\.(?:jpe?g|png))""", td, re.I)
        if m:
            photos[dates[idx].replace("-", "")] = m.group(1)
    return photos


def save_photo(rel_path: str, dest: str) -> bool:
    """사진을 내려받아 800px 이하 JPEG로 저장. 성공하면 True."""
    if os.path.exists(dest) and os.path.getsize(dest) > 1000:
        return False
    url = urljoin(SCHOOL_HOST, rel_path)
    raw = None
    for attempt in range(3):
        try:
            r = SESSION.get(url, timeout=25)
            if r.status_code == 200 and len(r.content) > 1000:
                raw = r.content
                break
            print(f"  ! 사진 HTTP {r.status_code} {url}", file=sys.stderr)
        except Exception as exc:
            print(f"  ! 사진 요청 실패 {url}: {exc}", file=sys.stderr)
        time.sleep(1.0 + attempt)
    if raw is None:
        return False

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if Image is None:
        with open(dest, "wb") as f:
            f.write(raw)
        return True
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((PHOTO_MAX_PX, PHOTO_MAX_PX))
        out = io.BytesIO()
        for quality in (82, 74, 66, 58, 48):
            out.seek(0)
            out.truncate()
            img.save(out, format="JPEG", quality=quality, optimize=True, progressive=True)
            if out.tell() <= PHOTO_MAX_BYTES:
                break
        data = out.getvalue()
    except Exception as exc:
        print(f"  ! 사진 변환 실패 {url}: {exc}", file=sys.stderr)
        data = raw
    with open(dest, "wb") as f:
        f.write(data)
    print(f"  + 사진 저장 {os.path.basename(dest)} ({len(data) // 1024}KB)")
    return True


# ---------------------------------------------------------------- 주 단위 조립
def resolve_meal(iso: str, new_meal: dict, prev_meal: dict | None) -> dict:
    """새 급식 값이 비어 있으면(NEIS 장애·일시 누락) 기존 급식 메뉴·칼로리를 유지한다."""
    items = [x for x in (new_meal.get("items") or []) if str(x).strip()]
    cal = (new_meal.get("cal") or "").strip()
    prev_meal = prev_meal or {}
    prev_items = prev_meal.get("items") or []
    prev_cal = (prev_meal.get("cal") or "").strip()
    if not items and prev_items:
        print(f"  ! {iso} 급식 빈 응답 — 기존 메뉴 {len(prev_items)}개 유지", file=sys.stderr)
        return {"items": list(prev_items), "cal": prev_cal or cal}
    if items and not cal and prev_cal:
        cal = prev_cal
    return {"items": items, "cal": cal}


def build_week(
    monday: date, photo_cache: dict[str, str], prev_week: dict | None = None
) -> dict:
    friday = monday + timedelta(days=4)
    timetable = fetch_timetable(monday)
    meals = fetch_meals(monday)
    week_has_timetable = any(timetable.values())
    prev_days = {
        d.get("date"): d for d in (prev_week or {}).get("days", []) if isinstance(d, dict)
    }

    days = []
    for i in range(5):
        d = monday + timedelta(days=i)
        ymd = d.strftime("%Y%m%d")
        iso = d.strftime("%Y-%m-%d")

        day_timetables = timetable.get(ymd) or {}
        items = day_timetables.get("3") or []
        estimated = False
        if not items and not week_has_timetable:
            # 이 주가 NEIS에 통째로 아직 없는 경우(주로 먼 미래)만 예비 시간표로 채우고 '예상' 표시
            items = [
                {"period": p, "subject": s}
                for p, s in enumerate(FALLBACK_TIMETABLE.get(i, []), start=1)
            ]
            day_timetables["3"] = items
            estimated = True

        meal = meals.get(ymd) or {"items": [], "cal": ""}
        prev_meal = (prev_days.get(iso) or {}).get("meal")
        meal = resolve_meal(iso, meal, prev_meal if isinstance(prev_meal, dict) else None)
        photo_rel = None
        src = photo_cache.get(ymd)
        if src:
            dest = os.path.join(PHOTO_DIR, f"{iso}.jpg")
            if os.path.exists(dest) and os.path.getsize(dest) > 1000:
                photo_rel = f"data/photos/{iso}.jpg"
            else:
                ok = save_photo(src, dest)
                if ok or (os.path.exists(dest) and os.path.getsize(dest) > 1000):
                    photo_rel = f"data/photos/{iso}.jpg"

        days.append(
            {
                "date": iso,
                "ymd": ymd,
                "label": f"{d.month}/{d.day}",
                "weekday": WEEKDAYS[i],
                "timetable": items,
                "timetables": day_timetables,
                "estimated": estimated,
                "meal": {
                    "items": meal["items"],
                    "cal": meal["cal"],
                    "photo": photo_rel,
                    "photo_source": urljoin(SCHOOL_HOST, src) if src else None,
                },
            }
        )

    return {
        "week_start": monday.strftime("%Y-%m-%d"),
        "week_end": friday.strftime("%Y-%m-%d"),
        "days": days,
    }


# ---------------------------------------------------------------- 알림
def notify_new_photo(title: str, body: str) -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if topic:
        try:
            SESSION.post(
                f"https://ntfy.sh/{topic}",
                data=body.encode("utf-8"),
                headers={"Title": title.encode("utf-8"), "Tags": "bento"},
                timeout=10,
            )
        except Exception as exc:
            print(f"  ! ntfy 알림 실패: {exc}", file=sys.stderr)
    if webhook:
        try:
            SESSION.post(webhook, json={"content": f"**{title}**\n{body}"}, timeout=10)
        except Exception as exc:
            print(f"  ! 디스코드 알림 실패: {exc}", file=sys.stderr)


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description="가운고 급식·시간표 데이터 수집")
    ap.add_argument("--date", help="기준 날짜(YYYY-MM-DD). 기본은 오늘(KST)")
    ap.add_argument("--back", type=int, default=1, help="기준 주에서 몇 주 전까지 갱신")
    ap.add_argument("--ahead", type=int, default=2, help="기준 주에서 몇 주 후까지 갱신")
    ap.add_argument("--bootstrap", action="store_true", help="처음 만들 때 넓게(6주 전~2주 후)")
    ap.add_argument("--photo-back", type=int, default=2, help="사진을 확인할 과거 일수")
    ap.add_argument("--photo-ahead", type=int, default=6, help="사진을 확인할 미래 일수")
    ap.add_argument("--force", action="store_true", help="지난 주까지 모두 다시 받기(기존 JSON 무시)")
    args = ap.parse_args()

    today = parse_ymd(args.date) if args.date else today_kst()
    current_monday = monday_of(today)

    back = 6 if args.bootstrap else args.back
    ahead = max(2, args.ahead)

    os.makedirs(PHOTO_DIR, exist_ok=True)

    # 기존 데이터 (갱신 범위 밖의 주는 그대로 보존)
    previous: dict = {}
    if os.path.exists(JSON_PATH):
        try:
            with open(JSON_PATH, encoding="utf-8") as f:
                previous = json.load(f)
        except Exception as exc:
            print(f"  ! 기존 JSON 읽기 실패({exc}) — 새로 만듭니다", file=sys.stderr)
    prev_weeks = previous.get("weeks") or {}

    # 사진: 최근 며칠~일주일치만 학교 페이지에서 확인
    photo_cache: dict[str, str] = {}
    anchors = []
    d = today - timedelta(days=args.photo_back)
    end = today + timedelta(days=args.photo_ahead)
    while d <= end:
        m = monday_of(d)
        if m not in anchors:
            anchors.append(m)
        d += timedelta(days=1)
    for m in anchors:
        found = fetch_week_photos(m)
        if found:
            photo_cache.update(found)
    print(f"사진 후보 {len(photo_cache)}장 (확인한 주 {len(anchors)}개)")

    weeks: dict[str, dict] = {}
    for key, week in prev_weeks.items():
        # 너무 오래된 주(26주 넘게 지난 것)는 버려 파일이 계속 커지지 않게 한다
        try:
            if parse_ymd(key) < current_monday - timedelta(weeks=26):
                continue
        except Exception:
            continue
        weeks[key] = week
    for offset in range(-back, ahead + 1):
        m = current_monday + timedelta(weeks=offset)
        key = m.strftime("%Y-%m-%d")
        if offset < 0 and key in prev_weeks and not args.force:
            continue  # 지난 주는 다시 부르지 않는다
        print(f"- {key} 주 수집")
        weeks[key] = build_week(m, photo_cache, prev_weeks.get(key))
        time.sleep(0.2)

    ordered = {k: weeks[k] for k in sorted(weeks)}
    days_with_photo = sum(
        1 for w in ordered.values() for d in w["days"] if d["meal"].get("photo")
    )
    payload = {
        "school": "가운고등학교",
        "grade_class": "1학년",
        "classes": CLASSES,
        "default_class": DEFAULT_CLASS,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "today": today.strftime("%Y-%m-%d"),
        "current_week": current_monday.strftime("%Y-%m-%d"),
        "week_starts": list(ordered.keys()),
        "photo_days": days_with_photo,
        "weeks": ordered,
    }

    new_text = json.dumps(payload, ensure_ascii=False, indent=1)
    old_text = ""
    old_payload = {}
    if os.path.exists(JSON_PATH):
        with open(JSON_PATH, encoding="utf-8") as f:
            old_text = f.read()
        try:
            old_payload = json.loads(old_text)
        except Exception:
            old_payload = {}

    # generated_at 만 달라진 경우는 변경으로 치지 않는다(30분마다 빈 커밋이 쌓이지 않게).
    def _strip(obj: dict) -> str:
        copy = {k: v for k, v in obj.items() if k != "generated_at"}
        return json.dumps(copy, ensure_ascii=False, sort_keys=True)

    changed = _strip(payload) != _strip(old_payload)
    if changed:
        with open(JSON_PATH, "w", encoding="utf-8") as f:
            f.write(new_text)
    print(f"school_data.json {'갱신' if changed else '변경 없음'} · {len(ordered)}주 · 사진 {days_with_photo}일")

    # 오늘 급식 사진이 이번에 처음 생겼으면 알림
    if changed:
        today_key = today.strftime("%Y-%m-%d")
        today_week = ordered.get(current_monday.strftime("%Y-%m-%d"), {})
        today_day = next(
            (x for x in today_week.get("days", []) if x["date"] == today_key), None
        )
        old_day = None
        for w in (prev_weeks or {}).values():
            for x in w.get("days", []):
                if x["date"] == today_key:
                    old_day = x
        had_photo = bool(old_day and old_day.get("meal", {}).get("photo"))
        has_photo = bool(today_day and today_day["meal"].get("photo"))
        if has_photo and not had_photo:
            menu = ", ".join(
                re.sub(r"\s*\([0-9.]+\)$", "", i) for i in today_day["meal"]["items"]
            )
            notify_new_photo(
                f"오늘 급식 사진 올라왔어요 · {today.month}/{today.day}",
                f"{menu}\nhttps://gaun.semll.xyz",
            )
            print("  → 새 급식 사진 알림 발송")

    return 0


if __name__ == "__main__":
    sys.exit(main())
