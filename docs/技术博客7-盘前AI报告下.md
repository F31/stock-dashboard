# 第 7 期：盘前 AI 报告（下）——流式生成、提示词配置与数据库驱动调度

> 上一期把数据准备到了 LLM 门口。这一期讲门后的部分：怎么调模型、怎么让输出可配置、怎么生成报告，以及怎么每天自动跑。

## 一、LLM 配置也是数据

系统没有把模型地址、密钥、温度写死在环境变量里，而是存在 `LLMConfig` 表。调用时优先取默认配置：

```python
def _get_default_llm(db=None) -> Optional[object]:
    """优先取 is_default=1 的配置，找不到取第一条。"""
    cfg = _db.query(LLMConfig).filter(LLMConfig.is_default == 1).first()
    if not cfg:
        cfg = _db.query(LLMConfig).first()
    return cfg
```

这里有一个容易踩的坑：管道主 session 可能正处在事务中，直接复用它读取配置会受事务状态影响。代码里每次读取都新建独立 session，读完 `expunge` 再关闭。

同样的模式也用在提示词模板和分析框架上：读配置不依赖调用方的数据库会话。

## 二、提示词模板：按名称匹配，按默认兜底

`_get_active_template()` 的查找顺序是：

1. 按名称精确匹配 + `status = active`；
2. 名称模糊匹配 + active；
3. `is_default = 1` + active；
4. 任意 active 模板。

```python
tpl = _db.query(PromptTemplate).filter(
    PromptTemplate.name == name,
    PromptTemplate.status == "active"
).first()
if not tpl:
    tpl = _db.query(PromptTemplate).filter(
        PromptTemplate.name.contains(name),
        PromptTemplate.status == "active"
    ).first()
```

这样新增一个报告类型时，只要在数据库里建模板并设为 active，不需要改代码。

模板内容是带占位符的文本，运行时替换：

```python
prompt = template
prompt = prompt.replace("{{framework_structure}}", _build_framework_structure())
prompt = prompt.replace("{{framework_news_json}}", ...)
```

## 三、分析框架：把产业链结构注入 prompt

`AnalysisFramework` 表保存产业链的层级树。`_build_framework_structure()` 优先读取 `framework_data`（可视化编辑的层级树），失败则退回 `entity_matrix`（扁平结构）。

```python
row = _db.query(AnalysisFramework).filter(AnalysisFramework.is_active == 1).first()
fd = json.loads(row.framework_data or "null")
```

框架的作用是让模型知道"这条产业链分几层、每层有哪些公司、哪些环节是瓶颈"。没有框架，模型只能根据新闻自由发挥；有了框架，输出才能和评分、板块、个股对齐。

## 四、流式输出：内存缓冲 + 轮询

LLM 一次生成可能持续几十秒。如果等完整响应再返回，前端只能一直转圈。系统用了一个很轻的流式方案：

```python
_stream_lock = threading.Lock()
_stream_data: dict = {}

def _init_stream(record_id: int):
    with _stream_lock:
        _stream_data[record_id] = {"text": "", "done": False}

def _append_stream(record_id: int, chunk: str):
    with _stream_lock:
        if record_id in _stream_data:
            _stream_data[record_id]["text"] += chunk
```

调用 LLM 时开启 `stream=True`，每收到一个 chunk 就追加到缓冲区。前端通过 `GET /premarket/stream-text/{record_id}` 轮询快照：

```python
def get_stream_snapshot(record_id: int) -> dict:
    with _stream_lock:
        return dict(_stream_data.get(record_id, {"text": "", "done": False}))
```

为什么不用 SSE 或 WebSocket？因为报告生成是低频操作，轮询实现简单、断线可恢复，也不需要维护长连接。对一个单机系统来说，这是更划算的选择。

流式失败时会自动回退到非流式调用：

```python
try:
    raw_output = _call_llm_streaming(...)
except Exception as stream_err:
    logger.warning(f"Streaming failed ({stream_err}), falling back to non-streaming")
    raw_output = _call_llm(...)
```

## 五、结构化输出：模型返回的不一定是 JSON

系统要求模型输出结构化 JSON（核心研判、板块信号、产业链跟踪、风险等）。但模型经常会：

- 在 JSON 前后加解释文字；
- 使用单引号；
- 漏掉逗号或括号；
- 输出 Markdown 代码块。

`analyzer.py` 里有一套容错：

```python
def _repair_json(text: str) -> str:
    ...

def _try_parse(candidate: str) -> dict | None:
    ...

def _extract_json(raw: str) -> dict:
    ...
```

处理顺序是：先提取代码块，再尝试直接解析，失败后做常见修复，再失败才报错。解析失败时，报告仍会保留原始文本，避免整次生成作废。

## 六、HTML 生成：自包含，不依赖前端

`generator.py` 直接把分析结果渲染成 HTML 文件，存到 `frontend/reports/current/`。报告是自包含的：样式、脚本、数据都在一个文件里，可以直接打开、归档或分享。

生成器按卡片拆分函数，每个函数负责一个板块：

```python
def _report_summary_card(analysis: dict): ...
def _macro_signals_card(analysis: dict): ...
def _bottleneck_card(analysis: dict): ...
def _layer_signals_card(analysis: dict): ...
def _market_sentiment_card(analysis: dict): ...
def _risk_radar_card(analysis: dict): ...
def _chain_tracking_card(analysis: dict): ...
def _bull_alerts_card(analysis: dict): ...
```

这种"一个函数一张卡片"的写法不优雅，但非常实用：新增一个卡片不会影响其他卡片，出问题也容易定位。

报告还内置了 TTS 面板，可以把摘要转成语音。前端通过 `/premarket/tts` 调用，报告页面自己管理播放状态。

## 七、调度：数据库驱动的 cron

定时任务存在 `ScheduledTask` 表，字段包括任务类型、执行时间、启停状态、上次运行时间。`scheduler.py` 用 APScheduler 把它们同步成 cron job：

```python
hour, minute = task.schedule_time.split(":")
trigger = CronTrigger(hour=int(hour), minute=int(minute))
_scheduler.add_job(
    _run_task,
    trigger=trigger,
    id=jid,
    args=[task.id, task.task_type],
    replace_existing=True,
    misfire_grace_time=3600,
)
```

任务启用/禁用/改时间后，调用 `sync_jobs()` 做增量同步：

- 已禁用或删除的任务，从调度器移除；
- 新增或修改的任务，重新注册或 `reschedule`。

调度器显式使用 `ThreadPoolExecutor`，避免 APScheduler 默认的进程池在单机小内存环境下产生额外内存开销：

```python
_scheduler = BackgroundScheduler(
    executors={"default": ThreadPoolExecutor(max_workers=2)},
    timezone="Asia/Shanghai",
)
```

## 八、失败处理：不要让一次失败毁掉一天

盘前报告的失败路径覆盖得很全：

| 失败点 | 处理 |
|---|---|
| 没有 active 模板 | 记录错误，返回失败，不调用 LLM |
| LLM 流式失败 | 回退非流式 |
| LLM 超时 | 120 秒超时，标记失败 |
| 返回非 JSON | 提取/修复，失败保留原文 |
| HTML 生成失败 | 整条记录置为 failed，保留错误信息 |
| 调度任务异常 | 记录日志，更新 last_run 不更新 next_run |

`PremarketReport` 的 `status` 和 `error_msg` 是排障入口。用户可以在历史报告里看到哪一天失败、失败原因是什么。

## 本期边界

本期讲的是"报告怎么生成"。下一期进入量化评分体系：六因子、行业中性化和三链主题。

---

*涉及代码：`backend/premarket/analyzer.py`、`generator.py`、`scheduler.py`、`framework.py`、`backend/routes/llm_config.py`、`prompt_templates.py`、`analysis_framework.py`、`scheduled_tasks.py`、`frontend/src/components/PremarketModal.vue`、`PremarketHistoryModal.vue`。*
