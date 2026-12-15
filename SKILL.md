---
name: triple-buy-watch
description: 强势三买观察池查询。当用户提到"三买"、"三买观察池"、"强势三买"、"行业位置"、"首次回踩"、"首踩低已成笔"、"主力测试/遇阻/分化待验证"，或要求按缠论三买+行业位置规则筛选、查询股票时使用。
---

# 强势三买观察池（triple-buy-watch）

按「行业位置 × 三买阶段」双标签筛选并查询 A 股，输出结构与观察池截图一致：
`个股 | 行业 | 行业位置 | 三买阶段`。

## 判定规则

**三买阶段**（chan_tool.py，日线定结构）：
- 中枢 = 连续3笔区间重叠，zg=min(三笔高点)，zd=max(三笔低点)
- 首次回踩进行中：已放量突破 ZG，回踩段未成笔
- 首踩低已成笔：回踩已成笔且低点 ≥ ZG（三买成立）
- 回踩破 ZG → 三买失败，不入池

**行业位置**（industry_pos.py，优先级：遇阻 < 待验证 < 测试）：
- 主力附近遇阻：价格进入筹码峰区内部 且 近5日放量滞涨
- 分化待验证：行业指数未突破自身中枢区间，或行业上涨家数占比 < 50%
- 主力测试：默认健康态，价格触及筹码峰区上沿附近未放量突破

**强势入池条件**（缺一不可）：突破日成交额 ≥ 60日均额×1.5；中枢紧凑度
(中枢振幅/突破幅度) < 0.5；回踩缩量。

## 用法

```bash
pip install -r requirements.txt          # akshare + pandas

python screen.py screen --max 20                    # 扫描前20只（试跑）
python screen.py screen --industry 软件开发          # 指定行业扫描
python screen.py screen --max 500 --exclude-st      # 大批量扫描
python screen.py query --code 002197                # 单只深度查询
python screen.py industry --industry 汽车零部件      # 行业内全部扫描
```

结果表同时写入 `观察池.csv`（utf-8-sig，Excel 直接打开）。

## 文件结构

| 文件 | 职责 |
|---|---|
| chan_tool.py | K线包含→分型→笔→中枢→三买判定（纯逻辑） |
| chip_dist.py | 筹码分布近似 + 近5日放量滞涨信号（纯逻辑） |
| industry_pos.py | 行业位置三态判定（纯逻辑） |
| data_client.py | akshare 数据封装 + CSV 缓存 |
| screen.py | CLI 入口：screen / query / industry 三种模式 |
| cache/ | 数据缓存目录（自动生成） |

## 注意

- akshare 逐只拉取约 1~2 秒/只，全市场扫描约 1~2 小时；建议按 `--industry`
  分批或先用 `--max` 试跑。缓存命中后二次扫描显著加速。
- 笔划分采用简化版分型交替算法（合并后间隔≥3根K线），与专业缠论软件在
  极端行情下可能有细微差异。
