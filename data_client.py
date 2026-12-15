# -*- coding: utf-8 -*-
"""data_client.py — 数据层：akshare 封装 + 本地缓存（CSV）

akshare 在函数内部延迟导入，逻辑模块（chan_tool/chip_dist/industry_pos）不依赖它。
所有函数返回 list[dict]（日期升序），键统一为
date/open/high/low/close/volume/amount。
"""
import os
import time
from datetime import datetime, timedelta

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cache')
os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_path(key):
    return os.path.join(CACHE_DIR, key + '.csv')


def _norm_bars(df, date_col):
    """DataFrame → 统一 bars 列表（日期升序）。"""
    df = df.sort_values(date_col)
    bars = []
    for _, r in df.iterrows():
        bars.append({'date': str(r[date_col])[:10],
                     'open': float(r['open']), 'high': float(r['high']),
                     'low': float(r['low']), 'close': float(r['close']),
                     'volume': float(r.get('volume', 0) or 0),
                     'amount': float(r.get('amount', 0) or 0)})
    return bars


def _window(days):
    end = datetime.now().strftime('%Y%m%d')
    start = (datetime.now() - timedelta(days=int(days * 1.7) + 30)).strftime('%Y%m%d')
    return start, end


def get_all_stocks(max_age_hours=6):
    """全市场个股快照：返回 DataFrame[代码, 名称, 行业]。"""
    path = _cache_path('spot')
    if os.path.exists(path):
        age = time.time() - os.path.getmtime(path)
        if age < max_age_hours * 3600:
            import pandas as pd
            return pd.read_csv(path)
    import akshare as ak
    import pandas as pd
    df = ak.stock_zh_a_spot_em()
    df.columns = [str(c).strip() for c in df.columns]
    ind_col = '行业' if '行业' in df.columns else next(
        c for c in df.columns if '行业' in c)
    df = df[['代码', '名称', ind_col]].rename(columns={ind_col: '行业'})
    df.to_csv(path, index=False)
    return df


def get_stock_hist(code, days=150):
    """个股日K线（前复权）。返回 bars 列表。"""
    path = _cache_path(f'stock_{code}_{days}')
    if os.path.exists(path):
        import pandas as pd
        df = pd.read_csv(path)
        if len(df) >= days * 0.8:
            return _norm_bars(df, '日期')
    import akshare as ak
    import pandas as pd
    start, end = _window(days)
    df = ak.stock_zh_a_hist(symbol=code, period='daily',
                            start_date=start, end_date=end, adjust='qfq')
    df = df[['日期', '开盘', '收盘', '最高', '最低', '成交量', '成交额']]
    df.to_csv(path, index=False)
    return _norm_bars(df, '日期')


def get_industry_hist(industry, days=150):
    """行业指数日K线（东财行业板块）。返回 bars 列表。"""
    path = _cache_path(f'ind_{industry}_{days}')
    if os.path.exists(path):
        import pandas as pd
        df = pd.read_csv(path)
        if len(df) >= days * 0.8:
            return _norm_bars(df, '日期')
    import akshare as ak
    import pandas as pd
    start, end = _window(days)
    df = ak.stock_board_industry_hist_em(symbol=industry,
                                         start_date=start, end_date=end,
                                         adjust='qfq')
    df = df[['日期', '开盘', '收盘', '最高', '最低', '成交量', '成交额']]
    df.to_csv(path, index=False)
    return _norm_bars(df, '日期')


def get_industry_cons(industry):
    """行业内成分股代码列表（用于行业宽度计算）。"""
    import akshare as ak
    df = ak.stock_board_industry_cons_em(symbol=industry)
    codes = [str(c).zfill(6) for c in df['代码'].tolist()]
    return codes


def breadth_up_ratio(industry, cons_codes=None):
    """行业内上涨家数占比：用成分股近5日涨跌幅统计。

    cons_codes 为 None 时自动取成分股（会触发成分股接口调用）。
    返回 0~1；数据不足返回 None。
    """
    if cons_codes is None:
        cons_codes = get_industry_cons(industry)
    up = 0
    total = 0
    for code in cons_codes:
        bars = get_stock_hist(code, days=10)
        if len(bars) < 6:
            continue
        total += 1
        if bars[-1]['close'] > bars[-5]['close']:
            up += 1
    return up / total if total >= 5 else None
