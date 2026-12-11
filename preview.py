# -*- coding: utf-8 -*-
"""本地预览：把回看窗口放大到 96 根，看看邮件长什么样（不发信）"""
import scan_signal as S

S.LOOKBACK_BARS = 400
out = []
for code, inst in S.INSTRUMENTS:
    df = S.fetch(inst)
    sigs = S.scan(df, 0)
    for s in sigs:
        s["code"] = code
    print(f"{code} 最近 24 小时信号 {len(sigs)} 个")
    out += sigs

out.sort(key=lambda x: x["time"])
if out:
    print("\n" + "=" * 46)
    print("邮件预览")
    print("=" * 46)
    for s in out:
        d = "做多" if s["side"] == 1 else "做空"
        print(f"【{s['code']}】{d}")
        print(f"  信号时间  {s['time']:%m-%d %H:%M} 北京时间")
        print(f"  入场价    {s['entry']:,.2f}")
        print(f"  止损价    {s['stop']:,.2f}  （距离 {s['dist']*100:.2f}%）")
        print(f"  止盈价    {s['tp']:,.2f}  （2R）")
        print(f"  RSI       {s['rsi']:.1f}")
        print()
else:
    print("24 小时内也没有信号")
