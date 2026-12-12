# -*- coding: utf-8 -*-
"""
15 分钟均线排列提醒

只做一件事：
    当 15 分钟 MA5/MA10/MA20/MA30 由「混合」转为「单边排列」时，发一封邮件。

只负责提醒，不含任何交易逻辑。

合约代号用 B、E 表示，具体标识可用环境变量 INST_B / INST_E 覆盖。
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
LOOKBACK_BARS = 16         # 回看 16 根（4 小时），容忍 GitHub 定时任务的延迟
FETCH_BARS = 300           # 只算均线，300 根足够
BJ = timezone(timedelta(hours=8))

_ENC = {"B": "QlRDLVVTRFQtU1dBUA==", "E": "RVRILVVTRFQtU1dBUA=="}
INSTRUMENTS = [
    (code, os.environ.get(f"INST_{code}") or base64.b64decode(enc).decode())
    for code, enc in _ENC.items()
]


def fetch(inst, n=FETCH_BARS):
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


def scan(df, last_ts):
    """返回最近 LOOKBACK_BARS 根里，发生「混合 → 单边排列」的信号"""
    f = df
    for n in (5, 10, 20, 30):
        f[f"s{n}"] = f["close"].rolling(n).mean()

    bull = (f.s5 > f.s10) & (f.s10 > f.s20) & (f.s20 > f.s30)
    bear = (f.s5 < f.s10) & (f.s10 < f.s20) & (f.s20 < f.s30)
    state = pd.Series(np.where(bull, 1, np.where(bear, -1, 0)), index=f.index)
    prev = state.shift(1)

    out = []
    for i in range(len(f) - LOOKBACK_BARS, len(f)):
        if i < 40:
            continue
        if not (prev.iloc[i] == 0 and state.iloc[i] != 0):
            continue                      # 必须是「混合 → 单边」
        ts = int(f.index[i].timestamp() * 1000)
        if ts <= last_ts:
            continue
        out.append(dict(ts=ts, time=f.index[i].tz_convert(BJ)))
    return out


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"last_sig_ts": {}, "last_run_date": ""}


def save_state(st):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def send_mail(subject, body):
    user = (os.environ.get("MAIL_USER") or "").strip()
    pwd = (os.environ.get("MAIL_PASS") or "").strip()
    to = (os.environ.get("MAIL_TO") or "").strip() or user
    if not user or not pwd:
        raise RuntimeError("未配置 MAIL_USER 或 MAIL_PASS")
    if not to:
        raise RuntimeError("MAIL_TO 为空，且 MAIL_USER 也为空，无法确定收件人")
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


def main():
    st = load_state()
    st.setdefault("last_sig_ts", {})
    now_bj = datetime.now(BJ)

    # 测试模式：只发一封测试邮件，不扫描
    if os.environ.get("TEST_MAIL", "").strip().lower() in ("1", "true"):
        send_mail("邮件", "测试")
        return

    hit = []

    for code, inst in INSTRUMENTS:
        try:
            df = fetch(inst)
        except Exception as e:
            print(f"{code} 数据获取失败: {e}")
            continue
        if len(df) < 60:
            print(f"{code} 数据不足")
            continue
        prev_ts = st["last_sig_ts"].get(code, 0)
        sigs = scan(df, prev_ts)
        hit += [(code, s) for s in sigs]
        st["last_sig_ts"][code] = max([prev_ts] + [s["ts"] for s in sigs])
        if not sigs:
            print(f"{code}：最近 {LOOKBACK_BARS} 根无新排列")

    if hit:
        codes = [c for c, _ in INSTRUMENTS if any(h[0] == c for h in hit)]
        send_mail("邮件", "，".join(f"{c}出现信号" for c in codes))

    today = now_bj.strftime("%Y-%m-%d")
    if st.get("last_run_date") != today:
        st["last_run_date"] = today
    save_state(st)


if __name__ == "__main__":
    main()
