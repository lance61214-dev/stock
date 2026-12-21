"""技術指標，全部自己計算。輸入為單一股票、依日期由舊到新排序的表格。"""


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def add_indicators(df):
    d = df.copy()
    c = d["close"].astype(float)
    for n in (5, 10, 20, 60):
        d[f"ma{n}"] = c.rolling(n).mean()
    d["vol20"] = d["vol"].astype(float).rolling(20).mean()

    # RSI(14)，Wilder 平滑
    diff = c.diff()
    gain = diff.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    loss = (-diff.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    d["rsi"] = (100 * gain / (gain + loss)).where(gain + loss > 0, 50).where(gain.notna())

    # MACD(12,26,9)
    dif = ema(c, 12) - ema(c, 26)
    d["dif"], d["dea"] = dif, ema(dif, 9)
    d["macd_hist"] = d["dif"] - d["dea"]
    d.loc[d.index[:34], ["dif", "dea", "macd_hist"]] = float("nan")  # 前 34 天還不準

    # KD(9,3,3)，初始值 50
    low9 = d["low"].astype(float).rolling(9).min()
    high9 = d["high"].astype(float).rolling(9).max()
    rsv = ((c - low9) / (high9 - low9) * 100).where(high9 > low9, 50)
    ks, ds, k, dd = [], [], 50.0, 50.0
    for lo, v in zip(low9, rsv):
        if lo != lo:
            ks.append(float("nan")), ds.append(float("nan"))
            continue
        k = k * 2 / 3 + v / 3
        dd = dd * 2 / 3 + k / 3
        ks.append(k), ds.append(dd)
    d["k"], d["d"] = ks, ds
    return d
