#!/usr/bin/env python3
"""财道136体系进场信号检查：每 15 分钟跑一次。

规则（财道本人定稿，见 skill）：
- 总纲：按照 1 小时来等四个位置，然后 15 分钟等进场信号。
- 行情以币安为准：data-api.binance.vision，备用 api.binance.us。
- 信号只看 15 分钟，两情相悦确认才有效：
  做多 = MA5/MA10 双金叉 + MACD 快慢线双金叉（最多相差三根 K 线），
         双金叉后 MACD 第一根绿收盘，第二根开盘进场多；
  做空 = 双死叉，第一根红收盘，第二根开盘进场空。
- 四个位置：
  顺势 空中加油多 / 死亡死叉空：第 1 次信号进一层仓，第 2 次进三层仓，第 3 次进六层仓。
  逆势 底部反弹多 / 高位回调空：第 1 次信号错开，第 2 次进一层仓，第 3 次进三层仓，第 4 次进六层仓。
- 信号次数按一单来数：脚本在 signal_state.json 里记住每一单的状态
  （已进几层、是哪个位置、生命线破没破），同方向信号依次是第 1、2、3 次，
  不是每个信号都算第 1 次。
- 补仓关键看 1 小时 MACD：做多补仓绿不能出，做空补仓红不能出；
  反向颜色走出来了，不管多少仓位在，都带上止损，不再补仓，开始移动止损；
  移动止损做好了，这一单就结束了，下一次信号重新按 136 进。
- 等信号时 1 小时 MACD 变色，机会取消、位置翻转（2026-12-13 财道定）：
  等高位回调空（15 分钟第二次死叉）时 1 小时 MACD 出红了，空的机会就没有了，
  接下来看 1 小时生命线：价格还在生命线之上没被跌破，就转等空中加油多，
  从 15 分钟两情相悦金叉确认进场多；等底部反弹多时 1 小时 MACD 出绿了同理，
  转等死亡死叉空。补仓信号也一样：反向颜色出来了就不补仓，不提醒。
- 1 小时生命线破位，位置翻转：等空中加油多时生命线被跌破，转等底部反弹多，
  第一次金叉错开、第二次确认进一层仓；等死亡死叉空时生命线被突破同理，
  转等高位回调空，第一次死叉错开、第二次确认进一层仓。
- 补仓时生命线破位，错开一次（2026-12-14 财道定）：
  已经进了一层仓的顺势单，补仓信号来的时候 1 小时生命线被跌破（空中加油多）
  或被突破（死亡死叉空），这次补仓信号错开，等下一次信号再按原来的 136
  补三层仓（之后补六层仓同理），并带上止损。
- 放量信号不进场、不补仓（2026-12-14 财道定）：看进场位置按照前三根带止损的距离，
  止损距离超过进场价的 1%（100 倍杠杆下超过百分之百）就是放量金叉/死叉；
  放量时不进场、不补仓，已经有一层仓的就一层仓拿着，等下一次温和金叉/死叉
  确认再按 136 进场/补仓。必须是温和金叉或者死叉才可以进场。
- 止损：进场位往前数 15 分钟的三根，做多取最低点再低一点点，做空取最高点再高一点点。
- 止盈：空中加油多看 1 小时前高，底部反弹多看 1 小时生命线，
  高位回调空看 1 小时生命线，死亡死叉空看 1 小时前低；同时移动止损。

输出：
- 有新确认的进场信号：打印 ALERT 开头的多行文本。
- 没有：只打印 NO_SIGNAL。
已处理过的信号和每一单的状态记在同目录 signal_state.json 里，不重复提醒、不重复计数。
"""
import json
import os
import urllib.request
import datetime

BASES = ['https://data-api.binance.vision', 'https://api.binance.us']
SYMBOLS = ['ETHUSDT']  # 用户要求：只看 ETH
# 监控时段：07:30–24:00；00:00–07:30 不盯盘、不提醒
TZ = datetime.timezone(datetime.timedelta(hours=8))
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, 'signal_state.json')
CAMPAIGN_TIMEOUT_MS = 72 * 3600 * 1000  # 一单超过 72 小时没有新信号，状态作废


def fetch(base, sym, interval, limit):
    url = f'{base}/api/v3/klines?symbol={sym}&interval={interval}&limit={limit}'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def klines(sym, interval, limit):
    last_err = None
    for base in BASES:
        try:
            return fetch(base, sym, interval, limit)
        except Exception as e:
            last_err = e
    raise last_err


def ema_series(vals, n):
    k = 2 / (n + 1)
    out = []
    e = vals[0]
    for v in vals:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def calc(kl):
    c = [float(k[4]) for k in kl]
    h = [float(k[2]) for k in kl]
    l = [float(k[3]) for k in kl]
    t = [int(k[0]) for k in kl]
    e12 = ema_series(c, 12)
    e26 = ema_series(c, 26)
    dif = [a - b for a, b in zip(e12, e26)]
    dea_raw = ema_series(dif[25:], 9)
    dea = [None] * 25 + dea_raw
    hist = [None if dea[i] is None else 2 * (dif[i] - dea[i]) for i in range(len(c))]
    ma5 = [None] * 4 + [sum(c[j - 4:j + 1]) / 5 for j in range(4, len(c))]
    ma10 = [None] * 9 + [sum(c[j - 9:j + 1]) / 10 for j in range(9, len(c))]
    ma60 = [None] * 59 + [sum(c[j - 59:j + 1]) / 60 for j in range(59, len(c))]
    return dict(c=c, h=h, l=l, t=t, dif=dif, dea=dea, hist=hist,
                ma5=ma5, ma10=ma10, ma60=ma60)


def cross_up(a, b, i):
    return a[i - 1] is not None and b[i - 1] is not None and a[i - 1] <= b[i - 1] and a[i] > b[i]


def cross_down(a, b, i):
    return a[i - 1] is not None and b[i - 1] is not None and a[i - 1] >= b[i - 1] and a[i] < b[i]


def find_double_cross(d, direction, upto):
    """在 upto（含）之前找最近的一次两情相悦：返回 (ma_cross_idx, macd_cross_idx) 或 None。
    两次交叉最多相差三根 K 线。"""
    for i in range(upto, max(1, upto - 60), -1):
        ma_x = cross_up(d['ma5'], d['ma10'], i) if direction == 'long' else cross_down(d['ma5'], d['ma10'], i)
        if not ma_x:
            continue
        for j in range(max(1, i - 3), min(len(d['c']), i + 4)):
            macd_x = cross_up(d['dif'], d['dea'], j) if direction == 'long' else cross_down(d['dif'], d['dea'], j)
            if macd_x:
                return (i, j)
    return None


def load_state():
    try:
        with open(STATE_FILE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def run_len(hist):
    """数 MACD 柱子当前连续同色几根（只数已收盘的）。"""
    s = [1 if h is not None and h > 0 else (-1 if h is not None and h < 0 else 0) for h in hist]
    if not s or s[-1] == 0:
        return 0, 0
    n_run = 1
    for v in reversed(s[:-1]):
        if v == s[-1]:
            n_run += 1
        else:
            break
    return n_run, s[-1]


def fmt_time(ts):
    return datetime.datetime.fromtimestamp(ts / 1000, TZ).strftime('%m-%d %H:%M')


def position_of(direction, above):
    if direction == 'long':
        return ('空中加油多', 'shun') if above else ('底部反弹多', 'ni')
    return ('高位回调空', 'ni') if above else ('死亡死叉空', 'shun')


def check_symbol(sym, state):
    """返回 alert 列表。只看已收盘的 K 线（最后一条是正在走的，不算）。"""
    d15 = calc(klines(sym, '15m', 220))
    d1h = calc(klines(sym, '1h', 120))
    d4h = calc(klines(sym, '4h', 120))
    n = len(d15['c']) - 2  # 最后一条已收盘的 15 分钟 K 线
    if n < 70:
        return []
    # 1 小时状态
    m = len(d1h['c']) - 2  # 最后一条已收盘的 1 小时 K 线
    price_1h = d1h['c'][m]
    life_1h = d1h['ma60'][m]
    above = price_1h > life_1h
    macd_1h = d1h['hist'][m]
    green_1h = macd_1h is not None and macd_1h > 0
    red_1h = macd_1h is not None and macd_1h < 0
    price = d15['c'][n]
    now_ms = int(datetime.datetime.now(TZ).timestamp() * 1000)

    campaigns = state.setdefault('_campaigns', {}).setdefault(sym, {})

    def profit_color(direction):
        # 1 小时 MACD 走出对持仓有利的颜色：做多出绿、做空出红
        return green_1h if direction == 'long' else red_1h

    def premise_ok(direction):
        # 补仓/逆势进场前提：做多要 1 小时还是下跌的红，做空要还是上涨的绿
        return red_1h if direction == 'long' else green_1h

    # ---- 一单状态维护：移动止损了、到目标/止损了、太久没信号了，这一单就结束 ----
    for direction in list(campaigns.keys()):
        camp = campaigns[direction]
        close = False
        if camp.get('layers', 0) == 0:
            # 逆势等第二次信号时 1 小时变色，机会取消
            if profit_color(direction):
                close = True
        else:
            # 进场时 1 小时还没变色，现在变色了：开始移动止损，这一单结束，
            # 下一次信号重新按 136 进
            if camp.get('entered_pre_move') and profit_color(direction):
                close = True
            # 到止损或到目标，这一单结束
            # 一层仓时止损可能还没带上（正常补到三层仓后才带），
            # 所以止损触发只在补过仓之后才算这一单结束
            stop = camp.get('stop') if camp.get('layers', 0) >= 4 else None
            target = camp.get('target')
            if direction == 'long':
                if stop is not None and d15['l'][n] <= stop:
                    close = True
                if target is not None and d15['h'][n] >= target:
                    close = True
            else:
                if stop is not None and d15['h'][n] >= stop:
                    close = True
                if target is not None and d15['l'][n] <= target:
                    close = True
        if now_ms - camp.get('last_signal_ts', 0) > CAMPAIGN_TIMEOUT_MS:
            close = True
        if close:
            del campaigns[direction]

    # ---- 找新确认的信号 ----
    fresh = []
    for direction in ('long', 'short'):
        xc = find_double_cross(d15, direction, n)
        if xc is None:
            continue
        ma_i, macd_i = xc
        c0 = max(ma_i, macd_i)  # 双叉完成的那根
        if n - c0 > 6:
            continue  # 双叉完成超过 6 根 K 线了，不是新信号
        first_bar = None
        for k in range(c0, n + 1):
            hv = d15['hist'][k]
            if hv is None:
                continue
            if (direction == 'long' and hv > 0) or (direction == 'short' and hv < 0):
                first_bar = k
                break
        if first_bar is None:
            continue
        if n - first_bar > 1:
            continue  # 确认已经是两根以前的事，不再提醒
        key = f'{sym}-{direction}-{d15["t"][first_bar]}'
        if state.get(key):
            continue  # 这个信号已经处理过了，不重复提醒、不重复计数
        fresh.append((d15['t'][first_bar], direction, ma_i, macd_i, first_bar, key))
    fresh.sort()

    alerts = []
    for sig_ts, direction, ma_i, macd_i, first_bar, key in fresh:
        state[key] = datetime.datetime.now(TZ).strftime('%Y-%m-%d %H:%M')
        pos, kind = position_of(direction, above)
        camp = campaigns.get(direction)
        cross_txt = '金叉' if direction == 'long' else '死叉'
        # 止损：进场位往前数 15 分钟的三根极值外一点点
        if direction == 'long':
            stop = min(d15['l'][n - 2:n + 1])
            stop_txt = f'止损带在进场位往前数 15 分钟的三根最低点 {stop:.2f} 再低一点点'
        else:
            stop = max(d15['h'][n - 2:n + 1])
            stop_txt = f'止损带在进场位往前数 15 分钟的三根最高点 {stop:.2f} 再高一点点'

        # 放量判断：止损距离超过进场价的 1%（100 倍杠杆下超过百分之百）就是放量
        stop_dist_pct = abs(price - stop) / price * 100 if price else 0
        fangliang = stop_dist_pct > 1.0 + 1e-6  # 正好 1% 不算超过，是温和信号

        def target_level(p):
            if p == '空中加油多':
                return max(d1h['h'][max(0, m - 23):m + 1])
            if p == '死亡死叉空':
                return min(d1h['l'][max(0, m - 23):m + 1])
            return life_1h

        def start_campaign(step, layers, p, k):
            campaigns[direction] = {
                'position': p, 'kind': k, 'step': step, 'layers': layers,
                'entry_price': price,
                'entry_time': datetime.datetime.now(TZ).strftime('%Y-%m-%d %H:%M'),
                'last_signal_ts': sig_ts,
                'skip_used': False,
                'entered_pre_move': premise_ok(direction),
                'stop': stop if layers > 0 else None,
                'target': target_level(p) if layers > 0 else None,
            }
            return campaigns[direction]

        def close_opposite():
            opp = 'short' if direction == 'long' else 'long'
            campaigns.pop(opp, None)

        seq = None
        layer = None
        alert_pos = pos
        skip_note = ''
        if camp is None:
            if not premise_ok(direction):
                # 先看 1 小时定位置：做多时 1 小时已出绿、做空时已出红，
                # 这个方向的机会已经没有了，不进场，也不等第二次信号
                continue
            if kind == 'shun':
                if fangliang:
                    continue  # 放量金叉/死叉不进场，等下一次温和信号算第 1 次
                # 顺势第 1 次信号进一层仓
                seq, layer = 1, '一层仓'
                start_campaign(1, 1, pos, kind)
                close_opposite()
            else:
                # 逆势第 1 次信号错开，记下这一单等第二次
                start_campaign(1, 0, pos, kind)
                continue
        elif camp.get('layers', 0) == 0:
            # 逆势等第二次信号：前提还在才进一层仓，变色了机会取消
            camp['last_signal_ts'] = sig_ts
            if not premise_ok(direction):
                del campaigns[direction]
                continue
            if fangliang:
                continue  # 放量不进场，等下一次温和信号再进一层仓
            seq, layer = 2, '一层仓'
            camp['step'] = 2
            camp['layers'] = 1
            camp['position'] = pos
            camp['kind'] = kind
            camp['entry_price'] = price
            camp['entry_time'] = datetime.datetime.now(TZ).strftime('%Y-%m-%d %H:%M')
            camp['entered_pre_move'] = True
            camp['stop'] = stop
            camp['target'] = target_level(pos)
            close_opposite()
        else:
            # 已经进场了，这是补仓信号
            camp['last_signal_ts'] = sig_ts
            max_step = 3 if camp['kind'] == 'shun' else 4
            if camp['step'] >= max_step:
                continue  # 136 已经补满，不再进
            if not premise_ok(direction):
                # 1 小时变色了：不补仓，移动止损，这一单结束
                del campaigns[direction]
                continue
            wrong_side = (direction == 'long' and not above) or \
                         (direction == 'short' and above)
            if camp['kind'] == 'shun' and wrong_side and not camp.get('skip_used'):
                # 补仓时生命线破位：这次信号错开，等下一次再补，带上止损
                camp['skip_used'] = True
                continue
            if fangliang:
                continue  # 放量金叉/死叉不补仓，一层仓拿着，等下一次温和信号再补
            seq = camp['step'] + 1
            layer = '三层仓' if camp['layers'] == 1 else '六层仓'
            alert_pos = camp['position']
            if camp.get('skip_used') and not camp.get('skip_noted'):
                skip_note = '生命线破位后已经错开一次信号，这次按原来的 136 补仓，带上止损。'
                camp['skip_noted'] = True
            camp['step'] = seq
            camp['layers'] += 3 if layer == '三层仓' else 6
            camp['stop'] = stop

        # ---- 组装提醒 ----
        tp = {'空中加油多': '1 小时周期前高', '底部反弹多': '1 小时生命线',
              '高位回调空': '1 小时生命线', '死亡死叉空': '1 小时周期前低'}[alert_pos]
        now = datetime.datetime.now(TZ).strftime('%m-%d %H:%M')
        coin = 'ETH' if sym == 'ETHUSDT' else 'BTC'
        if direction == 'long' and green_1h:
            macd_note = '1 小时 MACD 已经出绿：这次进一层仓后不补仓，带上止损，开始移动止损锁利润。'
        elif direction == 'short' and red_1h:
            macd_note = '1 小时 MACD 已经出红：这次进一层仓后不补仓，带上止损，开始移动止损锁利润。'
        elif direction == 'long':
            macd_note = '1 小时 MACD 还是下跌的红：可以按 136 补仓。'
        else:
            macd_note = '1 小时 MACD 还是上涨的绿：可以按 136 补仓。'
        if skip_note:
            macd_note = skip_note + macd_note
        t_close = fmt_time(d15['t'][n])
        m4 = len(d4h['c']) - 2
        run_1h, sign_1h = run_len(d1h['hist'][:m + 1])
        run_15, sign_15 = run_len(d15['hist'][:n + 1])
        run_4h, sign_4h = run_len(d4h['hist'][:m4 + 1])
        ma_t = fmt_time(d15['t'][ma_i])
        macd_t = fmt_time(d15['t'][macd_i])
        explain = (
            f'行情解释：{coin}现价约 {price:.2f}。'
            f'1 小时在生命线 {life_1h:.2f} 之{"上" if above else "下"}，'
            f'MACD {"出绿" if green_1h else "出红"} {run_1h} 根'
            f'（DIF {d1h["dif"][m]:.2f} / DEA {d1h["dea"][m]:.2f}），方向偏{"多" if green_1h else "空"}；'
            f'4 小时 MACD {"出绿" if sign_4h > 0 else "出红"} {run_4h} 根，'
            f'与 1 小时方向{"一致" if (sign_4h > 0) == green_1h else "不一致"}。'
            f'15 分钟 MA5 {d15["ma5"][n]:.2f} / MA10 {d15["ma10"][n]:.2f}，'
            f'MACD 柱 {d15["hist"][n]:.2f}（{"绿" if sign_15 > 0 else "红"} {run_15} 根）；'
            f'{ma_t} MA{cross_txt} @{d15["c"][ma_i]:.2f}，'
            f'{macd_t} MACD{cross_txt} @{d15["c"][macd_i]:.2f}，'
            f'两情相悦{cross_txt}确认，这是第 {seq} 次信号，所以是{alert_pos}。'
            f'止损距离约 {stop_dist_pct:.2f}%（温和信号，不超过 1%）。'
        )
        # 提醒格式：信号提醒块在最前面，一眼看清做什么单、止损带在哪里、目标看哪里；
        # 行情解释放后面。方向词只用“做多”或“做空”，不要写别的。
        direction_txt = '做多' if direction == 'long' else '做空'
        alerts.append(
            f'ALERT\n'
            f'信号提醒：{direction_txt}\n'
            f'位置：{alert_pos}（第 {seq} 次两情相悦{cross_txt}确认）\n'
            f'进场：按 136 进{layer}{direction_txt}，现价约 {price:.2f}\n'
            f'止损：{stop_txt}\n'
            f'目标：{tp}，同时移动止损跟进\n'
            f'补仓：{macd_note}\n'
            f'---\n'
            f'币种：{coin}（{sym}）\n'
            f'时间：{now}（信号 K 线 {t_close} 收盘确认，第二根开盘进场）\n'
            f'{explain}'
        )
    # 清理空的单状态
    if not campaigns:
        state.get('_campaigns', {}).pop(sym, None)
    return alerts


def main():
    now = datetime.datetime.now(TZ)
    if now.hour < 7 or (now.hour == 7 and now.minute < 30):
        print('NO_SIGNAL')
        return
    state = load_state()
    all_alerts = []
    for sym in SYMBOLS:
        try:
            a = check_symbol(sym, state)
            if a:
                all_alerts.extend(a)
        except Exception as e:
            print(f'ERROR {sym}: {e}')
    save_state(state)
    if all_alerts:
        print('\n\n'.join(all_alerts))
    else:
        print('NO_SIGNAL')


if __name__ == '__main__':
    main()
