# -*- coding: utf-8 -*-
"""industry_pos.py — 行业位置判定（纯逻辑，无数据依赖）

判定三态（优先级：主力附近遇阻 < 分化待验证 < 主力测试）：
  主力附近遇阻 : 价格进入筹码峰区内部，且近5日放量滞涨（主力区抛压未消化）
  分化待验证   : 行业指数自身未突破结构（收盘仍在自身中枢区间内），
                 或行业宽度差（上涨家数占比 < 50%）——个股走强无法归因于行业贝塔
  主力测试     : 默认态——行业结构确认健康，个股筹码位置可上可下，
                 价格触及筹码峰区上沿附近但未放量突破（位置好待确认）

依赖：chan_tool.analyze_structure（行业指数自身的缠论结构）
"""

from chan_tool import analyze_structure


def industry_struct_ok(ind_bars):
    """行业指数结构是否健康（已突破自身中枢，或无中枢单边上行）。"""
    st = analyze_structure(ind_bars)
    zs = st['zhongshu']
    if not zs:
        return True
    z = zs[-1]
    last_close = ind_bars[-1]['close']
    return last_close > z['zg']


def classify_industry_pos(stock_price, chip, ind_bars,
                          breadth_up_ratio=None, recent5=None):
    """行业位置判定。

    参数：
        stock_price          : 个股最新收盘价
        chip                 : chip_distribution() 的结果，可为 None
        ind_bars             : 行业指数日K线（同 bars 结构）
        breadth_up_ratio     : 行业内上涨家数占比 0~1，可为 None
        recent5              : chip_dist.recent5_signal() 结果，可为 None
    返回：'分化待验证' | '主力测试' | '主力附近遇阻'
    """
    # 1) 遇阻：价格进入筹码峰区内部 且 近5日放量滞涨
    if (chip is not None
            and chip['zone_low'] <= stock_price <= chip['zone_high']
            and recent5 is not None and recent5['vol_up']
            and recent5['price_flat']):
        return '主力附近遇阻'

    # 2) 待验证：行业指数未突破自身结构 / 行业宽度差
    if not industry_struct_ok(ind_bars):
        return '分化待验证'
    if breadth_up_ratio is not None and breadth_up_ratio < 0.5:
        return '分化待验证'

    # 3) 主力测试（默认健康态）
    return '主力测试'
