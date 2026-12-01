"""
커머스 플랫폼 뉴스 수집기
- Google 뉴스 RSS에서 플랫폼별 최근 7일 기사를 가져와 news.json에 누적 저장합니다.
- 제목에 신기능 관련 키워드가 있으면 "feature": true 로 표시합니다.
- 외부 라이브러리 없이 Python 기본 기능만 사용합니다.
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

KST = timezone(timedelta(hours=9))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news.json")
KEEP_DAYS = 30      # 며칠 지난 기사까지 보관할지
MAX_ITEMS = 3000    # 최대 보관 개수

# (화면에 보일 이름, Google 뉴스 검색어)
PLATFORMS = [
    ("쿠팡", '쿠팡'),
    ("당근", '"당근마켓" OR "당근페이" OR "당근 앱"'),
    ("배달의민족", '배달의민족 OR 배민'),
    ("쿠팡이츠", '쿠팡이츠'),
    ("에이블리", '에이블리'),
    ("올리브영", '올리브영'),
    ("AliExpress", '알리익스프레스 OR AliExpress'),
    ("Temu", '테무 OR Temu'),
    ("11번가", '11번가'),
    ("네이버플러스 스토어", '"네이버플러스 스토어" OR "네이버 스마트스토어"'),
    ("무신사", '무신사'),
    ("스타벅스", '스타벅스'),
    ("G마켓", 'G마켓 OR 지마켓'),
    ("번개장터", '번개장터'),
    ("다이소몰", '다이소몰 OR "다이소 온라인"'),
    ("컬리", '컬리 OR 마켓컬리'),
    ("우리동네GS", '우리동네GS'),
    ("요기요", '요기요'),
    ("지그재그", '카카오스타일 OR "지그재그 앱" OR "지그재그 쇼핑"'),
    ("오늘의집", '오늘의집'),
]

# 제목에 이 단어가 있으면 '신기능' 소식으로 분류
FEATURE_KEYWORDS = [
    "출시", "론칭", "런칭", "선보", "도입", "신규", "새로운", "새 기능", "신기능",
    "업데이트", "개편", "리뉴얼", "오픈", "베타", "시범", "탑재", "적용", "추가",
    "서비스 시작", "첫선", "공개", "기능", "확대 운영", "업그레이드",
]


def fetch_rss(query):
    q = urllib.parse.quote(f"{query} when:7d")
    url = f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (news-collector)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return ET.fromstring(r.read())


def norm_key(title):
    return re.sub(r"[\s\W_]+", "", title).lower()


def parse_items(root, platform):
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        source = (it.findtext("source") or "").strip()
        pub = it.findtext("pubDate")
        if not title or not link:
            continue
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)].strip()
        try:
            date = parsedate_to_datetime(pub).astimezone(KST).isoformat()
        except Exception:
            date = datetime.now(KST).isoformat()
        out.append({
            "title": title,
            "link": link,
            "source": source,
            "date": date,
            "platforms": [platform],
            "feature": any(k in title for k in FEATURE_KEYWORDS),
        })
    return out


def load_existing():
    if not os.path.exists(OUT):
        return {}
    try:
        with open(OUT, encoding="utf-8") as f:
            data = json.load(f)
        return {norm_key(i["title"]): i for i in data.get("items", [])}
    except Exception:
        return {}


def main():
    items = load_existing()
    before = len(items)
    new_keys = []
    for name, query in PLATFORMS:
        try:
            new = parse_items(fetch_rss(query), name)
            print(f"[{name}] {len(new)}건")
        except Exception as e:
            print(f"[{name}] 실패: {e}")
            continue
        for n in new:
            key = norm_key(n["title"])
            if key in items:
                if name not in items[key]["platforms"]:
                    items[key]["platforms"].append(name)
            else:
                items[key] = n
                new_keys.append(key)
        time.sleep(1)

    # 오래된 기사 정리 + 최신순 정렬
    cutoff = datetime.now(KST) - timedelta(days=KEEP_DAYS)
    result = [i for i in items.values() if datetime.fromisoformat(i["date"]) >= cutoff]
    result.sort(key=lambda i: i["date"], reverse=True)
    result = result[:MAX_ITEMS]

    now = datetime.now(KST).isoformat()

    # 이번 실행에서 새로 들어온 소식 요약 (PC 알림용)
    kept = {norm_key(i["title"]) for i in result}
    new_items = [items[k] for k in new_keys if k in kept]
    new_items.sort(key=lambda i: i["date"], reverse=True)
    new_features = [i for i in new_items if i["feature"]]
    with open(os.path.join(os.path.dirname(OUT), "latest.json"), "w", encoding="utf-8") as f:
        json.dump({
            "updated": now,
            "total": len(result),
            "new_total": len(new_items),
            "new_feature": len(new_features),
            "top": [{"title": i["title"], "platforms": i["platforms"]} for i in (new_features or new_items)[:3]],
        }, f, ensure_ascii=False, indent=1)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({
            "updated": now,
            "platforms": [p[0] for p in PLATFORMS],
            "items": result,
        }, f, ensure_ascii=False, indent=1)
    print(f"완료: 기존 {before}건 → 현재 {len(result)}건 (신기능 {sum(i['feature'] for i in result)}건)")


if __name__ == "__main__":
    main()
