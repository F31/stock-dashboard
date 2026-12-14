# 第 6 期：盘前 AI 报告（上）——采集、清洗、富集的数据流水线

> 盘前报告看起来是"让大模型写一段分析"，但真正决定报告质量的是它前面那条数据流水线。这一期只讲分析之前的三步：采集、清洗、富集。

## 一、流水线的全貌

`premarket/pipeline.py` 把整条链路串起来：

```
读取启用的数据源与关注标的
  → collect_all()      采集：RSS / API / 网页 / 行情 / 宏观
  → clean()            清洗：去重、时区统一、关键词过滤、实体抽取、信号评分
  → enrich()           富集：量化分、资金流、板块热力、风险摘要、昨日链信号
  → analyze()          LLM 分析（下一期）
  → generate()         HTML 报告（下一期）
  → 落库               报告主表 + 产业链信号表
```

每一步都有独立的失败处理。采集失败不会让流水线中断，富集失败也不会影响 LLM 分析，只是少了一些上下文。

## 二、数据源不是写死的

数据源存在 `DataSource` 表，关注标的在 `WatchedTicker` 表。流水线启动时只读取启用项：

```python
sources = db.query(DataSource).filter(DataSource.enabled == 1).all()
sources_list = [
    {"name": s.name, "url": s.url,
     "source_type": s.source_type, "category": s.category,
     "enabled": bool(s.enabled)}
    for s in sources
]
tickers_list = [
    {"symbol": t.symbol, "name": t.name, "category": t.category or ""}
    for t in db.query(WatchedTicker).filter(WatchedTicker.enabled == 1).all()
]
```

这意味着新增一个资讯源不需要改代码：在管理界面填名称、URL、类型即可。采集器根据 `source_type` 分发到不同函数。

## 三、采集：单源失败跳过，不中断整体

`collector.py` 的文件头写得很直白：

```python
"""采集层：RSS / API / 网页抓取 + 美股行情。单源失败跳过并标注，不中断整体流程。"""
```

支持的采集类型包括：

- RSS：标准订阅源；
- 网页抓取：新浪滚动、财新、财联社等；
- API：JSON 接口；
- AKShare：结构化数据；
- 美股与 A 股行情、宏观指标、财报日历。

每个采集函数都包在自己的 try/except 里。失败时记录到 `fetch_errors`，继续处理下一个源：

```python
logger.warning(f"[RSS] {source['name']} failed: {e}")
```

最终 `collect_all()` 返回一个字典，包含新闻、行情、宏观、财报日历，以及一份失败清单。失败清单不会被丢弃，而是进入报告元数据，方便事后排查。

## 四、清洗：把新闻变成可计算的结构

原始新闻只是标题和链接，直接丢给 LLM 效果很差。`cleaner.py` 做六件事：

1. **去重**：标题指纹 + 发布时间生成 item id；
2. **时区统一**：所有时间转成 `Asia/Shanghai`；
3. **时间窗过滤**：只保留最近 24 小时；
4. **关键词过滤**：用分析框架里的产业链关键词筛掉无关新闻；
5. **实体抽取**：识别公司、产业链环节、瓶颈；
6. **信号评分**：根据层级、实体、是否瓶颈给出 `high / medium / low`。

文件头就是这条处理链：

```python
"""清洗层：去重 → 时间戳统一（Asia/Shanghai）→ AI关键词过滤 → 矩阵打标
→ 实体抽取 → 信号评分。"""
```

去重不是简单地按标题相等，而是先生成指纹，再和发布时间组合：

```python
def _fingerprint(item: dict) -> str:
    ...

def _make_item_id(published_at: str, fp: str) -> str:
    ...
```

这样同一条新闻在不同源出现时只保留一条，但同一标题在不同日期发布不会被误删。

## 五、富集：把"市场事实"注入 prompt

`enricher.py` 是这条流水线里最有业务价值的一层。它在清洗之后、LLM 之前运行，收集七类增量数据：

```python
return {
    "watchlist_quan": watchlist_quan,          # 关注股的量化评分
    "fund_flow_top20": fund_flow_top20,        # 主力净流入 TOP20
    "sector_fund_flow": sector_fund_flow,      # 板块资金流
    "sector_heatmap": sector_heatmap,          # 板块热力
    "risk_summary": risk_summary,              # 风险摘要
    "prev_chain_signals": prev_chain_signals,  # 昨日产业链信号
    "bull_candidates": bull_candidates,        # 牛股候选
}
```

这些键名不是随便起的，它们要和 `analyzer._build_prompt()` 里的模板变量一一对应。也就是说，**富集层的输出 schema 就是 prompt 的输入 schema**。

富集失败被明确标记为非致命：

```python
try:
    enriched = enrich(db)
    cleaned["_enriched"] = enriched
except Exception as _e:
    logger.warning(f"Enricher failed (non-fatal): {_e}")
    cleaned["_enriched"] = {}
```

LLM 仍然可以基于新闻和行情生成报告，只是缺少量化与资金流上下文。

## 六、把"连续性"写进数据：产业链信号表

盘前报告不是每天独立的。今天判断"光模块景气度上行"，明天需要知道昨天已经说过什么。

`PremarketChainSignal` 表保存 LLM 输出的 `chain_tracking` 字段：

```python
row = PremarketChainSignal(
    signal_date=signal_date,
    theme=str(item.get("theme", ""))[:100],
    direction=str(item.get("direction", "stable"))[:20],
    confidence=str(item.get("confidence", "medium"))[:20],
    summary=str(item.get("summary", ""))[:500],
    catalysts=json.dumps(item.get("catalysts") or [], ensure_ascii=False),
    risks=json.dumps(item.get("risks") or [], ensure_ascii=False),
    report_id=report_id,
)
```

下一次生成时，`collect_prev_chain_signals(db)` 会把昨日信号作为富集数据注入 prompt，让模型能判断"哪些逻辑被强化、哪些被证伪"。

这一步是报告从"每天一篇作文"变成"连续跟踪"的关键。

## 七、落库：报告主表与元数据

流水线结束时更新 `PremarketReport`：

- `status`：`running / completed / failed`；
- `report_path`：生成的 HTML 路径；
- `analysis_json`：LLM 结构化输出；
- `raw_data_json`：只存统计信息和失败清单，不存全量新闻。

```python
record.raw_data_json = json.dumps({
    "stats": cleaned.get("stats", {}),
    "fetch_errors": cleaned.get("fetch_errors", []),
    "news_count": len(cleaned.get("news", [])),
}, ensure_ascii=False)
```

不存全量原始数据是有意的：SQLite 单库要控制体积，新闻原文可以按 URL 回查，没必要每天存几百 KB。

## 八、失败时留下什么

整条流水线的异常处理遵循同一个模式：

- 采集失败：记录 `fetch_errors`，继续；
- 清洗失败：保留原始数据，报告可能降级；
- 富集失败：记录警告，`_enriched = {}`；
- 链信号持久化失败：记录警告，不影响报告生成；
- LLM/生成失败：整条记录标为 `failed`，保留 `error_msg`。

对个人系统来说，**"失败但留下可诊断信息"比"失败后静默重试"更重要**。

## 本期边界

本期停在 LLM 调用之前。下一期讲模型调用、流式输出、提示词配置、HTML 生成和定时调度。

---

*涉及代码：`backend/premarket/collector.py`、`cleaner.py`、`enricher.py`、`pipeline.py`、`backend/models.py`、`backend/routes/premarket.py`。*
