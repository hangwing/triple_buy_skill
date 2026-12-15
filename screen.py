# -*- coding: utf-8 -*-
"""screen.py — 强势三买观察池 CLI 入口

用法（在 skill 目录内执行）：
  python screen.py screen [--max N] [--industry 行业名] [--exclude-st] [--days 150]
      全市场/指定行业扫描，输出与观察池截图同构的表，并写 CSV
  python screen.py query --code 002197
      单只个股深度查询：行业位置 + 三买阶段 + 强势条件逐项核验
  python screen.py industry --industry 软件开发
      行业内全部个股的三买扫描

输出表结构（与截图一致）：
  个股 | 行业 | 行业位置 | 三买阶段
"""
import argparse
import csv
import os
import sys
import time

from chan_tool import analyze_structure
from chip_dist import chip_distribution, recent5_signal
from industry_pos import classify_industry_pos
import data_client as dc

# 强势三买入池条件（缺一不可）
VOL_RATIO = 1.5        # 突破日成交额 ≥ 60日均额 × 1.5
COMPACT_RATIO = 0.5    # 中枢振幅 / 突破幅度 < 0.5（中枢紧凑）


def _strong_conditions(bars, st):
    """强势条件核验：突破放量 / 中枢紧凑 / 回踩缩量。返回 (ok, detail)。

    注意：st['three_buy']['breakout_idx'] 是合并后K线下标，
    通过 st['owner'] 映射回原始K线下标再取量额。
    """
    tb = st['three_buy']
    zg, zd = tb['zg'], tb['zd']   # 真正被突破的中枢（以三买结果为准，不取 zhongshu[-1]）
    detail = {}
    if tb['status'] not in ('首次回踩进行中', '首踩低已成笔'):
        return False, {}
    owner = st.get('owner') or []
    bo_raw = owner[tb['breakout_idx']][-1] if owner else tb['breakout_idx']
    # 突破放量
    amt60 = [b['amount'] for b in bars[-60:]]
    base = sum(amt60) / len(amt60) if amt60 else 0
    ok_vol = bars[bo_raw]['amount'] >= base * VOL_RATIO
    detail['突破放量'] = f"{bars[bo_raw]['amount']/base:.2f}x (阈值{VOL_RATIO}x)" if base else 'N/A'
    # 中枢紧凑度 = (zg-zd)/(突破收盘-zd)
    gain = bars[bo_raw]['close'] - zd
    ratio = (zg - zd) / gain if gain > 1e-9 else 9
    ok_compact = ratio < COMPACT_RATIO
    detail['中枢紧凑度'] = f"{ratio:.2f} (阈值<{COMPACT_RATIO})"
    # 回踩缩量：突破之后（不含突破bar）的量能 ≤ 突破bar
    tail = bars[bo_raw + 1:]
    ok_pv = (sum(b['amount'] for b in tail) / len(tail)) <= bars[bo_raw]['amount'] if tail else True
    detail['回踩缩量'] = '缩量' if ok_pv else '放量'
    return (ok_vol and ok_compact and ok_pv), detail


def eval_stock(code, name, industry, bars, ind_bars, breadth=None):
    """单只股票完整评估。不满足三买阶段或强势条件返回 None。"""
    st = analyze_structure(bars)
    tb = st['three_buy']
    if tb['status'] not in ('首次回踩进行中', '首踩低已成笔'):
        return None
    ok, detail = _strong_conditions(bars, st)
    if not ok:
        return None
    chip = chip_distribution(bars)
    r5 = recent5_signal(bars)
    pos = classify_industry_pos(bars[-1]['close'], chip, ind_bars,
                                breadth_up_ratio=breadth, recent5=r5)
    return {'code': code, 'name': name, 'industry': industry,
            'pos': pos, 'stage': tb['status'], 'detail': detail,
            'zg': tb['zg'], 'zd': tb['zd']}


def _fmt_row(r):
    return f"{r['name']}({r['code']}) | {r['industry']} | {r['pos']} | {r['stage']}"


def mode_screen(args):
    stocks = dc.get_all_stocks()
    if args.exclude_st:
        stocks = [s for s in stocks
                  if not s['名称'].startswith(('ST', '*ST'))]
    if args.industry:
        stocks = [s for s in stocks if s['行业'] == args.industry]
    stocks = stocks[:args.max]
    ind_cache = {}
    results, seen = [], set()
    for s in stocks:
        code = str(s['代码']).zfill(6)
        if code in seen:
            continue
        seen.add(code)
        ind = s['行业']
        if ind not in ind_cache:
            try:
                ind_cache[ind] = dc.get_industry_hist(ind, args.days)
            except Exception as e:
                print(f"[warn] 行业指数获取失败 {ind}: {e}", file=sys.stderr)
                ind_cache[ind] = None
        try:
            bars = dc.get_stock_hist(code, args.days)
        except Exception as e:
            print(f"[warn] 个股数据获取失败 {code}: {e}", file=sys.stderr)
            continue
        if len(bars) < 60:
            continue
        if not ind_cache[ind]:   # None（接口失败）或 []（行业名无效）
            continue
        r = eval_stock(code, s['名称'], ind, bars, ind_cache[ind])
        if r:
            results.append(r)
        time.sleep(0.15)  # 数据源限速保护
    if not results:
        print('无符合条件的个股。')
        return
    print(f"{'个股':<14}{'行业':<10}{'行业位置':<12}{'三买阶段'}")
    print('-' * 60)
    for r in results:
        print(f"{r['name']+' '+r['code']:<14}{r['industry']:<10}"
              f"{r['pos']:<12}{r['stage']}")
    out = args.out or '观察池.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['个股', '代码', '行业', '行业位置', '三买阶段',
                    '中枢上沿ZG', '中枢下沿ZD'])
        for r in results:
            w.writerow([r['name'], r['code'], r['industry'], r['pos'],
                        r['stage'], round(r['zg'], 2), round(r['zd'], 2)])
    print(f"\n共 {len(results)} 只，已写入 {out}")


def mode_query(args):
    stocks = dc.get_all_stocks()
    hit = [s for s in stocks if str(s['代码']).zfill(6) == args.code]
    name = hit[0]['名称'] if hit else args.code
    ind = hit[0]['行业'] if hit else '未知'
    try:
        bars = dc.get_stock_hist(args.code, args.days)
    except Exception as e:
        print(f"[error] 个股数据获取失败 {args.code}: {e}", file=sys.stderr)
        return
    try:
        ind_bars = dc.get_industry_hist(ind, args.days) if ind != '未知' else []
    except Exception as e:
        print(f"[warn] 行业指数获取失败 {ind}: {e}（行业位置降级为默认判定）",
              file=sys.stderr)
        ind_bars = []
    st = analyze_structure(bars)
    tb = st['three_buy']
    print(f"=== {name}({args.code}) 行业: {ind} ===")
    print(f"三买阶段   : {tb['status']}")
    if 'zg' in tb:
        print(f"最近中枢   : ZD={tb['zd']:.2f}  ZG={tb['zg']:.2f}")
        if 'pullback_low' in tb:
            print(f"回踩低点   : {tb['pullback_low']:.2f}"
                  f" ({'≥ZG 成立' if tb['pullback_low'] >= tb['zg'] else '<ZG 失败'})")
    ok, detail = _strong_conditions(bars, st) if tb['status'] in (
        '首次回踩进行中', '首踩低已成笔') else (False, {})
    print("强势条件   :")
    for k, v in detail.items():
        print(f"  {k}: {v}")
    chip = chip_distribution(bars)
    if chip:
        print(f"筹码成本区 : {chip['zone_low']:.2f} ~ {chip['zone_high']:.2f}"
              f" (峰值 {chip['peak']:.2f})")
    pos = classify_industry_pos(bars[-1]['close'], chip, ind_bars,
                                recent5=recent5_signal(bars))
    print(f"行业位置   : {pos}")
    print(f"入池结论   : {'入池' if ok and tb['status'] in ('首次回踩进行中','首踩低已成笔') else '不入池'}")


def mode_industry(args):
    stocks = dc.get_all_stocks()
    hit = [s for s in stocks if s['行业'] == args.industry]
    if not hit:
        print(f"未找到行业：{args.industry}")
        return
    print(f"行业 {args.industry} 共 {len(hit)} 只，开始扫描…")
    mode_screen(argparse.Namespace(max=len(hit), industry=args.industry,
                                   exclude_st=False, days=150, out=None))


def main():
    p = argparse.ArgumentParser(description='强势三买观察池')
    sub = p.add_subparsers(dest='mode', required=True)
    ps = sub.add_parser('screen', help='扫描')
    ps.add_argument('--max', type=int, default=20)
    ps.add_argument('--industry', default=None)
    ps.add_argument('--exclude-st', action='store_true')
    ps.add_argument('--days', type=int, default=150)
    ps.add_argument('--out', default=None)
    pq = sub.add_parser('query', help='查询单只')
    pq.add_argument('--code', required=True)
    pq.add_argument('--days', type=int, default=150)
    pi = sub.add_parser('industry', help='行业内扫描')
    pi.add_argument('--industry', required=True)
    args = p.parse_args()
    {'screen': mode_screen, 'query': mode_query,
     'industry': mode_industry}[args.mode](args)


if __name__ == '__main__':
    main()
