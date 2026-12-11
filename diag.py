# -*- coding: utf-8 -*-
"""诊断：放大窗口 + 打印日线/1h 排列状态"""
import pandas as pd
import numpy as np
import scan_signal as S

for code, inst in S.INSTRUMENTS:
    df = S.fetch(inst)
    f = df.copy()
    for n in (5, 10, 20, 30):
        f[f"s{n}"] = f["close"].rolling(n).mean()

    dd = pd.DataFrame({"close": df["close"].resample("1D").last()}).dropna()
    dd["a"] = dd["close"].rolling(5).mean()
    dd["b"] = dd["close"].rolling(10).mean()
    dd["c"] = dd["close"].rolling(20).mean()
    dd["bull"] = (dd.a > dd.b) & (dd.b > dd.c)
    dd["bear"] = (dd.a < dd.b) & (dd.b < dd.c)

    h = pd.DataFrame({"close": df["close"].resample("1h").last()}).dropna()
    h["a"] = h["close"].rolling(5).mean()
    h["b"] = h["close"].rolling(10).mean()
    h["c"] = h["close"].rolling(20).mean()
    h["bull"] = (h.a > h.b) & (h.b > h.c)
    h["bear"] = (h.a < h.b) & (h.b < h.c)

    print(f"\n===== {code} =====")
    print("最近 5 根日线排列：")
    print(dd[["close", "a", "b", "c", "bull", "bear"]].tail(5).to_string(
        float_format=lambda x: f"{x:,.1f}"))
    print("最近 4 根 1h 排列：")
    print(h[["close", "a", "b", "c", "bull", "bear"]].tail(4).to_string(
        float_format=lambda x: f"{x:,.1f}"))

    S.LOOKBACK_BARS = 400
    sigs = S.scan(df, 0)
    print(f"最近 400 根（约 4 天）信号数：{len(sigs)}")
    for s in sigs:
        print(f"  {s['time']:%m-%d %H:%M} {'多' if s['side']==1 else '空'} "
              f"入场 {s['entry']:,.1f} 距离 {s['dist']*100:.2f}%")
    S.LOOKBACK_BARS = 3
