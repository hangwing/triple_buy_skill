# -*- coding: utf-8 -*-
"""chan_tool.py — 缠论结构工具（纯逻辑，无数据依赖）

流水线：原始K线 → 包含处理 → 分型 → 笔 → 中枢 → 三买阶段判定

bars 数据结构（按日期升序）：
    [{'date': str, 'open': f, 'high': f, 'low': f, 'close': f,
      'volume': f, 'amount': f}, ...]

对外主入口：
    analyze_structure(bars) -> dict
        bis        : 笔列表 [(顶分型, 底分型), ...]
        zhongshu   : 中枢列表 [{'start','zg','zd'}, ...]（zg=min三笔高点, zd=max三笔低点）
        three_buy  : {'status': '无有效中枢'|'未突破'|'首次回踩进行中'|
                                '首踩低已成笔'|'三买失败', 'zg','zd','breakout_idx',
                                'pullback_low'(可选)}
"""
import math

MIN_BI_GAP = 3  # 相邻两分型之间最少间隔的(合并后)K线数，才算构成一笔


def _contains(a, b):
    """a 是否包含 b（高低点完全包住另一根K线）"""
    return a['high'] >= b['high'] and a['low'] <= b['low']


def merge_inclusion(bars):
    """K线包含处理：相邻K线存在包含关系时按方向合并（上升取高高，下降取低低）。

    返回 (merged, owner)：
        merged : 合并后的K线列表，volume/amount 取该合并K线内最后一条原始K线的量额
        owner  : merged[i] 对应的原始K线索引列表（用于把合并下标映射回原始下标）
    """
    if len(bars) < 2:
        return [dict(b) for b in bars], [[i] for i in range(len(bars))]
    merged = [dict(bars[0])]
    owner = [[0]]
    direction = 0  # 1 上升, -1 下降, 0 未知
    for i in range(1, len(bars)):
        b = bars[i]
        last = merged[-1]
        if _contains(last, b) or _contains(b, last):
            if direction == 0:
                if len(merged) >= 2:
                    # 方向未知：用最近两根合并K线的高低关系推断
                    direction = 1 if last['high'] >= merged[-2]['high'] else -1
                else:
                    # 序列开头无法推断方向：取高低点并集（保守合并）
                    new = {'high': max(last['high'], b['high']),
                           'low': min(last['low'], b['low'])}
                    new['date'] = last['date']
                    new['open'] = last['open']
                    new['close'] = last['close']
                    new['volume'] = b['volume']
                    new['amount'] = b['amount']
                    merged[-1] = new
                    owner[-1].append(i)
                    continue
            if direction == 1:
                new = {'high': max(last['high'], b['high']),
                       'low': max(last['low'], b['low'])}
            else:
                new = {'high': min(last['high'], b['high']),
                       'low': min(last['low'], b['low'])}
            new['date'] = last['date']
            new['open'] = last['open']
            new['close'] = last['close']
            new['volume'] = b['volume']
            new['amount'] = b['amount']
            merged[-1] = new
            owner[-1].append(i)
        else:
            merged.append(dict(b))
            owner.append([i])
            if b['high'] > last['high']:
                direction = 1
            elif b['low'] < last['low']:
                direction = -1
    return merged, owner


def find_fenxing(bars):
    """识别顶/底分型。返回 [(type, index, price)]，type ∈ {'top','bottom'}"""
    fx = []
    for i in range(1, len(bars) - 1):
        prev, cur, nxt = bars[i - 1], bars[i], bars[i + 1]
        if (cur['high'] > prev['high'] and cur['high'] > nxt['high']
                and cur['low'] > prev['low'] and cur['low'] > nxt['low']):
            fx.append(('top', i, cur['high']))
        elif (cur['low'] < prev['low'] and cur['low'] < nxt['low']
                and cur['high'] < prev['high'] and cur['high'] < nxt['high']):
            fx.append(('bottom', i, cur['low']))
    return fx


def build_bis(fx):
    """由分型构建笔：顶底交替、间隔 ≥ MIN_BI_GAP；同类型分型取更极端者。

    返回 [((type,idx,price),(type,idx,price)), ...] 第一元素为起分型
    """
    bis = []
    last = None
    for f in fx:
        if last is None:
            last = f
            continue
        if f[0] != last[0]:
            if f[1] - last[1] >= MIN_BI_GAP:
                bis.append((last, f))
                last = f
            # 间隔不足：丢弃后出现的分型，保留前一个
        else:
            if f[0] == 'top' and f[2] > last[2]:
                last = f
            elif f[0] == 'bottom' and f[2] < last[2]:
                last = f
    return bis


def _bi_range(bi):
    (t1, i1, p1), (t2, i2, p2) = bi
    return min(p1, p2), max(p1, p2)


def find_zhongshu(bis):
    """连续3笔区间重叠 → 中枢。zg=min(三笔高点), zd=max(三笔低点)，zd<zz 才有效。"""
    zs = []
    for i in range(len(bis) - 2):
        seg = bis[i:i + 3]
        highs = [_bi_range(b)[1] for b in seg]
        lows = [_bi_range(b)[0] for b in seg]
        zg, zd = min(highs), max(lows)
        if zd < zg:
            zs.append({'start': i, 'zg': zg, 'zd': zd})
    return zs


def analyze_structure(bars):
    """完整结构分析：三买阶段判定。

    三买定义：突破最近中枢上沿 ZG 后回踩，回踩低点 ≥ ZG 即三买成立。
    """
    mb, owner = merge_inclusion(bars)
    fx = find_fenxing(mb)
    bis = build_bis(fx)
    zs = find_zhongshu(bis)
    result = {'bis': bis, 'zhongshu': zs, 'three_buy': None, 'owner': owner}

    if not zs:
        result['three_buy'] = {'status': '无有效中枢'}
        return result

    # 选定"被突破的那个中枢"：从后往前找第一个其后向上突破、且自身结束前
    # 未被突破的中枢（排除"第三笔即突破段"的自指中枢与回踩后新生中枢）
    z = None
    for cand in reversed(zs):
        cand_end = bis[cand['start'] + 2][1][1]
        broke_after = any(mb[k]['close'] > cand['zg']
                          for k in range(cand_end + 1, len(mb)))
        broke_before = any(mb[k]['close'] > cand['zg']
                           for k in range(0, cand_end + 1))
        if broke_after and not broke_before:
            z = cand
            break
    if z is None:
        result['three_buy'] = {'status': '未突破',
                               'zg': zs[-1]['zg'], 'zd': zs[-1]['zd']}
        return result

    end_fx = bis[z['start'] + 2][1][1]

    # 突破：中枢结束后首次收盘 > ZG
    bo_idx = None
    for k in range(end_fx + 1, len(mb)):
        if mb[k]['close'] > z['zg']:
            bo_idx = k
            break
    if bo_idx is None:
        result['three_buy'] = {'status': '未突破', 'zg': z['zg'], 'zd': z['zd']}
        return result

    # 回踩：突破之后出现的第一个底分型
    pb = None
    for f in fx:
        if f[0] == 'bottom' and f[1] > bo_idx:
            pb = f
            break

    if pb is None:
        result['three_buy'] = {'status': '首次回踩进行中', 'zg': z['zg'], 'zd': z['zd'],
                               'breakout_idx': bo_idx}
    elif pb[2] >= z['zg']:
        result['three_buy'] = {'status': '首踩低已成笔', 'zg': z['zg'], 'zd': z['zd'],
                               'breakout_idx': bo_idx, 'pullback_low': pb[2]}
    else:
        result['three_buy'] = {'status': '三买失败', 'zg': z['zg'], 'zd': z['zd'],
                               'breakout_idx': bo_idx, 'pullback_low': pb[2]}
    return result
