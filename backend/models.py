"""SQLAlchemy ORM models."""
import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Float, UniqueConstraint
from database import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(20), default="user")  # "admin" | "user"
    is_active = Column(Integer, default=1)     # 1=正常, 0=禁用
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key = Column(String(100), primary_key=True)
    value = Column(Text, default="")
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class WatchlistItem(Base):
    __tablename__ = "watchlist"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=False)
    item_type = Column(String(10), default="stock")  # "stock" | "sector"
    stock_code = Column(String(20), nullable=False)
    market = Column(String(10), nullable=False)  # A, HK, US (or "SECTOR")
    stock_name = Column(String(100), default="")
    notes = Column(Text, default="")
    sort_order = Column(Integer, default=0)
    hidden = Column(Integer, default=0)  # 1 = hidden (has reports, soft-deleted)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class LLMConfig(Base):
    __tablename__ = "llm_configs"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)           # 展示名称，如 "DeepSeek Chat"
    provider = Column(String(50), default="custom")      # openai / anthropic / deepseek / …
    base_url = Column(String(500), nullable=False)        # API base URL
    model_name = Column(String(200), nullable=False)      # 模型标识符
    api_key = Column(String(1000), default="")            # API Key / Token
    description = Column(Text, default="")                # 备注
    is_default = Column(Integer, default=0)               # 1=默认，同时只有一个
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class StockReport(Base):
    __tablename__ = "stock_reports"
    id = Column(Integer, primary_key=True, index=True)
    stock_code = Column(String(20), nullable=False, index=True)
    market = Column(String(10), nullable=False)
    title = Column(String(200), nullable=False)
    report_type = Column(String(10), nullable=False)   # "file" | "link"
    file_name = Column(String(300), default="")        # saved filename (for file type)
    url = Column(String(1000), default="")             # link URL or served path
    uploader_id = Column(Integer, nullable=False)
    uploader_name = Column(String(50), default="")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class DataSource(Base):
    __tablename__ = "data_sources"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    url = Column(String(1000), nullable=False)
    source_type = Column(String(20), default="rss")   # rss | api | webpage
    category = Column(String(20), default="国际")      # 国际 | 国内
    notes = Column(String(500), default="")
    enabled = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    content = Column(Text, nullable=False)
    status = Column(String(20), default="active")      # active | inactive
    is_default = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class PremarketReport(Base):
    __tablename__ = "premarket_reports"
    id = Column(Integer, primary_key=True, index=True)
    report_date = Column(String(20), nullable=False, index=True)   # YYYY-MM-DD
    report_time = Column(String(20), default="")                   # HH:MM:SS
    report_path = Column(String(500), default="")                  # relative path to HTML
    analysis_json = Column(Text, default="")                       # LLM output JSON
    raw_data_json = Column(Text, default="")                       # collected+cleaned data
    status = Column(String(20), default="completed")               # running|completed|failed
    error_msg = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class ScheduledTask(Base):
    __tablename__ = "scheduled_tasks"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    task_type = Column(String(50), default="premarket_analysis")
    schedule_time = Column(String(10), default="06:00")            # HH:MM
    enabled = Column(Integer, default=1)
    last_run = Column(DateTime, nullable=True)
    next_run = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class WatchedTicker(Base):
    __tablename__ = "watched_tickers"
    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(20), nullable=False)        # 股票代码，如 NVDA
    name = Column(String(100), nullable=False)          # 显示名称，如 英伟达
    category = Column(String(50), default="AI芯片")    # 分类标签
    enabled = Column(Integer, default=1)
    notes = Column(String(500), default="")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class AnalysisFramework(Base):
    __tablename__ = "analysis_framework"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), default="")
    description = Column(Text, default="")
    is_active = Column(Integer, default=0)       # only one active at a time
    framework_data = Column(Text, default=None)    # JSON: hierarchical layers→sectors→companies
    layer_definition = Column(Text, default="[]")  # JSON array: layer/column metadata (derived)
    keyword_dict = Column(Text, default="{}")       # JSON object: {layer_id: [keywords]}
    entity_matrix = Column(Text, default="[]")      # JSON array: company→matrix entries (derived)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class StockCapex(Base):
    __tablename__ = "stock_capex"
    id = Column(Integer, primary_key=True, index=True)
    stock_code = Column(String(20), nullable=False, index=True)
    market = Column(String(10), nullable=False)          # A / HK / US / SECTOR
    report_year = Column(String(10), default="")          # e.g. "2024"
    capex = Column(Float, nullable=True)                  # yuan, absolute value
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)
    __table_args__ = (UniqueConstraint("stock_code", "market", name="uq_capex_code_market"),)


class MacroCache(Base):
    __tablename__ = "macro_cache"
    id = Column(Integer, primary_key=True)
    cache_key = Column(String(100), unique=True, nullable=False, index=True)
    data_json = Column(Text, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class PremarketChainSignal(Base):
    """持久化 AI 产业链每日追踪信号，供下次报告生成时注入"昨日信号状态"。"""
    __tablename__ = "premarket_chain_signals"
    id = Column(Integer, primary_key=True, index=True)
    signal_date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    theme = Column(String(100), nullable=False)                   # 主题/方向名称
    direction = Column(String(20), default="stable")              # strengthening|stable|weakening
    confidence = Column(String(20), default="medium")             # high|medium|low
    summary = Column(Text, default="")                            # 简短摘要
    catalysts = Column(Text, default="[]")                        # JSON array of catalyst strings
    risks = Column(Text, default="[]")                            # JSON array of risk strings
    report_id = Column(Integer, nullable=True, index=True)        # 关联 premarket_reports.id
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class OperationLog(Base):
    __tablename__ = "operation_logs"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)
    username = Column(String(50), default="")
    action = Column(String(50), nullable=False)      # login, logout, add_stock, remove_stock, update_notes, create_user, delete_user, refresh, etc.
    target = Column(String(100), default="")          # what was acted upon (stock code, user id, etc.)
    detail = Column(Text, default="")                 # extra info
    ip_address = Column(String(50), default="")
    ip_location = Column(String(100), default="")
    created_at = Column(DateTime, default=datetime.datetime.utcnow, index=True)


class Portfolio(Base):
    __tablename__ = "portfolios"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=False)
    name = Column(String(100), default="默认组合")
    base_currency = Column(String(10), default="CNY")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class PortfolioTransaction(Base):
    __tablename__ = "portfolio_transactions"
    id = Column(Integer, primary_key=True, index=True)
    portfolio_id = Column(Integer, index=True, nullable=False)
    user_id = Column(Integer, index=True, nullable=False)
    stock_code = Column(String(20), nullable=False, index=True)
    market = Column(String(10), nullable=False)
    side = Column(String(10), nullable=False)          # buy | sell
    quantity = Column(Float, nullable=False)
    price = Column(Float, nullable=False)
    fee = Column(Float, default=0.0)
    trade_date = Column(String(10), nullable=False)    # YYYY-MM-DD
    note = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class FxRate(Base):
    __tablename__ = "fx_rates"
    id = Column(Integer, primary_key=True, index=True)
    currency = Column(String(10), unique=True, nullable=False, index=True)  # USD / HKD -> CNY
    rate = Column(Float, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow)


class AlertRule(Base):
    __tablename__ = "alert_rules"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=False)
    name = Column(String(100), nullable=False)
    stock_code = Column(String(20), nullable=False, index=True)
    market = Column(String(10), default="A")
    rule_type = Column(String(40), nullable=False)
    operator = Column(String(10), default=">")
    threshold = Column(Float, nullable=True)
    params_json = Column(Text, default="{}")
    enabled = Column(Integer, default=1)
    cooldown_secs = Column(Integer, default=1800)
    last_state = Column(Integer, default=0)            # 0=idle, 1=condition was true
    last_triggered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class AlertEvent(Base):
    __tablename__ = "alert_events"
    id = Column(Integer, primary_key=True, index=True)
    rule_id = Column(Integer, index=True, nullable=False)
    user_id = Column(Integer, index=True, nullable=False)
    stock_code = Column(String(20), default="")
    market = Column(String(10), default="")
    triggered_at = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    trigger_value = Column(Float, nullable=True)
    message = Column(Text, default="")
    channel_status = Column(Text, default="")           # JSON per-channel delivery result
    read_at = Column(DateTime, nullable=True)


class NotificationChannel(Base):
    __tablename__ = "notification_channels"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)  # None = global
    name = Column(String(100), nullable=False)
    channel_type = Column(String(30), default="wecom")    # wecom
    config_json = Column(Text, default="{}")              # {"webhook_url": "..."}
    enabled = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
