"""Pydantic schemas for API request/response validation."""
from pydantic import BaseModel
from typing import Optional, List


# ── Auth ──

class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str


# ── Watchlist ──

class AddStockRequest(BaseModel):
    stock_code: str
    market: str  # A, HK, US
    stock_name: Optional[str] = ""


class UpdateNotesRequest(BaseModel):
    notes: str


class UpdateNameRequest(BaseModel):
    stock_name: str


class StockDataResponse(BaseModel):
    id: int
    stock_code: str
    market: str
    stock_name: str
    notes: str
    item_type: str = "stock"
    price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    prev_close: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    open: Optional[float] = None
    volume: Optional[float] = None
    amount: Optional[float] = None
    turnover_rate: Optional[float] = None
    pe: Optional[float] = None
    pe_ttm: Optional[float] = None
    market_cap: Optional[float] = None
    float_market_cap: Optional[float] = None
    amplitude: Optional[float] = None
    profit_growth_rate: Optional[float] = None
    roe: Optional[float] = None
    debt_ratio: Optional[float] = None
    cash_profit_ratio: Optional[float] = None
    peg: Optional[float] = None
    signal: Optional[str] = None
    capex: Optional[float] = None           # yuan, cumulative YTD, absolute value
    capex_period: Optional[str] = None      # e.g. "2025Q3累计" / "2025年报"
    board_type: str = ""           # "industry" | "concept" for sectors
    up_count: Optional[int] = None     # sector: stocks up
    down_count: Optional[int] = None   # sector: stocks down
    news: List[dict] = []
    chart_data: List = []


class StockListItem(BaseModel):
    id: int
    stock_code: str
    market: str
    stock_name: str
    notes: str
    sort_order: int
    item_type: str = "stock"


# ── Admin / User Management ──

class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    is_active: bool = True
    created_at: Optional[str] = ""

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "user"


class UserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


class SystemSettingResponse(BaseModel):
    key: str
    value: str


class SystemSettingUpdate(BaseModel):
    value: str


class PaginatedUsers(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[UserResponse]


# ── Admin / Operation Logs ──

class LogEntry(BaseModel):
    id: int
    user_id: Optional[int] = None
    username: str
    action: str
    target: str
    detail: str
    ip_address: str
    ip_location: str = ""
    created_at: Optional[str] = ""

    class Config:
        from_attributes = True


class PaginatedLogs(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[LogEntry]


# ── LLM Config ──

class LLMConfigCreate(BaseModel):
    name: str
    provider: str = "custom"
    base_url: str
    model_name: str
    api_key: str = ""
    description: str = ""
    is_default: bool = False


class LLMConfigUpdate(BaseModel):
    name: Optional[str] = None
    provider: Optional[str] = None
    base_url: Optional[str] = None
    model_name: Optional[str] = None
    api_key: Optional[str] = None
    description: Optional[str] = None
    is_default: Optional[bool] = None


class LLMConfigResponse(BaseModel):
    id: int
    name: str
    provider: str
    base_url: str
    model_name: str
    api_key_masked: str      # 脱敏展示，格式：前4位 + *×8 + 后4位
    description: str
    is_default: bool
    created_at: Optional[str] = ""
    updated_at: Optional[str] = ""

    class Config:
        from_attributes = True


# ── Data Sources ──

class DataSourceCreate(BaseModel):
    name: str
    url: str
    source_type: str = "rss"
    category: str = "国际"
    notes: str = ""
    enabled: bool = True

class DataSourceUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    source_type: Optional[str] = None
    category: Optional[str] = None
    notes: Optional[str] = None
    enabled: Optional[bool] = None

class DataSourceResponse(BaseModel):
    id: int
    name: str
    url: str
    source_type: str
    category: str
    notes: str
    enabled: bool
    created_at: Optional[str] = ""
    class Config:
        from_attributes = True


# ── Watched Tickers ──

class WatchedTickerCreate(BaseModel):
    symbol: str
    name: str
    category: str = "AI芯片"
    enabled: bool = True
    notes: str = ""

class WatchedTickerUpdate(BaseModel):
    symbol: Optional[str] = None
    name: Optional[str] = None
    category: Optional[str] = None
    enabled: Optional[bool] = None
    notes: Optional[str] = None

class WatchedTickerResponse(BaseModel):
    id: int
    symbol: str
    name: str
    category: str
    enabled: bool
    notes: str
    created_at: Optional[str] = ""
    class Config:
        from_attributes = True


# ── Prompt Templates ──

class PromptTemplateCreate(BaseModel):
    name: str
    content: str
    status: str = "active"
    is_default: bool = False

class PromptTemplateUpdate(BaseModel):
    name: Optional[str] = None
    content: Optional[str] = None
    status: Optional[str] = None
    is_default: Optional[bool] = None

class PromptTemplateResponse(BaseModel):
    id: int
    name: str
    content: str
    status: str
    is_default: bool
    created_at: Optional[str] = ""
    updated_at: Optional[str] = ""
    class Config:
        from_attributes = True


# ── Scheduled Tasks ──

class ScheduledTaskCreate(BaseModel):
    name: str
    task_type: str = "premarket_analysis"
    schedule_time: str = "06:00"
    enabled: bool = True

class ScheduledTaskUpdate(BaseModel):
    name: Optional[str] = None
    schedule_time: Optional[str] = None
    enabled: Optional[bool] = None

class ScheduledTaskResponse(BaseModel):
    id: int
    name: str
    task_type: str
    schedule_time: str
    enabled: bool
    last_run: Optional[str] = None
    next_run: Optional[str] = None
    created_at: Optional[str] = ""
    class Config:
        from_attributes = True


# ── Premarket Reports ──

class PremarketReportResponse(BaseModel):
    id: int
    report_date: str
    report_time: str
    report_path: str
    analysis_json: str
    status: str
    error_msg: str
    created_at: Optional[str] = ""
    class Config:
        from_attributes = True


# ── Portfolio ──

class PortfolioTransactionCreate(BaseModel):
    stock_code: str
    market: str = "A"
    side: str  # buy | sell
    quantity: float
    price: float
    fee: float = 0.0
    trade_date: str  # YYYY-MM-DD
    note: str = ""


class PortfolioTransactionUpdate(BaseModel):
    quantity: Optional[float] = None
    price: Optional[float] = None
    fee: Optional[float] = None
    trade_date: Optional[str] = None
    note: Optional[str] = None


class PortfolioTransactionResponse(BaseModel):
    id: int
    stock_code: str
    market: str
    side: str
    quantity: float
    price: float
    fee: float
    trade_date: str
    note: str
    created_at: Optional[str] = ""
    class Config:
        from_attributes = True


class FxRateUpdate(BaseModel):
    currency: str
    rate: float


# ── Alerts ──

class AlertRuleCreate(BaseModel):
    name: str
    stock_code: str
    market: str = "A"
    rule_type: str
    operator: str = ">"
    threshold: Optional[float] = None
    params: dict = {}
    enabled: bool = True
    cooldown_secs: int = 1800


class AlertRuleUpdate(BaseModel):
    name: Optional[str] = None
    rule_type: Optional[str] = None
    operator: Optional[str] = None
    threshold: Optional[float] = None
    params: Optional[dict] = None
    enabled: Optional[bool] = None
    cooldown_secs: Optional[int] = None


class AlertRuleResponse(BaseModel):
    id: int
    name: str
    stock_code: str
    market: str
    rule_type: str
    operator: str
    threshold: Optional[float] = None
    params: dict = {}
    enabled: bool
    cooldown_secs: int
    last_triggered_at: Optional[str] = None
    created_at: Optional[str] = ""


class AlertEventResponse(BaseModel):
    id: int
    rule_id: int
    rule_name: str = ""
    stock_code: str
    market: str
    triggered_at: Optional[str] = ""
    trigger_value: Optional[float] = None
    message: str
    read: bool = False
    channel_status: str = ""


class NotificationChannelCreate(BaseModel):
    name: str
    channel_type: str = "wecom"
    webhook_url: str
    enabled: bool = True


class NotificationChannelUpdate(BaseModel):
    name: Optional[str] = None
    webhook_url: Optional[str] = None
    enabled: Optional[bool] = None


class NotificationChannelResponse(BaseModel):
    id: int
    name: str
    channel_type: str
    webhook_url_masked: str
    enabled: bool
    created_at: Optional[str] = ""
