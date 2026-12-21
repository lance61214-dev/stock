"""產生網頁用的資料。執行：python build.py 盤前|收盤|盤後|手動
不知道你的持股：持股只存在你手機的瀏覽器，這裡只產生全市場資料、新聞分析與推薦選股。"""
import json
import os
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv

import ai
import news as news_mod
import sources as src
from indicators import add_indicators

BASE = Path(__file__).parent
SITE, STATE = BASE / "site", BASE / "cache"
MODES = {"盤前": "pre", "收盤": "close", "盤後": "post", "手動": "manual"}
FIELDS = ["n", "m", "ind", "c", "ch", "v", "bp", "bv", "ap", "av", "ma5", "ma10", "ma20", "ma60", "vol20", "rsi", "k", "d",
          "kp", "dp", "mh", "mhp", "f5", "t5", "fd", "r5", "l20", "h20", "pe", "y", "pb", "date", "ex", "prov"]
WEB_FILES = ["index.html", "app.js", "manifest.webmanifest", "icon.svg", "icon-180.png", "icon-192.png", "icon-512.png"]
STOCK = r"\d{4}[A-Z]?|00\d{2,4}[A-Z]?"


def rnd(x, n=2):
    return None if x is None or pd.isna(x) else round(float(x), n)


def read_state(name):
    p = STATE / name
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except ValueError:
        return None


def write_state(name, obj):
    STATE.mkdir(exist_ok=True)
    (STATE / name).write_text(json.dumps(obj, ensure_ascii=False, default=str), encoding="utf-8")


# ---------- 盤中／收盤揭示價：加一根暫定 K 棒 ----------

def add_live_bars(status, hist, newest, now):
    """回傳 (指數即時資料, 揭示時間)。只在交易日 09:00 後使用。"""
    if now.weekday() >= 5 or now.hour < 9 or not newest or newest >= now.date():
        if newest and newest >= now.date():
            status.good("即時揭示價", "今天的官方收盤資料已公布，不需要揭示價")
        return None, None
    keys = ["tse_t00.tw"]
    for m, df in hist.items():
        last = df[df["date"] == pd.Timestamp(newest)]
        keys += [f"{'tse' if m == 'twse' else 'otc'}_{c}.tw" for c in last["code"]]
    q = src.fetch_mis(status, keys)
    live_idx = q.pop("t00", None)
    times = [v["time"] for v in q.values() if v["time"].date() == now.date()]
    if not times:
        if q:
            status.bad("即時揭示價", "抓到的不是今天的價格（今天可能休市），不採用")
        return None, None
    for m, df in hist.items():
        names = df.drop_duplicates("code", keep="last").set_index("code")["name"]
        rows = []
        for code, v in q.items():
            if code in names.index and v["time"].date() == now.date():
                rows.append({"code": code, "name": names[code], "open": v["o"], "high": v["h"], "low": v["l"], "close": v["c"],
                             "chg": v["c"] - v["prev"] if v["prev"] else None, "vol": v["v"], "bid_p": v["bp"], "bid_v": v["bv"],
                             "ask_p": v["ap"], "ask_v": v["av"], "ex": 0, "date": pd.Timestamp(now.date()), "prov": 1})
        if rows:
            hist[m] = pd.concat([hist[m], pd.DataFrame(rows)], ignore_index=True).sort_values(["code", "date"])
    idx = None
    if live_idx and live_idx["time"].date() == now.date() and live_idx["prev"]:
        c, p = live_idx["c"], live_idx["prev"]
        idx = {"close": c, "chg": c - p, "pct": (c / p - 1) * 100, "time": f"{live_idx['time']:%H:%M}"}
    return idx, max(times)


# ---------- 每檔股票的重點數字 ----------

def snapshots(hist, inst, valuation, industry, inst_days):
    inst_by = dict(tuple(inst.groupby("code"))) if len(inst) else {}
    rows, closes = {}, {}
    for m, df in hist.items():
        if "prov" not in df:
            df["prov"] = 0
        for code, g in df.groupby("code"):
            if not pd.Series([code]).str.fullmatch(STOCK).iloc[0] or len(g) < 2:
                continue
            d = add_indicators(g.reset_index(drop=True))
            r, p = d.iloc[-1], d.iloc[-2]
            close, chg = float(r["close"]), r["chg"]
            i = inst_by.get(code)
            f5 = t5 = None
            fd = 0
            if i is not None and len(i):
                i = i.sort_values("date").tail(inst_days)
                f5, t5 = float(i["foreign"].sum()), float(i["trust"].sum())
                for v in reversed(i["foreign"].tolist()):
                    if v <= 0:
                        break
                    fd += 1
            val = valuation.get(code) or {}
            c5 = d["close"].iloc[-6] if len(d) >= 6 else None
            rows[code] = [str(r["name"]).strip(), m, industry.get(code), close, rnd(chg), rnd(r["vol"], 0), rnd(r["bid_p"]),
                          rnd(r["bid_v"], 0), rnd(r["ask_p"]), rnd(r["ask_v"], 0), rnd(r["ma5"]), rnd(r["ma10"]), rnd(r["ma20"]),
                          rnd(r["ma60"]), rnd(r["vol20"], 0), rnd(r["rsi"], 1), rnd(r["k"], 1), rnd(r["d"], 1), rnd(p["k"], 1),
                          rnd(p["d"], 1), rnd(r["macd_hist"], 3), rnd(p["macd_hist"], 3), rnd(f5, 0), rnd(t5, 0), fd,
                          rnd((close / c5 - 1) * 100 if c5 else None), rnd(d["low"].astype(float).tail(20).min()),
                          rnd(d["high"].astype(float).tail(20).max()), rnd(val.get("pe")), rnd(val.get("yield")),
                          rnd(val.get("pb")), f"{r['date']:%Y-%m-%d}", int(d["ex"].tail(60).astype(float).sum() > 0),
                          int(r.get("prov") == 1)]
            closes[code] = [rnd(x) for x in d["close"].tail(90)]
    return rows, closes


# ---------- 短期選股：五面向交叉比對 ----------

def news_for(code, ind, items):
    pos = [x for x in items if x["direction"] == "利多" and (code in x["codes"] or (ind and ind in x["industries"]))]
    neg = [x for x in items if x["direction"] == "利空" and (code in x["codes"] or (ind and ind in x["industries"]))]
    return pos, neg


def dims(code, s, items):
    g = lambda k: s[FIELDS.index(k)]
    c, ma5, ma20, ma60, vol20 = g("c"), g("ma5"), g("ma20"), g("ma60"), g("vol20")
    net = (g("f5") or 0) + (g("t5") or 0)
    vr = g("v") / vol20 if vol20 else 0
    bias = (c / ma20 - 1) * 100
    pos, neg = news_for(code, g("ind"), items)
    trend = c > ma5 > ma20 > ma60
    mom = g("mh") > 0 and g("mhp") is not None and g("mh") > g("mhp") and 50 <= g("rsi") < 75
    D = [["趨勢", trend, "收盤在 5 日線上，均線多頭排列" if trend else "均線未呈多頭排列"],
         ["動能", mom, f"MACD 柱 {g('mh'):+.2f}（前日 {g('mhp'):+.2f}）、RSI {g('rsi'):.0f}、K {g('k'):.0f}／D {g('d'):.0f}" +
          ("，KD 黃金交叉" if g("k") > g("d") and g("kp") <= g("dp") else "")],
         ["量能", vr >= 1.2 and (g("ch") or 0) > 0, f"成交量為 20 日均量的 {vr:.1f} 倍，" + ("價漲" if (g("ch") or 0) > 0 else "價未漲")],
         ["籌碼", net > 0 and g("fd") >= 3, f"外資+投信近 5 日 {net:+,.0f} 張，外資連買 {g('fd')} 天" if g("f5") is not None
          else "缺法人資料"],
         ["新聞", bool(pos) and not neg, ("利多：" + "、".join(x["headline"] for x in pos[:2])) if pos else
          ("利空：" + "、".join(x["headline"] for x in neg[:2])) if neg else "沒有相關新聞"]]
    risk = []
    if g("rsi") >= 75:
        risk.append(f"RSI {g('rsi'):.0f} 過熱")
    if bias > 10:
        risk.append(f"股價高於月線 {bias:.1f}%，乖離過大")
    if (g("r5") or 0) > 15:
        risk.append(f"5 日已漲 {g('r5'):.1f}%")
    passed = sum(1 for x in D if x[1])
    score = passed * 2 + min(net / vol20 * 10 if vol20 else 0, 3) + (1 if vr >= 1.5 else 0) - len(risk) * 3
    return {"code": code, "n": g("n"), "pass": passed, "D": D, "risk": risk, "sc": round(score, 2), "bias": round(bias, 1),
            "news": sorted({i for x in pos for i in x["news_ids"]})}


def pick_plan(s):
    g = lambda k: s[FIELDS.index(k)]
    c, ma5, ma20, l20 = g("c"), g("ma5"), g("ma20"), g("l20")
    hot = c > ma5 * 1.03
    lo, hi = (ma5, min(ma5 * 1.015, c)) if hot else (max(ma5, c * 0.985), c)
    entry = (lo + hi) / 2
    stop, why = max(ma20, l20) * 0.995, f"月線 {ma20:,.2f} 與近 20 日低點 {l20:,.2f} 較高者再留一點緩衝，跌破代表短線轉弱"
    if stop >= lo * 0.98:  # 停損離買點太近，改用較低的支撐
        stop, why = min(ma20, l20) * 0.995, f"月線 {ma20:,.2f} 與近 20 日低點 {l20:,.2f} 較低者再留一點緩衝，跌破代表短線轉弱"
    if stop >= lo * 0.98:
        stop, why = lo * 0.95, "支撐離買點太近，改用買進價下方 5% 作為停損"
    tgt = entry + 2 * (entry - stop)
    return {"B": {"lv": f"{lo:,.2f} ～ {hi:,.2f}",
                  "t": "股價離 5 日線較遠，等回測 5 日線附近再分批，不追高" if hot else "下一個交易日在此區間分批買進；開盤跳空超過 3% 就不追"},
            "S": {"lv": f"{tgt:,.2f} 附近", "t": "達到目標價分批賣出；或買進後 10 個交易日仍未上漲就出場",
                  "why": "目標價按風險報酬 1:2 計算；短線股超過 10 天沒表現，代表動能不如預期"},
            "L": {"lv": f"{stop:,.2f}", "t": "收盤跌破就停損，不等反彈", "why": why},
            "c": c}


def make_picks(rows, items, cfg, data_date):
    g = lambda s, k: s[FIELDS.index(k)]
    cand = []
    for code, s in rows.items():
        if not (len(code) == 4 and code.isdigit() and code[0] != "0") or code.startswith("91"):
            continue
        if g(s, "date") != str(data_date) or None in (g(s, "ma60"), g(s, "mh"), g(s, "rsi"), g(s, "vol20"), g(s, "k")):
            continue
        if g(s, "vol20") < cfg["pick_min_volume"]:
            continue
        cand.append(dims(code, s, items))
    cand.sort(key=lambda x: -x["sc"])
    ok = [x for x in cand if x["pass"] >= 4 and not x["risk"]]
    fill = [dict(x, fail=True) for x in cand if x not in ok][:max(0, 3 - len(ok))]
    top = ok[:3] + fill
    used = {x["code"] for x in top}
    for x in top:
        x["plan"] = pick_plan(rows[x["code"]])
        x["plan"]["B"]["why"] = f"五個面向有 {x['pass']} 項偏多：" + "、".join(d[0] for d in x["D"] if d[1])
    near = [x for x in cand if x["code"] not in used and x["pass"] >= 3][:3]
    return {"data_date": str(data_date), "scanned": len(cand), "okn": len(ok), "top": top, "near": near}


# ---------- 主程式 ----------

def main():
    sys.stdout.reconfigure(line_buffering=True)  # 進度訊息立刻顯示在 GitHub 紀錄裡
    kind = (sys.argv[1] if len(sys.argv) > 1 else "手動").strip()
    if kind not in MODES:
        sys.exit("用法：python build.py 盤前|收盤|盤後|手動")
    load_dotenv(BASE / ".env")
    cfg = yaml.safe_load((BASE / "config.yaml").read_text(encoding="utf-8"))
    cfg["ai_provider"] = str(cfg.get("ai_provider") or "none").lower()
    now, status = datetime.now(src.TPE), src.Status()
    print(f"=== {kind}更新 {now:%Y-%m-%d %H:%M} ===")

    print("1/5 台股收盤行情")
    newest, hist = src.load_history(status, cfg["history_days"], now, strict=(kind == "盤後"),
                                    budget_min=cfg.get("history_budget_min", 18))
    trade_days = sorted({d.date() for df in hist.values() for d in df["date"].unique()}, reverse=True)
    hist_official = {m: df.copy() for m, df in hist.items()}
    live_idx, live_time = None, None
    if kind in ("收盤", "手動"):
        print("   即時／收盤揭示價")
        live_idx, live_time = add_live_bars(status, hist, newest, now)

    print("2/5 法人、本益比、產業、大盤")
    inst, valuation, market = pd.DataFrame(columns=src.INST_COLS + ["date"]), {}, {}
    if newest:
        inst = src.load_inst(status, trade_days[:cfg["inst_days"]], now.date())
        valuation = src.load_valuation(status, newest)
        market = src.load_market(status, newest)
    if live_idx:
        market["live"] = live_idx
    industry = src.load_industry(status, now.date())
    rows, closes = snapshots(hist, inst, valuation, industry, cfg["inst_days"])
    print(f"   整理 {len(rows)} 檔股票")

    print("3/5 國際行情與新聞")
    glob = src.load_global(status, cfg["global_tickers"], now)
    news = news_mod.collect(status, cfg["news_sources"], cfg["max_news_to_ai"], now)

    print("4/5 AI 新聞分析")
    prev_ai = read_state("ai.json")
    report, ai_error = None, ""
    if prev_ai and kind == "手動" and (now - datetime.fromisoformat(prev_ai["at"])).total_seconds() < 1800:
        report, news = prev_ai["report"], prev_ai["news"]
        status.good("AI 新聞分析", f"沿用 {prev_ai['at'][11:16]} 的分析（30 分鐘內不重做，節省免費額度）")
    elif cfg["ai_provider"] == "none":
        ai_error = "設定為不使用 AI"
    elif news:
        try:
            report, *_ = ai.analyse_news(cfg, news, glob, {k: v for k, v in market.items() if k != "date"},
                                         list(src.INDUSTRY.values()), set(rows))
            report["model"] = cfg.get("model_used", "")
            news = [dict(n, time=n["time"].isoformat()) for n in news]
            write_state("ai.json", {"at": now.isoformat(), "report": report, "news": news})
            status.good("AI 新聞分析", report["model"])
        except ai.AIError as e:
            ai_error = str(e)
            status.bad("AI 新聞分析", ai_error)
    if not report:
        news = [dict(n, time=n["time"] if isinstance(n["time"], str) else n["time"].isoformat()) for n in news]
    items = (report or {}).get("items", [])

    print("5/5 推薦選股")
    picks = read_state("picks.json")
    if newest and (not picks or (kind == "盤後" and picks["data_date"] < str(newest))):
        official = rows if not live_time else snapshots(hist_official, inst, valuation, industry, cfg["inst_days"])[0]
        new = make_picks(official, items, cfg, newest)
        if new["scanned"]:
            picks = dict(new, picked_at=now.isoformat())
            write_state("picks.json", picks)
            status.good("推薦選股", f"依 {newest} 收盤資料選出，下次盤後更新前固定不變")
        else:
            status.bad("推薦選股", "歷史資料還不足 60 天，暫時無法選股；歷史資料補齊後會自動出現")
    elif picks:
        status.good("推薦選股", f"沿用 {picks['picked_at'][:16].replace('T', ' ')} 選出的名單（每天盤後才更新）")

    out = {"updated_at": now.isoformat(), "kind": kind, "close_date": str(newest) if newest else None,
           "live_time": f"{live_time:%H:%M}" if live_time else None,
           "status": [[1, n, t] for n, t in status.ok] + [[0, n, t] for n, t in status.problems],
           "market": market, "global": glob, "news": news, "report": report, "ai_error": ai_error,
           "fields": FIELDS, "stocks": rows, "picks": picks}
    SITE.mkdir(exist_ok=True)
    (SITE / "data").mkdir(exist_ok=True)
    (SITE / "data" / "latest.json").write_text(json.dumps(out, ensure_ascii=False, default=str, separators=(",", ":")),
                                               encoding="utf-8")
    (SITE / "data" / "hist.json").write_text(json.dumps(closes, separators=(",", ":")), encoding="utf-8")
    for f in WEB_FILES:
        shutil.copy(BASE / f, SITE / f)
    print(f"\n完成：{len(status.ok)} 項正常，{len(status.problems)} 項異常")
    for n, t in status.problems:
        print(f"  異常｜{n}：{t}")


if __name__ == "__main__":
    main()
