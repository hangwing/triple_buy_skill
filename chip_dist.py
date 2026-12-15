# -*- coding: utf-8 -*-
"""chip_dist.py — 筹码分布近似（纯逻辑，无数据依赖）

方法：取最近 N 日K线，按典型价 (O+H+L+C)/4 用成交量加权构建价格直方图，
峰值 bin 向两侧扩展到阈值(峰值bin的50%)为止，得到「主力成本区」区间。
纯 Python 实现，不依赖 numpy。
"""


def chip_distribution(bars, days=60, bins=200, thresh_ratio=0.5):
    """计算筹码峰区间。

    返回 {'peak': 峰值价, 'zone_low': 成本区下沿, 'zone_high': 成本区上沿}
    数据不足或价格无波动时返回 None。
    """
    bars = bars[-days:]
    if len(bars) < 15:
        return None
    pmin = min(b['low'] for b in bars)
    pmax = max(b['high'] for b in bars)
    if pmax <= pmin:
        return None
    span = pmax - pmin
    hist = [0.0] * bins
    for b in bars:
        vol = b.get('volume') or 0
        if vol is None or vol <= 0:
            vol = (b.get('amount') or 0) / max(b['close'], 1e-9)
        if vol <= 0:
            continue
        tp = (b['open'] + b['high'] + b['low'] + b['close']) / 4.0
        idx = int((tp - pmin) / span * (bins - 1))
        idx = min(max(idx, 0), bins - 1)
        # 横向平滑：量能摊到相邻bin（0.25/0.5/0.25），避免单根巨量K线造孤立尖峰
        for off, w in ((-1, 0.25), (0, 0.5), (1, 0.25)):
            j = idx + off
            if 0 <= j < bins:
                hist[j] += vol * w

    peak_i = max(range(bins), key=lambda i: hist[i])
    if hist[peak_i] <= 0:
        return None
    thresh = hist[peak_i] * thresh_ratio

    lo = peak_i
    while lo > 0 and hist[lo - 1] >= thresh:
        lo -= 1
    hi = peak_i
    while hi < bins - 1 and hist[hi + 1] >= thresh:
        hi += 1

    bin_w = span / bins
    return {'peak': pmin + (peak_i + 0.5) * bin_w,
            'zone_low': pmin + lo * bin_w,
            'zone_high': pmin + (hi + 1) * bin_w}


def recent5_signal(bars):
    """近5日「放量滞涨」信号：5日均量 > 20日均量×1.3 且 5日涨跌幅 |x| < 3%。

    返回 {'vol_up': bool, 'price_flat': bool, 'chg5': float}
    """
    if len(bars) < 25:
        return {'vol_up': False, 'price_flat': False, 'chg5': 0.0}
    v5 = [b['volume'] for b in bars[-5:]]
    v20 = [b['volume'] for b in bars[-20:]]
    chg5 = (bars[-1]['close'] / bars[-5]['close'] - 1) * 100
    return {'vol_up': sum(v5) / 5 > (sum(v20) / 20) * 1.3,
            'price_flat': abs(chg5) < 3.0,
            'chg5': chg5}
