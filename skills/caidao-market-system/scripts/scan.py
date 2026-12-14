#!/usr/bin/env python3
"""财道裸K扫描 v1：币安现货日线。
先看 BTC 日线定势，再扫流动性前列的 USDT 现货品种，判定：
- 黑马出世（连续3根以上阳线、实体递增、收盘/高低点依次抬高、温和放量）
- 黑马陨落逃顶（收盘跌破攻击性阳线最低价）
- 1+3 确认（大1创新低阳线后，10天内小3收盘创新高阳线，小1~小3收盘均在大1收盘之上）
只报符合标准的，不替用户下单。
"""
import json, urllib.request, datetime, sys

BASE = "https://data-api.binance.vision/api/v3"
TZ = datetime.timezone(datetime.timedelta(hours=8))

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=25) as r:
        return json.load(r)

def klines(sym, limit=150):
    raw = get(f"/klines?symbol={sym}&interval=1d&limit={limit}")
    out = []
    for k in raw:
        out.append(dict(t=k[0], o=float(k[1]), h=float(k[2]), l=float(k[3]),
                        c=float(k[4]), v=float(k[5])))
    return out[:-1]  # 只看已收盘日线

def yang(k): return k['c'] > k['o']
def body(k): return abs(k['c'] - k['o'])

def heima_chushi(ks):
    """最近一根收盘日线是否为黑马出世的第三根（或以上）。返回说明或 None。"""
    if len(ks) < 30: return None
    # 找末尾连续阳线段
    i = len(ks) - 1
    seg = []
    while i >= 0 and yang(ks[i]):
        seg.append(ks[i]); i -= 1
    seg.reverse()
    if len(seg) < 3: return None
    last3 = seg[-3:]
    if not (body(last3[0]) < body(last3[1]) < body(last3[2])): return None
    if not (last3[0]['c'] < last3[1]['c'] < last3[2]['c']): return None
    if not (last3[0]['l'] < last3[1]['l'] < last3[2]['l']): return None
    if not (last3[0]['h'] < last3[1]['h'] < last3[2]['h']): return None
    # 温和放量：量依次放大且当天不超过前一天 2 倍
    if not (last3[0]['v'] < last3[1]['v'] < last3[2]['v']): return None
    if last3[2]['v'] > 2 * last3[1]['v'] or last3[1]['v'] > 2 * last3[0]['v']: return None
    # 相对低位：出世前 60 天内，段起点低点在下半区
    window = ks[-63:-3]
    if window:
        lo = min(k['l'] for k in window); hi = max(k['h'] for k in window)
        pos = (seg[0]['l'] - lo) / (hi - lo) if hi > lo else 0
        if pos > 0.5: return None
    else:
        pos = 0
    gain = (last3[2]['c'] / last3[2]['o'] - 1) * 100
    return (f"黑马出世：连续{len(seg)}根阳线，实体递增、收盘与高低点依次抬高、温和放量；"
            f"出世日涨幅{gain:.1f}%（{'槽一' if gain>=6 else '槽二/三'}）；"
            f"相对低位分位{pos:.0%}。次日过出世最高价 {last3[2]['h']:.6g} 买1成，"
            f"止损出世最低价 {last3[2]['l']:.6g} 下2%")

def yunluo(ks):
    """黑马陨落逃顶：最近收盘跌破此前攻击性阳线（收盘创新高阳线）最低价。"""
    if len(ks) < 30: return None
    # 找最近 20 天内收盘价最高的阳线作为攻击性阳线
    window = ks[-11:-1]
    atk = max((k for k in window if yang(k)), key=lambda k: k['c'], default=None)
    if atk is None: return None
    last, prev = ks[-1], ks[-2]
    # 只报刚跌破的：昨天收盘还在攻击阳最低价之上，今天收盘跌破
    if last['c'] < atk['l'] <= prev['c']:
        return (f"陨落逃顶：收盘 {last['c']:.6g} 已跌破攻击性阳线最低价 {atk['l']:.6g}"
                f"（攻击阳收盘 {atk['c']:.6g}），机构不再进攻，获利出局等下一波段")
    return None

def one_plus_three(ks):
    """1+3 确认：10天内大1（创新低阳线）+小3（收盘创新高阳线）刚确认。"""
    if len(ks) < 40: return None
    n = len(ks)
    # 小3 = 最近一根阳线且收盘为近10天最高
    s3 = ks[-1]
    if not yang(s3): return None
    if s3['c'] < max(k['c'] for k in ks[-11:-1]): return None
    # 往前找大1：创新低阳线（低点为其前20天最低），在小3前3~9天
    for back in range(3, 10):
        d1 = ks[n - 1 - back]
        if not yang(d1): continue
        prev = ks[n - 1 - back - 20:n - 1 - back]
        if prev and d1['l'] > min(k['l'] for k in prev): continue
        mids = ks[n - back:n - 1]
        if all(k['c'] > d1['c'] for k in mids) and s3['v'] > d1['v']:
            days = back + 1
            strength = '强确认' if days <= 4 else ('次强确认' if days <= 7 else '弱强确认')
            return (f"1+3确认（{days}天，{strength}）：大1收盘 {d1['c']:.6g}，"
                    f"小3收盘创新高 {s3['c']:.6g} 且放量；回落大1/小3附近金字塔买入，"
                    f"止损大1最低价 {d1['l']:.6g} 下2%")
    return None

def btc_trend():
    ks = klines('BTCUSDT')
    last = ks[-1]
    ma60 = sum(k['c'] for k in ks[-60:]) / 60
    hi20 = max(k['h'] for k in ks[-20:]); lo20 = min(k['l'] for k in ks[-20:])
    d = datetime.datetime.fromtimestamp(last['t']/1000, TZ).strftime('%m-%d')
    return (f"BTC日线（{d}收盘 {last['c']:.0f}）：60日均价 {ma60:.0f}，"
            f"价格在均价{'之上' if last['c']>ma60 else '之下'}；近20天高 {hi20:.0f} / 低 {lo20:.0f}")

def main():
    top_n = int(sys.argv[1]) if len(sys.argv) > 1 else 80
    print(btc_trend())
    tickers = get("/ticker/24hr")
    stable = {'USDC','USD1','USDE','FDUSD','TUSD','DAI','USDP','PYUSD','RLUSD','USDG'}
    usdt = [t for t in tickers if t['symbol'].endswith('USDT')
            and t['symbol'][:-4] not in stable
            and not t['symbol'][:-4].endswith('B')  # 代币化股票
            and not any(x in t['symbol'] for x in ('UP','DOWN','BULL','BEAR'))]
    usdt.sort(key=lambda t: float(t['quoteVolume']), reverse=True)
    symbols = [t['symbol'] for t in usdt[:top_n]]
    print(f"扫描币安现货 USDT 品种 {len(symbols)} 个（按24h成交额排序）…")
    hits = []
    for sym in symbols:
        try:
            ks = klines(sym)
        except Exception:
            continue
        for fn in (heima_chushi, one_plus_three, yunluo):
            r = fn(ks)
            if r:
                hits.append((sym, ks[-1]['c'], r))
    if not hits:
        print("本轮没有符合标准的品种。")
    for sym, price, r in hits:
        print(f"\n{sym} 现价 {price:.6g}\n  {r}")

if __name__ == '__main__':
    main()
