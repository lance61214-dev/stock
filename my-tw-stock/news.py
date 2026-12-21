"""蒐集新聞。只收來源實際提供的標題、摘要、時間、連結；抓不到就回報。"""
import calendar
import html
import re
from datetime import datetime, timedelta

import feedparser

from sources import TPE, FetchError, http, http_json

# 用來決定先送哪些新聞給 AI（不影響利多利空判斷）
KEYWORDS = ["聯準會", "Fed", "FOMC", "降息", "升息", "鮑爾", "主席", "CPI", "PCE", "非農", "失業", "通膨", "殖利率", "美元", "美債",
            "道瓊", "那斯達克", "標普", "費半", "美股", "輝達", "NVIDIA", "台積電", "超微", "博通", "AI", "半導體", "晶片",
            "油價", "原油", "黃金", "關稅", "出口管制", "美中", "台海", "中東", "伊朗", "俄", "烏克蘭", "戰", "外資", "買超", "賣超",
            "台股", "加權", "央行", "匯率", "航運", "運價", "金融", "財報", "營收"]


def strip(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(x or "")))).strip()


def read_rss(url):
    feed = feedparser.parse(http(url, tries=2).content)
    if not feed.entries:
        raise FetchError("沒有任何新聞，可能網址已變更或被阻擋")
    for e in feed.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        yield {"title": strip(e.get("title")), "summary": strip(e.get("summary"))[:220], "link": e.get("link", ""),
               "time": datetime.fromtimestamp(calendar.timegm(t), TPE) if t else None}


def read_cnyes(url):
    items = ((http_json(url, tries=2).get("items") or {}).get("data")) or []
    if not items:
        raise FetchError("沒有任何新聞，可能網址已變更或被阻擋")
    for e in items:
        yield {"title": strip(e.get("title")), "summary": strip(e.get("summary"))[:220],
               "link": f"https://news.cnyes.com/news/id/{e['newsId']}",
               "time": datetime.fromtimestamp(e["publishAt"], TPE)}


def collect(status, sources, limit, now=None):
    now = now or datetime.now(TPE)
    since = now - timedelta(hours=78 if now.weekday() in (0, 6) else 30)  # 週一往前涵蓋整個週末
    seen, per_source = set(), []
    for src in sources:
        name = "新聞：" + src["name"]
        try:
            items = list((read_cnyes if src["type"] == "cnyes" else read_rss)(src["url"]))
        except (FetchError, KeyError, TypeError, ValueError, AttributeError) as e:
            status.bad(name, f"抓取失敗（{e}），今天的報告不含這個來源")
            continue
        fresh = []
        for n in items:
            key = re.sub(r"\W", "", n["title"])
            if not key or key in seen or not str(n["link"]).startswith("http"):
                continue
            if not n["time"] or not since <= n["time"] <= now + timedelta(minutes=30):
                continue
            seen.add(key)
            n["source"] = src["name"]
            n["rank"] = sum(k.lower() in (n["title"] + n["summary"]).lower() for k in KEYWORDS)
            fresh.append(n)
        if fresh or src.get("quiet"):
            status.good(name, f"{len(fresh)} 則新新聞")
        else:
            status.bad(name, "連得上，但沒有這段時間內的新聞（來源可能停更或延遲）")
        per_source.append(sorted(fresh, key=lambda n: (-n["rank"], -n["time"].timestamp())))
    # 各來源輪流取，避免單一來源占滿
    picked, i = [], 0
    while len(picked) < limit and any(i < len(p) for p in per_source):
        picked += [p[i] for p in per_source if i < len(p)]
        i += 1
    picked = picked[:limit]
    for n, item in enumerate(picked, 1):
        item["id"] = f"N{n}"
    return picked
