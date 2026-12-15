# -*- coding: utf-8 -*-
"""test_logic.py — 纯逻辑模块自测（显式构造OHLC，不依赖网络/akshare）"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chan_tool import analyze_structure
from chip_dist import chip_distribution, recent5_signal
from industry_pos import classify_industry_pos

def bars_from(ohlc, vols=None):
    """ohlc: [(open,high,low,close), ...] → bars（open=前收形态已直接给出）"""
    out = []
    for i, (o, h, l, c) in enumerate(ohlc):
        v = vols[i] if vols else 1000.0
        out.append({'date': f'2025-01-{i+1:02d}', 'open': o, 'high': h,
                    'low': l, 'close': c, 'volume': v, 'amount': v * c})
    return out

# ---- 震荡段：顶分型@11.05 / 底分型@10.1，每4根合并K线一笔 ----
CONS = [
    (10.2,10.5,10.1,10.4), (10.4,10.8,10.35,10.7), (10.7,10.9,10.6,10.85),
    (10.85,11.05,10.8,10.9),                       # 顶分型 D
    (10.9,11.0,10.5,10.6), (10.6,10.7,10.2,10.3),
    (10.3,10.5,10.1,10.4),                         # 底分型 G
    (10.4,10.8,10.35,10.7), (10.7,10.9,10.6,10.85),
    (10.85,11.05,10.8,10.9),                      # 顶分型 J
    (10.9,11.0,10.5,10.6), (10.6,10.7,10.2,10.3),
    (10.3,10.5,10.1,10.4),                        # 底分型 M
    (10.4,10.8,10.35,10.7), (10.7,10.9,10.6,10.85),
    (10.85,11.05,10.8,10.9),                      # 顶分型 P
    (10.9,11.0,10.5,10.6), (10.6,10.7,10.2,10.3),
    (10.3,10.5,10.1,10.4),                        # 底分型 S
]
BO = [(10.9,11.4,10.85,11.3), (11.3,12.0,11.25,11.9),
      (11.9,12.5,11.85,12.2), (12.2,12.9,12.15,12.6)]  # 突破段，顶分型@12.9
PB_OK = [(12.6,12.7,11.8,12.1), (12.1,12.2,11.3,11.5),
         (11.5,11.7,11.1,11.2), (11.2,11.9,11.15,11.8)]  # 回踩底分型@11.1 ≥ ZG
PB_FAIL = [(12.6,12.7,11.8,12.1), (12.1,12.2,10.9,11.0),
           (11.0,11.2,10.5,10.6), (10.6,11.3,10.55,10.9)]  # 回踩底分型@10.5 < ZG
VOL = [1000.0]*19 + [1600, 2000, 4000, 3000, 1500, 1200, 900, 800]

# 场景1：突破后回踩不破 ZG → 首踩低已成笔
r1 = analyze_structure(bars_from(CONS + BO + PB_OK, VOL))
print('场景1 三买:', r1['three_buy']['status'], '| 中枢数:', len(r1['zhongshu']))
assert r1['three_buy']['status'] == '首踩低已成笔', r1['three_buy']
assert r1['zhongshu'][-1]['zg'] == 11.05 and r1['zhongshu'][-1]['zd'] == 10.1

# 场景2：回踩破 ZG → 三买失败
r2 = analyze_structure(bars_from(CONS + BO + PB_FAIL, VOL))
print('场景2 三买:', r2['three_buy']['status'])
assert r2['three_buy']['status'] == '三买失败', r2['three_buy']

# 场景3：突破后只回踩1根，未成底分型 → 首次回踩进行中
r3 = analyze_structure(bars_from(CONS + BO + PB_OK[:1], VOL))
print('场景3 三买:', r3['three_buy']['status'])
assert r3['three_buy']['status'] == '首次回踩进行中', r3['three_buy']

# 场景4：仅中枢震荡，未突破
r4 = analyze_structure(bars_from(CONS, VOL[:19]))
print('场景4 三买:', r4['three_buy']['status'])
assert r4['three_buy']['status'] == '未突破', r4['three_buy']

# 场景5：筹码分布健全性（区间覆盖价格范围、峰值落在区间内）
chip = chip_distribution(bars_from(CONS + BO + PB_OK, VOL))
all_low = min(b['low'] for b in bars_from(CONS + BO + PB_OK, VOL))
all_high = max(b['high'] for b in bars_from(CONS + BO + PB_OK, VOL))
print('场景5 筹码区:', round(chip['zone_low'], 2), '~', round(chip['zone_high'], 2),
      '峰值:', round(chip['peak'], 2))
assert all_low <= chip['zone_low'] < chip['zone_high'] <= all_high
assert chip['zone_low'] <= chip['peak'] <= chip['zone_high']

# 场景6：行业位置三态（筹码区取震荡段量能分布 = 主力成本区）
chip_acc = chip_distribution(bars_from(CONS))          # 纯震荡段 → 峰区 10.1~11.0
ind_up = bars_from([(10,10.4,9.9,10.4), (10.4,10.9,10.3,10.9), (10.9,11.5,10.8,11.5),
                    (11.5,12.1,11.4,12.1), (12.1,12.7,12.0,12.7),
                    (12.7,13.3,12.6,13.3), (13.3,13.9,13.2,13.9),
                    (13.9,14.5,13.8,14.5), (14.5,15.1,14.4,15.1), (15.1,15.7,15.0,15.7)])
ind_flat = bars_from(CONS + [(10.2,10.5,10.0,10.3), (10.3,10.6,10.1,10.4)])  # 仍在中枢内
bars5 = recent5_signal(bars_from(CONS + BO + PB_OK, VOL))
pos1 = classify_industry_pos(12.0, chip_acc, ind_up, recent5=bars5)
pos2 = classify_industry_pos(10.4, chip_acc, ind_flat, recent5=bars5)
pos3 = classify_industry_pos((chip_acc['zone_low'] + chip_acc['zone_high']) / 2,
                             chip_acc, ind_up,
                             breadth_up_ratio=0.3,
                             recent5={'vol_up': True, 'price_flat': True})
print('场景6:', pos1, '/', pos2, '/', pos3)
assert pos1 == '主力测试', pos1
assert pos2 == '分化待验证', pos2
assert pos3 == '主力附近遇阻', pos3

print('\n全部 6 个场景断言通过')
