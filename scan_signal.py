# -*- coding: utf-8 -*-
"""
永续合约信号扫描 + 邮件提醒（GitHub Actions 版）

监控两个品种，代号 B 和 E。

规则：
  ① 15m 四线 SMA(5/10/20/30) 由「混合」转为单边排列（形成那根才是信号）
  ② 同根 RSI(14)：空头 0~50，多头 60~100
  ③ 1h 三线 SMA(5/10/20) 同向排列（取上一个完整小时）
  ④ 日线三线 SMA(5/10/20) 同向排列（取上一根已收盘日线）
  ⑤ 止损 = 破坏点 → 信号那根 的区间极值（多取最低、空取最高）
  ⑥ 止盈 = 2R，止损距离 1%~5%

合约代码不写在文件里，通过环境变量 INST_B / INST_E 提供；
未提供时使用内置编码值。
"""
import base64
import json
import os
import smtplib
import ssl
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText
from email.header import Header

import numpy as np
import pandas as pd

STATE_FILE = "state.json"
BASE_URL = ("https://www.okx.com/api/v5/market/history-candles"
            "?instId={inst}&bar=15m&limit=100")
LOOKBACK_BARS = 3
BJ = timezone(timedelta(hours=8))

# 代号 → 合约标识（不入库明文，可用环境变量覆盖）
_ENC = {"B": "QlRDLVVTRFQtU1dBUA==", "E": "RVRILVVTRFQtU1dBUA=="}
INSTRUMENTS = [
    (code, os.environ.get(f"INST_{code}") or base64.b64decode(enc).decode())
    for code, enc in _ENC.items()
]


# ---------------------------------------------------------------- 数据
def fetch(inst, n=2600):
    url = BASE_URL.format(inst=inst)
    rows, cursor = [], None
    while len(rows) < n:
        u = url if cursor is None else url + f"&after={cursor}"
        data = None
        for attempt in range(4):
            try:
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    data = json.loads(r.read().decode()).get("data", [])
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(2 * (attempt + 1))
        if not data:
            break
        rows += data
        cursor = data[-1][0]
    df = pd.DataFrame([r[:5] for r in rows], columns=["ts", "open", "high", "low", "close"])
    df["dt"] = pd.to_datetime(df["ts"].astype("int64"), unit="ms", utc=True)
    df = df.drop_duplicates("dt").sort_values("dt").set_index("dt")
    return df[["open", "high", "low", "close"]].astype(float)


# ---------------------------------------------------------------- 信号
def scan(df, last_sig_ts):
    f = df
    for n in (5, 10, 20, 30):
        f[f"s{n}"] = f["close"].rolling(n).mean()
    d = f["close"].diff()
    g = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    ls = (-d).clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    f["rsi"] = 100 - 100 / (1 + g / ls.replace(0, np.nan))

    bull = (f.s5 > f.s10) & (f.s10 > f.s20) & (f.s20 > f.s30)
    bear = (f.s5 < f.s10) & (f.s10 < f.s20) & (f.s20 < f.s30)
    state = pd.Series(np.where(bull, 1, np.where(bear, -1, 0)), index=f.index)
    prev = state.shift(1)
    broken = (prev != 0) & (state == 0)
    bpos = pd.Series(np.where(broken, np.arange(len(f)), np.nan), index=f.index).ffill()

    h = pd.DataFrame({"close": df["close"].resample("1h").last()}).dropna()
    h["a"] = h["close"].rolling(5).mean()
    h["b"] = h["close"].rolling(10).mean()
    h["c"] = h["close"].rolling(20).mean()
    hb = (h["a"] > h["b"]) & (h["b"] > h["c"])
    hs = (h["a"] < h["b"]) & (h["b"] < h["c"])

    dd = pd.DataFrame({"close": df["close"].resample("1D").last()}).dropna()
    dd["a"] = dd["close"].rolling(5).mean()
    dd["b"] = dd["close"].rolling(10).mean()
    dd["c"] = dd["close"].rolling(20).mean()
    du = (dd["a"] > dd["b"]) & (dd["b"] > dd["c"])
    dn = (dd["a"] < dd["b"]) & (dd["b"] < dd["c"])

    def align(s, delta):
        z = s.copy()
        z.index = z.index + delta
        return z.reindex(f.index, method="ffill")

    HU = align(hb, pd.Timedelta(hours=1)).fillna(False).values
    HD = align(hs, pd.Timedelta(hours=1)).fillna(False).values
    DU = align(du, pd.Timedelta(days=1)).fillna(False).values
    DD = align(dn, pd.Timedelta(days=1)).fillna(False).values

    o, hi, lo, c = f["open"].values, f["high"].values, f["low"].values, f["close"].values
    rsi = f["rsi"].values
    stt = state.values
    bp = bpos.values
    idx = f.index

    out = []
    for i in range(len(f) - LOOKBACK_BARS, len(f)):
        if i < 40:
            continue
        side = 0
        if prev.iloc[i] == 0 and stt[i] == 1 and HU[i] and DU[i] and 60 < rsi[i] < 100:
            side = 1
        elif prev.iloc[i] == 0 and stt[i] == -1 and HD[i] and DD[i] and 0 < rsi[i] < 50:
            side = -1
        if side == 0:
            continue
        b = bp[i]
        if np.isnan(b) or i - int(b) < 1:
            continue
        b = int(b)
        sl = lo[b:i + 1].min() if side == 1 else hi[b:i + 1].max()
        cc = c[i]
        dist = (cc - sl) / cc if side == 1 else (sl - cc) / cc
        if not (0.01 <= dist <= 0.05):
            continue
        ts = int(idx[i].timestamp() * 1000)
        if ts <= last_sig_ts:
            continue
        out.append(dict(ts=ts, time=idx[i].tz_convert(BJ), side=side, entry=cc,
                        stop=sl, dist=dist, rsi=rsi[i]))
    return out


# ---------------------------------------------------------------- 状态
def load_state():
    st = {"last_sig_ts": {}, "last_run_date": ""}
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                old = json.load(f)
            if isinstance(old.get("last_sig_ts"), dict):
                st.update(old)
            else:
                st["last_run_date"] = old.get("last_run_date", "")
        except Exception:
            pass
    return st


def save_state(st):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 邮件
def send_mail(subject, body):
    user = os.environ.get("MAIL_USER", "")
    pwd = os.environ.get("MAIL_PASS", "")
    to = os.environ.get("MAIL_TO", user)
    if not user or not pwd:
        print("[跳过邮件] 未配置 MAIL_USER / MAIL_PASS")
        return
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = user
    msg["To"] = to
    host = "smtp.qq.com" if "qq.com" in user else (
        "smtp.163.com" if "163.com" in user else "smtp." + user.split("@")[1])
    with smtplib.SMTP_SSL(host, 465, context=ssl.create_default_context()) as s:
        s.login(user, pwd)
        s.send_message(msg)
    print(f"[已发邮件] {subject} / {body}")


# ---------------------------------------------------------------- 主流程
def main():
    st = load_state()
    now_bj = datetime.now(BJ)
    hit = []

    for code, inst in INSTRUMENTS:
        try:
            df = fetch(inst)
        except Exception as e:
            print(f"{code} 数据获取失败: {e}")
            continue
        if len(df) < 100:
            print(f"{code} 数据不足")
            continue
        prev_ts = st["last_sig_ts"].get(code, 0)
        sigs = scan(df, prev_ts)
        for s in sigs:
            s["code"] = code
        hit += sigs
        if not sigs:
            print(f"{code}：最近 {LOOKBACK_BARS} 根无新信号")
        st["last_sig_ts"][code] = max([prev_ts] + [s["ts"] for s in sigs])

    if hit:
        codes = [c for c, _ in INSTRUMENTS if any(s["code"] == c for s in hit)]
        send_mail("邮件", "，".join(f"{c}出现信号" for c in codes))

    today = now_bj.strftime("%Y-%m-%d")
    if st.get("last_run_date") != today:
        st["last_run_date"] = today
    save_state(st)


if __name__ == "__main__":
    main()
