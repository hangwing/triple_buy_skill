# -*- coding: utf-8 -*-
"""data_client.py — 数据层：直连东方财富公开 JSON 接口（纯标准库，零第三方依赖）

不依赖 akshare/pandas，手机端（a-Shell 等）无需 pip 安装任何包。
所有函数返回 list[dict]（日期升序），键统一为
date/open/high/low/close/volume/amount。

接口（均为东财公开行情接口）：
  全市场快照  push2.eastmoney.com/api/qt/clist/get      fs=沪深A股, fields f12/f14/f100
  个股日K线    push2his.eastmoney.com/api/qt/stock/kline/get  secid=市场.代码(klt=101日线,fqt=1前复权)
  行业板块列表  push2.eastmoney.com/api/qt/clist/get      fs=m:90+t:2
  行业指数K线  push2his.eastmoney.com/api/qt/stock/kline/get  secid=90.BKxxxx
  行业成分股  push2.eastmoney.com/api/qt/clist/get      fs=b:BKxxxx
"""
import csv
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cache')
os.makedirs(CACHE_DIR, exist_ok=True)

_UA = {'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)',
       'Referer': 'https://quote.eastmoney.com/'}

# 东财 push2 / push2his 镜像主机链：按序尝试（https 优先，延迟行情兜底）
_PUSH2_HOSTS = ['https://push2.eastmoney.com', 'https://82.push2.eastmoney.com',
                'http://push2.eastmoney.com', 'http://82.push2.eastmoney.com',
                'https://push2delay.eastmoney.com']
_PUSH2HIS_HOSTS = ['https://push2his.eastmoney.com', 'https://82.push2his.eastmoney.com',
                   'http://push2his.eastmoney.com', 'http://82.push2his.eastmoney.com']


def _get_json(path, hosts, retries=3):
    """path 为 '/api/...?query'，hosts 为镜像主机列表，按序尝试。

    单台主机被东财掐连接时自动切换镜像；全部失败则退避后重试。
    """
    last = None
    for i in range(retries):
        for base in hosts:
            try:
                req = urllib.request.Request(base + path, headers=_UA)
                with urllib.request.urlopen(req, timeout=20) as r:
                    return json.loads(r.read().decode('utf-8'))
            except Exception as e:
                last = e
        time.sleep(2 + i * 3)   # 本轮全部主机失败，退避后重试
    raise ConnectionError(
        f'东财接口全部镜像均连接失败（{last}）。常见原因：IP 被临时限流'
        f'（等 5~40 分钟再试）、蜂窝网络被东财拦截（换 WiFi 试）、接口临时故障。')


def _cache_path(key):
    return os.path.join(CACHE_DIR, key + '.csv')


def _window(days):
    end = datetime.now().strftime('%Y%m%d')
    start = (datetime.now() - timedelta(days=int(days * 1.7) + 30)).strftime('%Y%m%d')
    return start, end


def _cache_valid(path, min_rows):
    if not os.path.exists(path):
        return False
    with open(path, encoding='utf-8') as f:
        return sum(1 for _ in f) - 1 >= min_rows


def _read_bars_cache(path):
    bars = []
    with open(path, encoding='utf-8') as f:
        for row in csv.DictReader(f):
            bars.append({'date': row['date'], 'open': float(row['open']),
                         'high': float(row['high']), 'low': float(row['low']),
                         'close': float(row['close']),
                         'volume': float(row.get('volume') or 0),
                         'amount': float(row.get('amount') or 0)})
    return bars


def _write_cache(path, header, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _parse_klines(klines):
    bars = []
    for k in klines:
        p = k.split(',')
        bars.append({'date': p[0], 'open': float(p[1]), 'close': float(p[2]),
                     'high': float(p[3]), 'low': float(p[4]),
                     'volume': float(p[5]), 'amount': float(p[6])})
    return bars


def _market_of(code):
    """1=上交所(6/5/9开头), 0=深交所/北交所(0/3/8开头)。"""
    return '1' if code[0] in '695' else '0'


def _diff_list(data):
    diff = (data or {}).get('diff') or []
    if isinstance(diff, dict):
        diff = list(diff.values())
    return diff


def get_all_stocks(max_age_hours=6):
    """全市场个股快照 → list[dict(代码/名称/行业)]（分页拉全量）。"""
    path = _cache_path('spot')
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_hours * 3600:
        with open(path, encoding='utf-8') as f:
            return list(csv.DictReader(f))
    fs = ('m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048')
    rows, pn = [], 1
    while True:
        api = ('/api/qt/clist/get'
               f'?pn={pn}&pz=100&po=1&np=1&fltt=2&invt=2&fid=f3&fs={fs}'
               '&fields=f12,f14,f100')
        data = _get_json(api, _PUSH2_HOSTS)['data'] or {}
        diff = _diff_list(data)
        if not diff:
            break
        page = []
        for d in diff:
            code = str(d.get('f12', '')).strip()
            if len(code) == 6 and code.isdigit():
                page.append({'代码': code, '名称': str(d.get('f14', '')).strip(),
                             '行业': str(d.get('f100', '')).strip()})
        # 数据合法性校验：整页无有效代码 → 接口异常格式，放弃（不写缓存）
        if not page:
            raise ValueError(f'快照接口第{pn}页返回异常格式（total='
                             f'{data.get("total")}），已放弃')
        rows.extend(page)
        total = int(data.get('total') or 0)
        if pn * 100 >= total:
            break
        pn += 1
        time.sleep(0.1)
    if len(rows) < 1000:
        raise ValueError(f'快照只取到 {len(rows)} 只（预期约5900），数据源异常')
    _write_cache(path, ['代码', '名称', '行业'], rows)
    return rows


def get_stock_hist(code, days=150):
    """个股日K线（前复权）→ bars。"""
    path = _cache_path(f'stock_{code}_{days}')
    if _cache_valid(path, int(days * 0.8)):
        return _read_bars_cache(path)
    start, end = _window(days)
    api = ('/api/qt/stock/kline/get?secid='
           f'{_market_of(code)}.{code}&klt=101&fqt=1&beg={start}&end={end}'
           '&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58')
    bars = _parse_klines((_get_json(api, _PUSH2HIS_HOSTS)['data'] or {})
                         .get('klines') or [])
    if not bars:
        raise ValueError(f'K线接口无数据（secid={_market_of(code)}.{code}，'
                         f'可能已退市/代码无效）')
    _write_cache(path, ['date', 'open', 'close', 'high', 'low', 'volume', 'amount'],
                 [[b['date'], b['open'], b['close'], b['high'], b['low'],
                   b['volume'], b['amount']] for b in bars])
    return bars


def _board_code(industry):
    """行业名 → 东财板块编码 BKxxxx（7天缓存）。"""
    path = _cache_path('boards')
    boards = {}
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 86400 * 7:
        with open(path, encoding='utf-8') as f:
            for row in csv.DictReader(f):
                boards[row['板块名称']] = row['板块编码']
    if industry in boards:
        return boards[industry]
    api = ('/api/qt/clist/get?pn=1&pz=500&po=1&np=1&fltt=2&invt=2'
           '&fid=f3&fs=m:90+t:2&fields=f12,f14')
    diff = _diff_list(_get_json(api, _PUSH2_HOSTS)['data'])
    rows = [(d.get('f14', ''), d.get('f12', '')) for d in diff if d.get('f12')]
    _write_cache(path, ['板块名称', '板块编码'], rows)
    return dict(rows).get(industry)


def get_industry_hist(industry, days=150):
    """行业指数日K线 → bars。行业名无效时返回 []。"""
    bk = _board_code(industry)
    if not bk:
        return []
    path = _cache_path(f'ind_{bk}_{days}')
    if _cache_valid(path, int(days * 0.8)):
        return _read_bars_cache(path)
    start, end = _window(days)
    api = ('/api/qt/stock/kline/get?secid=90.' + bk
           + f'&klt=101&fqt=1&beg={start}&end={end}'
           '&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58')
    bars = _parse_klines((_get_json(api, _PUSH2HIS_HOSTS)['data'] or {})
                         .get('klines') or [])
    if not bars:
        raise ValueError(f'行业K线接口无数据（板块 {bk}）')
    _write_cache(path, ['date', 'open', 'close', 'high', 'low', 'volume', 'amount'],
                 [[b['date'], b['open'], b['close'], b['high'], b['low'],
                   b['volume'], b['amount']] for b in bars])
    return bars


def get_industry_cons(industry):
    """行业内成分股代码列表（分页拉全量）。"""
    bk = _board_code(industry)
    if not bk:
        return []
    fs = 'b:' + bk
    codes, pn = [], 1
    while True:
        path = ('/api/qt/clist/get'
                f'?pn={pn}&pz=100&po=1&np=1&fltt=2&invt=2&fid=f3&fs={fs}'
                '&fields=f12,f14')
        data = _get_json(path, _PUSH2_HOSTS)['data'] or {}
        diff = _diff_list(data)
        if not diff:
            break
        codes.extend(str(d['f12']).zfill(6) for d in diff
                     if d.get('f12') and len(str(d['f12']).strip()) == 6)
        total = int(data.get('total') or 0)
        if pn * 100 >= total:
            break
        pn += 1
        time.sleep(0.1)
    return codes


def breadth_up_ratio(industry, cons_codes=None):
    """行业内上涨家数占比（近5日）。数据不足返回 None。"""
    if cons_codes is None:
        cons_codes = get_industry_cons(industry)
    up = total = 0
    for code in cons_codes:
        bars = get_stock_hist(code, days=10)
        if len(bars) < 6:
            continue
        total += 1
        if bars[-1]['close'] > bars[-5]['close']:
            up += 1
    return up / total if total >= 5 else None
