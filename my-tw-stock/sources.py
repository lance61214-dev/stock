"""抓資料：證交所、櫃買中心、Yahoo 國際行情。抓不到就記錄下來，不用舊資料冒充。"""
import json
import random
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import pandas as pd
import requests

TPE = ZoneInfo("Asia/Taipei")
CACHE = Path(__file__).parent / "cache"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "zh-TW,zh;q=0.9"}
# 交易所限制連線頻率，太快會被擋
MIN_GAP = {"mis.twse.com.tw": 2.5, "www.twse.com.tw": 3.2, "www.tpex.org.tw": 3.2, "openapi.twse.com.tw": 2}

PRICE_COLS = ["code", "name", "open", "high", "low", "close", "chg", "vol",
              "bid_p", "bid_v", "ask_p", "ask_v", "ex"]
INST_COLS = ["code", "foreign", "trust", "dealer", "total"]


class FetchError(Exception):
    """連線失敗或格式不對（和『當天沒有交易資料』不同）。"""


class Status:
    """記錄每個來源的成功與失敗，最後寫進報告。"""

    def __init__(self):
        self.ok, self.problems = [], []

    def good(self, name, note=""):
        self.ok.append((name, note))
        print(f"  [成功] {name} {note}")

    def bad(self, name, note):
        self.problems.append((name, note))
        print(f"  [注意] {name}：{note}")


_last, _session = {}, requests.Session()
_session.headers.update(UA)


def http(url, method="GET", data=None, tries=3, timeout=20):
    host = urlparse(url).netloc
    error = None
    for i in range(tries):
        wait = _last.get(host, 0) + MIN_GAP.get(host, 0.3) + random.random() * 0.5 - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            r = _session.request(method, url, data=data, timeout=timeout)
            _last[host] = time.time()
            if r.status_code == 200:
                return r
            error = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            _last[host] = time.time()
            error = type(e).__name__
        if i < tries - 1:
            time.sleep(6 * (i + 1))
    raise FetchError(error)


def http_json(url, **kw):
    try:
        return http(url, **kw).json()
    except ValueError:
        raise FetchError("回傳的不是資料（可能被網站阻擋）")


def num(x):
    s = re.sub(r"<[^>]+>|[,\s%]", "", str(x if x is not None else ""))
    try:
        v = float(s)
        return v if v == v else None
    except ValueError:
        return None


def clean(x):
    return re.sub(r"<[^>]+>|\s", "", str(x))


def find_date(text):
    """從『115年12月18日』『115/12/18』『1151218』『20261218』找出日期。"""
    t = str(text or "")
    m = re.search(r"(\d{2,4})[年/](\d{1,2})[月/](\d{1,2})", t) or re.fullmatch(r"(\d{3,4})(\d{2})(\d{2})", t)
    if not m:
        return None
    y, mo, d = map(int, m.groups())
    return date(y + 1911 if y < 1911 else y, mo, d)


# ---------- 每日全市場收盤行情 ----------

def parse_twse_prices(js, day):
    tables = js.get("tables") or []
    for t in tables:
        f = [clean(x) for x in (t.get("fields") or [])]
        if "證券代號" in f and "收盤價" in f:
            if find_date(t.get("title")) != day:
                raise FetchError("證交所回傳的日期與查詢日期不同")
            ix = {k: f.index(k) for k in f}
            out = []
            for r in t.get("data") or []:
                g = lambda k: r[ix[k]]
                close = num(g("收盤價"))
                if close is None:
                    continue
                sign, diff = clean(g("漲跌(+/-)")), num(g("漲跌價差"))
                ex = "X" in sign.upper()
                chg = None if ex or diff is None else (-diff if sign in ("-", "－") else diff)
                out.append([clean(g("證券代號")), str(g("證券名稱")).strip(), num(g("開盤價")), num(g("最高價")),
                            num(g("最低價")), close, chg, (num(g("成交股數")) or 0) / 1000,
                            num(g("最後揭示買價")), num(g("最後揭示買量")), num(g("最後揭示賣價")),
                            num(g("最後揭示賣量")), int(ex)])
            return pd.DataFrame(out, columns=PRICE_COLS)
    return None  # 休市或尚未公布


def parse_tpex_prices(js, day):
    for t in js.get("tables") or []:
        f = [clean(x) for x in (t.get("fields") or [])]
        if "代號" not in f or "收盤" not in f or not t.get("data"):
            continue
        if (find_date(t.get("date")) or find_date(js.get("date"))) != day:
            return None  # 櫃買中心在休市日會回傳別天的資料，不能採用
        ix = {re.sub(r"\(.*?\)", "", k): i for i, k in enumerate(f)}
        out = []
        for r in t["data"]:
            g = lambda k: r[ix[k]] if k in ix else None
            close = num(g("收盤"))
            if close is None:
                continue
            chg = num(g("漲跌"))
            out.append([clean(g("代號")), str(g("名稱")).strip(), num(g("開盤")), num(g("最高")), num(g("最低")),
                        close, chg, (num(g("成交股數")) or 0) / 1000, num(g("最後買價")), num(g("最後買量")),
                        num(g("最後賣價")), num(g("最後賣量")), int("除" in str(g("漲跌")))])
        return pd.DataFrame(out, columns=PRICE_COLS) if out else None
    return None


def fetch_twse_prices(day):
    return parse_twse_prices(http_json(
        f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={day:%Y%m%d}&type=ALLBUT0999&response=json"), day)


def fetch_tpex_prices(day):
    return parse_tpex_prices(http_json("https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes", method="POST",
                                       data={"date": f"{day:%Y/%m/%d}", "response": "json"}), day)


def parse_openapi_prices(rows, market):
    """備援用的 OpenAPI，只有最新一天。回傳 (資料日期, 表格)。"""
    k = (dict(code="Code", name="Name", o="OpeningPrice", h="HighestPrice", l="LowestPrice", c="ClosingPrice",
              v="TradeVolume") if market == "twse" else
         dict(code="SecuritiesCompanyCode", name="CompanyName", o="Open", h="High", l="Low", c="Close",
              v="TradingShares"))
    out = [[r[k["code"]].strip(), r[k["name"]].strip(), num(r[k["o"]]), num(r[k["h"]]), num(r[k["l"]]),
            num(r[k["c"]]), num(r.get("Change")), (num(r[k["v"]]) or 0) / 1000,
            num(r.get("LatestBidPrice")), None, num(r.get("LatesAskPrice")), None, 0]
           for r in rows if num(r[k["c"]]) is not None]
    return (find_date(rows[0]["Date"]) if rows else None), pd.DataFrame(out, columns=PRICE_COLS)


def fetch_openapi_prices(market):
    url = ("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL" if market == "twse"
           else "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes")
    return parse_openapi_prices(http_json(url), market)


# ---------- 三大法人 ----------

def parse_twse_inst(js, day):
    if find_date(js.get("date")) != day or not js.get("data"):
        return None
    f = [clean(x) for x in js["fields"]]
    cols = [f.index("證券代號"), f.index("外陸資買賣超股數(不含外資自營商)"), f.index("投信買賣超股數"),
            f.index("自營商買賣超股數"), f.index("三大法人買賣超股數")]
    return pd.DataFrame([[clean(r[cols[0]])] + [(num(r[c]) or 0) / 1000 for c in cols[1:]] for r in js["data"]],
                        columns=INST_COLS)


def parse_tpex_inst(js, day):
    t = next((t for t in js.get("tables") or [] if t.get("data")), None)
    if not t or (find_date(t.get("date")) or find_date(js.get("date"))) != day:
        return None
    if len(t["data"][0]) != 24:
        raise FetchError("櫃買中心法人表格欄位改版，為避免算錯已停用")
    return pd.DataFrame([[clean(r[0])] + [(num(r[c]) or 0) / 1000 for c in (4, 13, 22, 23)] for r in t["data"]],
                        columns=INST_COLS)


def parse_tpex_inst_openapi(rows, day):
    if not rows or find_date(rows[0]["Date"]) != day:
        return None
    out = []
    for r in rows:
        r = {re.sub(r"\s", "", k): v for k, v in r.items()}
        out.append([r["SecuritiesCompanyCode"].strip()] + [(num(r[k]) or 0) / 1000 for k in (
            "ForeignInvestorsincludeMainlandAreaInvestors(ForeignDealersexcluded)-Difference",
            "SecuritiesInvestmentTrustCompanies-Difference", "Dealers-Difference", "TotalDifference")])
    return pd.DataFrame(out, columns=INST_COLS)


def fetch_twse_inst(day):
    return parse_twse_inst(http_json(
        f"https://www.twse.com.tw/rwd/zh/fund/T86?date={day:%Y%m%d}&selectType=ALLBUT0999&response=json"), day)


def fetch_tpex_inst(day):
    try:
        df = parse_tpex_inst(http_json("https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade", method="POST", data={
            "type": "Daily", "sect": "EW", "date": f"{day:%Y/%m/%d}", "response": "json"}), day)
        if df is not None:
            return df
    except FetchError:
        pass
    return parse_tpex_inst_openapi(http_json("https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading"), day)


# ---------- 快取與歷史資料 ----------

def cached(kind, market, day, fetch, today):
    """過去日期的資料不會再變，存起來；當天的一律重抓。"""
    CACHE.mkdir(exist_ok=True)
    p = CACHE / f"{kind}_{market}_{day:%Y%m%d}.csv"
    none = p.with_suffix(".none")
    if day < today:
        if p.exists():
            return pd.read_csv(p, dtype={"code": str, "name": str})
        if none.exists():
            return None
    df = fetch(day)
    if df is not None and len(df):
        df = df[df["code"].str.fullmatch(r"\d{4}[A-Z]?|00\d+[A-Z]?")]  # 只留股票與 ETF，排除權證
        df.to_csv(p, index=False)
        return df
    if day < today - timedelta(days=3):
        none.touch()
    return None


def load_history(status, n_days, now=None, strict=True, budget_min=None):
    """回傳 (最新交易日, {市場: 長表格})。"""
    now = now or datetime.now(TPE)
    today = now.date()
    frames, latest, missing, dead = {"twse": [], "tpex": []}, {}, {"twse": [], "tpex": []}, {}
    label = {"twse": "證交所上市行情", "tpex": "櫃買中心上櫃行情"}
    fetchers = {"twse": fetch_twse_prices, "tpex": fetch_tpex_prices}
    day = today if now.hour * 60 + now.minute >= 14 * 60 else today - timedelta(days=1)
    tried = 0
    print("讀取歷史股價（第一次可能要分幾次才抓完，之後只抓新的一天）")
    deadline = time.time() + budget_min * 60 if budget_min else None
    out_of_time = False
    while tried < n_days * 2 and any(len(frames[m]) < n_days and m not in dead for m in frames):
        if deadline and time.time() > deadline:
            out_of_time = True
            break
        if day.weekday() < 5:
            for m in frames:
                if len(frames[m]) >= n_days:
                    continue
                cache_file = CACHE / f"px_{m}_{day:%Y%m%d}.csv"
                if m in dead and not cache_file.exists():
                    continue
                try:
                    df = cached("px", m, day, fetchers[m], today)
                except FetchError as e:
                    missing[m].append((day, str(e)))
                    if len(missing[m]) >= 3:
                        dead[m] = str(e)
                    continue
                if df is not None and len(df):
                    latest.setdefault(m, day)
                    frames[m].append(df.assign(date=pd.Timestamp(day)))
                    if len(frames[m]) % 10 == 0:
                        print(f"  {label[m]} 已有 {len(frames[m])} 個交易日")
        day -= timedelta(days=1)
        tried += 1

    if out_of_time:
        status.bad("歷史股價", f"還沒抓完（上市 {len(frames['twse'])} 天、上櫃 {len(frames['tpex'])} 天，目標 {n_days} 天），"
                             "已抓到的會保存，下次更新會接著補抓")
    for m in frames:
        failed_recent = [d for d, _ in missing[m] if m not in latest or d > latest[m]]
        if failed_recent:  # 最新一天抓失敗，改用官方 OpenAPI
            try:
                d, df = fetch_openapi_prices(m)
                if d and len(df) and (m not in latest or d > latest[m]):
                    latest[m] = d
                    frames[m].append(df.assign(date=pd.Timestamp(d)))
                    status.good(label[m] + "（備援 OpenAPI）", f"資料日期 {d}，沒有委買委賣張數")
            except (FetchError, KeyError) as e:
                status.bad(label[m] + "備援 OpenAPI", f"抓取失敗（{e}）")
        if not frames[m]:
            status.bad(label[m], f"完全抓不到（{missing[m][-1][1] if missing[m] else '沒有資料'}），相關股票無法分析")
            continue
        if missing[m]:
            status.bad(label[m], f"有 {len(missing[m])} 個日期抓取失敗（{missing[m][-1][1]}），均線等指標可能有缺口，"
                                 "下次執行會自動補抓")
        status.good(label[m], f"最新 {latest[m]}，共 {len(frames[m])} 個交易日")
        if len(frames[m]) < 60:
            status.bad(label[m], f"歷史資料只有 {len(frames[m])} 天，不足以計算季線，選股會暫停")
    hist = {m: (pd.concat(f, ignore_index=True).sort_values(["code", "date"]) if f else
                pd.DataFrame(columns=PRICE_COLS + ["date"])) for m, f in frames.items()}
    newest = max(latest.values()) if latest else None
    if newest:
        for m in latest:
            if latest[m] < newest:
                status.bad(label[m], f"最新只到 {latest[m]}，比另一個市場舊，該市場個股不是 {newest} 的資料")
        if newest < today and strict:
            why = "今天是週末" if today.weekday() >= 5 else "今天休市、尚未公布，或抓取失敗"
            status.bad("資料日期", f"最新收盤資料是 {newest}，不是今天 {today}（{why}）")
    return newest, hist


def load_inst(status, days, today):
    out = []
    for m, name, fn in (("twse", "證交所三大法人", fetch_twse_inst), ("tpex", "櫃買中心三大法人", fetch_tpex_inst)):
        got, err = [], ""
        for d in days:
            try:
                df = cached("inst", m, d, fn, today)
                if df is not None:
                    got.append(d)
                    out.append(df.assign(date=pd.Timestamp(d)))
            except (FetchError, KeyError, ValueError, IndexError) as e:
                err = str(e)
        if got and got[0] == days[0] and len(got) == len(days):
            status.good(name, f"最新 {got[0]}，共 {len(got)} 天")
        elif got:
            status.bad(name, f"只有 {len(got)}/{len(days)} 天，最新 {max(got)}，累計買賣超不完整 {err}")
        else:
            status.bad(name, f"抓不到 {err or '（可能尚未公布）'}")
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=INST_COLS + ["date"])


# ---------- 本益比、殖利率 ----------

def load_valuation(status, day):
    out = {}

    def twse():
        js = http_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date={day:%Y%m%d}&selectType=ALL&response=json")
        return js.get("fields"), js.get("data"), find_date(js.get("date"))

    def tpex():
        js = http_json("https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate", method="POST",
                       data={"date": f"{day:%Y/%m/%d}", "response": "json"})
        t = (js.get("tables") or [{}])[0]
        return t.get("fields"), t.get("data"), find_date(t.get("date"))

    for name, fn in (("上市本益比與殖利率", twse), ("上櫃本益比與殖利率", tpex)):
        try:
            fields, data, d = fn()
            if not data or d != day:
                status.bad(name, f"{day} 的資料尚未公布，這部分股票不會進入本益比/殖利率篩選")
                continue
            f = [clean(x) for x in fields]
            code = f.index("證券代號") if "證券代號" in f else f.index("股票代號")
            pe, dy, pb = f.index("本益比"), f.index("殖利率(%)"), f.index("股價淨值比")
            for r in data:
                out[clean(r[code])] = {"pe": num(r[pe]), "yield": num(r[dy]), "pb": num(r[pb])}
            status.good(name, str(d))
        except (FetchError, ValueError, IndexError) as e:
            status.bad(name, f"抓取失敗（{e}）")
    return out


# ---------- 大盤 ----------

def load_market(status, day):
    mk = {"date": day}
    rows, month = {}, day.replace(day=1)
    try:
        for _ in range(5):
            js = http_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={month:%Y%m%d}&response=json")
            for r in js.get("data") or []:
                rows[find_date(r[0])] = (num(r[4]), num(r[5]), num(r[2]))
            month = (month - timedelta(days=1)).replace(day=1)
    except (FetchError, IndexError) as e:
        status.bad("加權指數歷史", f"抓取失敗（{e}）")
    rows = {d: v for d, v in rows.items() if d and d <= day and v[0]}
    if day in rows:
        s = pd.Series({d: v[0] for d, v in rows.items()}).sort_index()
        close, chg, turnover = rows[day]
        mk.update(close=close, chg=chg, pct=chg / (close - chg) * 100 if chg is not None else None,
                  turnover=turnover / 1e8 if turnover else None,
                  ma20=s.tail(20).mean() if len(s) >= 20 else None, ma60=s.tail(60).mean() if len(s) >= 60 else None)
        status.good("加權指數", str(day))
    else:
        status.bad("加權指數", f"沒有 {day} 的資料")
    try:
        js = http_json(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={day:%Y%m%d}&response=json")
        if find_date(js.get("date")) != day or not js.get("data"):
            raise FetchError(f"{day} 尚未公布")
        inst = {"外資": 0, "投信": 0, "自營商": 0}
        for r in js["data"]:
            n, v = clean(r[0]), (num(r[3]) or 0) / 1e8
            if n.startswith("外資及陸資"):
                inst["外資"] += v
            elif n.startswith("投信"):
                inst["投信"] += v
            elif n.startswith("自營商"):
                inst["自營商"] += v
        mk["inst"] = inst
        status.good("上市三大法人買賣金額", str(day))
    except (FetchError, IndexError) as e:
        status.bad("上市三大法人買賣金額", str(e))
    return mk


# ---------- 國際行情與備援 ----------

def load_global(status, tickers, now=None):
    import yfinance as yf
    today, out, failed = (now or datetime.now(TPE)).date(), [], []
    for name, t in tickers.items():
        try:
            h = yf.Ticker(t).history(period="1mo", interval="1d", auto_adjust=False)["Close"].dropna()
            if len(h) < 2:
                raise ValueError
            d, last, prev = h.index[-1].date(), float(h.iloc[-1]), float(h.iloc[-2])
        except Exception:
            failed.append(name)
            continue
        if (today - d).days > 5:
            failed.append(f"{name}（只有 {d} 的舊資料，不採用）")
            continue
        out.append({"name": name, "ticker": t, "date": str(d), "close": last, "prev": prev,
                    "pct": None if t == "^TNX" else (last / prev - 1) * 100, "diff": last - prev})
    if out:
        status.good("國際行情（Yahoo，非官方）", f"{len(out)} 項")
    if failed:
        status.bad("國際行情", "抓不到：" + "、".join(failed))
    return out


def yahoo_backup(code):
    """官方資料不足時，用 Yahoo 補持股的歷史股價。成交量單位換成張。"""
    import yfinance as yf
    for suffix in (".TW", ".TWO"):
        try:
            h = yf.Ticker(code + suffix).history(period="8mo", auto_adjust=False).dropna(subset=["Close"])
        except Exception:
            continue
        if len(h) >= 2:
            df = pd.DataFrame({"date": pd.to_datetime(h.index.date), "code": code, "name": code, "open": h["Open"].values,
                               "high": h["High"].values, "low": h["Low"].values, "close": h["Close"].values,
                               "vol": h["Volume"].values / 1000})
            df["chg"] = df["close"].diff()
            for c in ("bid_p", "bid_v", "ask_p", "ask_v"):
                df[c] = None
            return df.assign(ex=0)
    return None


# ---------- 產業別 ----------

INDUSTRY = {"01": "水泥工業", "02": "食品工業", "03": "塑膠工業", "04": "紡織纖維", "05": "電機機械", "06": "電器電纜",
            "08": "玻璃陶瓷", "09": "造紙工業", "10": "鋼鐵工業", "11": "橡膠工業", "12": "汽車工業", "14": "建材營造",
            "15": "航運業", "16": "觀光餐旅", "17": "金融保險", "18": "貿易百貨", "20": "其他", "21": "化學工業",
            "22": "生技醫療", "23": "油電燃氣", "24": "半導體", "25": "電腦及週邊設備", "26": "光電", "27": "通信網路",
            "28": "電子零組件", "29": "電子通路", "30": "資訊服務", "31": "其他電子", "32": "文化創意", "33": "農業科技",
            "35": "綠能環保", "36": "數位雲端", "37": "運動休閒", "38": "居家生活"}


def load_industry(status, today):
    """{股號: 產業名稱}，每週更新一次。ETF 沒有產業別。"""
    CACHE.mkdir(exist_ok=True)
    p = CACHE / "industry.json"
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8"))
        if (today - date.fromisoformat(d["date"])).days < 7:
            return d["map"]
    out = {}
    for url, ck, ik in (("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "公司代號", "產業別"),
                        ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", "SecuritiesCompanyCode",
                         "SecuritiesIndustryCode")):
        try:
            for r in http_json(url):
                code, ind = str(r.get(ck, "")).strip(), str(r.get(ik, "")).strip().zfill(2)
                if code and ind in INDUSTRY:
                    out[code] = INDUSTRY[ind]
        except (FetchError, AttributeError, TypeError) as e:
            status.bad("產業別資料", f"抓取失敗（{e}），新聞與個股的產業比對會不完整")
    if out:
        p.write_text(json.dumps({"date": str(today), "map": out}, ensure_ascii=False), encoding="utf-8")
        return out
    return json.loads(p.read_text(encoding="utf-8"))["map"] if p.exists() else {}


# ---------- 盤中與收盤揭示價（證交所基本市況報導網站，非官方程式介面）----------

def parse_mis(js):
    out = {}
    for q in js.get("msgArray") or []:
        code = str(q.get("c", "")).strip()
        price = num(q.get("z")) or num(q.get("pz"))
        prev = num(q.get("y"))
        try:
            t = datetime.fromtimestamp(int(q["tlong"]) / 1000, TPE)
        except (KeyError, ValueError, TypeError):
            continue
        if not code or price is None:
            continue
        first = lambda x: num(str(x or "").split("_")[0])
        out[code] = {"c": price, "prev": prev, "o": num(q.get("o")) or price, "h": num(q.get("h")) or price,
                     "l": num(q.get("l")) or price, "v": num(q.get("v")) or 0, "bp": first(q.get("b")),
                     "bv": first(q.get("g")), "ap": first(q.get("a")), "av": first(q.get("f")), "time": t}
    return out


def fetch_mis(status, keys):
    """keys 例如 ["tse_2330.tw", "otc_8069.tw", "tse_t00.tw"]。回傳 {股號: 報價}。"""
    try:
        http("https://mis.twse.com.tw/stock/index.jsp", tries=2)  # 先取得網站 cookie
    except FetchError:
        pass
    out, failed = {}, 0
    for i in range(0, len(keys), 50):
        part = "|".join(keys[i:i + 50])
        try:
            out.update(parse_mis(http_json(f"https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={part}&json=1&delay=0",
                                           tries=2)))
        except FetchError:
            failed += 1
            if failed >= 3 and not out:
                break
    if out:
        status.good("即時揭示價（證交所基本市況報導）", f"{len(out)} 檔")
        if failed:
            status.bad("即時揭示價", f"有 {failed} 批抓取失敗，部分股票仍顯示前一次收盤")
    else:
        status.bad("即時揭示價", "抓不到（可能被擋或網站維護），股價維持前一次收盤")
    return out
