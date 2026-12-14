/** API client for stock dashboard. */
import axios from 'axios'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
})

// Inject JWT token into every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Handle 401 globally
api.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem('token')
      localStorage.removeItem('username')
      window.dispatchEvent(new Event('auth:logout'))
      window.location.hash = '#/login'
    }
    return Promise.reject(err)
  },
)

export default api

// ── Auth ──

export function login(username, password) {
  return api.post('/auth/login', { username, password })
}

export function register(username, password) {
  return api.post('/auth/register', { username, password })
}

// ── Watchlist ──

export function listStocks(params = {}) {
  return api.get('/stocks/list', { params })
}

export function addStock(code, market, name) {
  return api.post('/stocks/add', { stock_code: code, market, stock_name: name })
}

export function removeStock(id) {
  return api.delete(`/stocks/${id}`)
}

export function updateNotes(id, notes) {
  return api.patch(`/stocks/${id}/notes`, { notes })
}

export function renameStock(id, stockName) {
  return api.patch(`/stocks/${id}/name`, { stock_name: stockName })
}

export function reorderStocks(order) {
  return api.post('/stocks/reorder', order)
}

export function showStock(id) {
  return api.patch(`/stocks/${id}/show`)
}

// ── Data ──

export function getStockDetail(id) {
  return api.get(`/stocks/${id}`)
}

export function fetchStockPreview(code, market = 'A') {
  return api.get(`/stocks/preview/${encodeURIComponent(code)}`, { params: { market } })
}

/**
 * Batch-fetch realtime data for many stocks in ONE request.
 * @param {Array<{code:string, market:string}>} stocks
 * @returns {Promise<Array>}
 */
export function batchFetch(stocks) {
  return api.post('/stocks/batch', { stocks })
}

/**
 * Refresh all stocks in the watchlist (backend fetches your watchlist from DB).
 * Returns full detail (realtime + news + chart) for every stock.
 */
export function refreshAll() {
  return api.post('/stocks/refresh')
}

/**
 * Price-only refresh: skips news and financial snapshots.
 * Fast path used by the 30-second auto-refresh interval.
 */
export function refreshPriceOnly() {
  return api.post('/stocks/refresh?mode=price')
}

/**
 * SSE 行情推送（fetch + ReadableStream 实现 —— EventSource 不支持自定义请求头）。
 * onData(items)：价格数据变化时回调；onClose(err)：流意外结束/出错时回调。
 * 返回停止函数（调用后不再触发任何回调）。
 */
export function streamPrices({ onData, onClose }) {
  const controller = new AbortController()
  ;(async () => {
    let err = null
    try {
      const token = localStorage.getItem('token')
      const res = await fetch(`${API_BASE_URL}/stocks/stream`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        signal: controller.signal,
      })
      if (!res.ok || !res.body) throw new Error(`stream HTTP ${res.status}`)
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buf = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        // SSE 帧以空行分隔；只处理 data 行，": hb" 心跳注释忽略
        let idx
        while ((idx = buf.indexOf('\n\n')) !== -1) {
          const frame = buf.slice(0, idx)
          buf = buf.slice(idx + 2)
          for (const line of frame.split('\n')) {
            if (line.startsWith('data: ')) {
              try { onData(JSON.parse(line.slice(6))) } catch (_) { /* 忽略坏帧 */ }
            }
          }
        }
      }
    } catch (e) {
      if (controller.signal.aborted) return
      err = e
    }
    if (!controller.signal.aborted && onClose) onClose(err)
  })()
  return () => controller.abort()
}

export function searchStocks(keyword) {
  return api.get(`/stocks/search/${encodeURIComponent(keyword)}`)
}

/**
 * Fetch news for a single stock. Only called when the news tab is opened.
 * Backend caches 1 hour; frontend Map-caches the same duration.
 */
export function fetchStockNews(code, market = 'A') {
  return api.get(`/stocks/news/${encodeURIComponent(code)}`, { params: { market } })
}

/**
 * Fetch full financial snapshot (debt_ratio, cash_profit_ratio, roe, profit_growth_rate).
 * Called lazily when the detail modal opens. Backend caches 24 h.
 */
export function fetchStockFinancials(code, market = 'A') {
  return api.get(`/stocks/financials/${encodeURIComponent(code)}`, { params: { market } })
}

export function fetchMarketIntel() {
  return api.get('/market-intel')
}

export function fetchSectorCongestion() {
  return api.get('/sector-congestion')
}

export function fetchSectorTop5(code) {
  return api.get(`/sectors/${encodeURIComponent(code)}/top5`)
}

export function triggerCapexRefresh() {
  return api.post('/stocks/capex/refresh')
}

export function fetchMacroData() {
  return api.get('/macro')
}

export function refreshMacroData() {
  return api.post('/macro/refresh')
}

export function fetchIndustrialProfit() {
  return api.get('/macro/profit')
}

export function refreshIndustrialProfit() {
  return api.post('/macro/profit/refresh')
}

export function fetchIndustrialCharts() {
  return api.get('/macro/industrial-charts')
}

export function refreshIndustrialCharts() {
  return api.post('/macro/industrial-charts/refresh')
}

export function fetchIndustrialProfitHistory() {
  return api.get('/macro/profit-history')
}

export function refreshIndustrialProfitHistory() {
  return api.post('/macro/profit-history/refresh')
}

// ── 主力净流入 TOP 20 ──
export function fetchFundFlowTop20() {
  return api.get('/macro/fund-flow/top20')
}

// ── 风险预警 ──
// stock_zh_a_spot 串行70页请求，最长可达35s；给60s宽限避免误触发超时
export const fetchRiskSentiment          = () => api.get('/risk/sentiment', { timeout: 60000 })
export const fetchRiskNorthFund          = () => api.get('/risk/north-fund')
export const fetchRiskMargin             = () => api.get('/risk/margin')
export const fetchRiskBlockTrades        = () => api.get('/risk/block-trades')
export const fetchRiskLhb                = () => api.get('/risk/lhb')
export const fetchRiskMacro              = () => api.get('/risk/macro')
export const fetchRiskRestricted         = () => api.get('/risk/restricted')
export const fetchRiskRestrictedHistory  = () => api.get('/risk/restricted/history', { timeout: 60000 })
export const fetchRiskRadar              = () => api.get('/risk/radar')

// ── Analysis Reports ──

export function listReports(stockCode, market) {
  return api.get('/reports', { params: { stock_code: stockCode, market } })
}

export function uploadReport(stockCode, market, title, file) {
  const fd = new FormData()
  fd.append('stock_code', stockCode)
  fd.append('market', market)
  fd.append('title', title)
  fd.append('file', file)
  return api.post('/reports/upload', fd)
}

export function addLinkReport(stockCode, market, title, url) {
  return api.post('/reports/link', { stock_code: stockCode, market, title, url })
}

export function deleteReport(id) {
  return api.delete(`/reports/${id}`)
}

// ── Admin / User Management ──

export function listUsers(page = 1, pageSize = 20) {
  return api.get('/admin/users', { params: { page, page_size: pageSize } })
}

export function createUser(username, password, role = 'user') {
  return api.post('/admin/users', { username, password, role })
}

export function updateUser(id, data) {
  return api.put(`/admin/users/${id}`, data)
}

export function deleteUser(id) {
  return api.delete(`/admin/users/${id}`)
}

// ── System Settings ──

export function getSystemSetting(key) {
  return api.get(`/admin/settings/${key}`)
}

export function updateSystemSetting(key, value) {
  return api.put(`/admin/settings/${key}`, { value })
}

// ── LLM Config ──

export function listLLMConfigs() {
  return api.get('/llm-configs')
}

export function getLLMConfig(id) {
  return api.get(`/llm-configs/${id}`)
}

export function createLLMConfig(data) {
  return api.post('/llm-configs', data)
}

export function updateLLMConfig(id, data) {
  return api.put(`/llm-configs/${id}`, data)
}

export function setDefaultLLMConfig(id) {
  return api.post(`/llm-configs/${id}/set-default`)
}

export function deleteLLMConfig(id) {
  return api.delete(`/llm-configs/${id}`)
}

// ── Admin / Operation Logs ──

export function listLogs(page = 1, pageSize = 20, filters = {}) {
  return api.get('/admin/logs', {
    params: { page, page_size: pageSize, ...filters },
  })
}

// ── Data Sources ──
export function listDataSources() { return api.get('/datasources') }
export function createDataSource(data) { return api.post('/datasources', data) }
export function updateDataSource(id, data) { return api.put(`/datasources/${id}`, data) }
export function deleteDataSource(id) { return api.delete(`/datasources/${id}`) }

// ── Prompt Templates ──
export function listPromptTemplates() { return api.get('/prompt-templates') }
export function createPromptTemplate(data) { return api.post('/prompt-templates', data) }
export function updatePromptTemplate(id, data) { return api.put(`/prompt-templates/${id}`, data) }
export function deletePromptTemplate(id) { return api.delete(`/prompt-templates/${id}`) }
export function setDefaultPromptTemplate(id) { return api.post(`/prompt-templates/${id}/set-default`) }

// ── Scheduled Tasks ──
export function listScheduledTasks() { return api.get('/scheduled-tasks') }
export function createScheduledTask(data) { return api.post('/scheduled-tasks', data) }
export function updateScheduledTask(id, data) { return api.put(`/scheduled-tasks/${id}`, data) }
export function deleteScheduledTask(id) { return api.delete(`/scheduled-tasks/${id}`) }

// ── Watched Tickers ──
export function listWatchedTickers() { return api.get('/watched-tickers') }
export function createWatchedTicker(data) { return api.post('/watched-tickers', data) }
export function updateWatchedTicker(id, data) { return api.put(`/watched-tickers/${id}`, data) }
export function deleteWatchedTicker(id) { return api.delete(`/watched-tickers/${id}`) }

// ── Analysis Frameworks ──
export function listFrameworks() { return api.get('/analysis-frameworks') }
export function getFramework(id) { return api.get(`/analysis-frameworks/${id}`) }
export function createFramework(data) { return api.post('/analysis-frameworks', data) }
export function updateFramework(id, data) { return api.put(`/analysis-frameworks/${id}`, data) }
export function deleteFramework(id) { return api.delete(`/analysis-frameworks/${id}`) }
export function setActiveFramework(id) { return api.post(`/analysis-frameworks/${id}/set-active`) }

// ── Premarket Analysis ──
export function triggerPremarket() { return api.post('/premarket/run') }
export function getLatestPremarket() { return api.get('/premarket/latest') }
export function listPremarketReports(limit = 20, offset = 0) { return api.get('/premarket/reports', { params: { limit, offset } }) }
export function getPremarketReport(id) { return api.get(`/premarket/reports/${id}`) }
export function getStreamText(id) { return api.get(`/premarket/stream-text/${id}`) }
export function synthesizeTTS(text, voice = 'zh-CN-XiaoxiaoNeural', rate = '-5%') {
  return api.post('/premarket/tts', { text, voice, rate }, { responseType: 'blob', timeout: 120000 })
}

// ── Quantitative Analysis ──
export function fetchQuanScores(params = {}) { return api.get('/quan/scores', { params }) }
export function fetchQuanTop(n = 20, tradeDate = null, model = 'factor') {
  return api.get('/quan/top', { params: { n, trade_date: tradeDate, model } })
}
export function fetchQuanStockScore(stockCode, model = 'factor', tradeDate = null) {
  return api.get(`/quan/scores/${stockCode}`, { params: { model, trade_date: tradeDate } })
}
export function fetchQuanDates(model = 'factor', limit = 30) {
  return api.get('/quan/dates', { params: { model, limit } })
}
export function fetchQuanChainFilters() { return api.get('/quan/chain-filters') }
export function fetchQuanThemeScores(params = {}) { return api.get('/quan/theme-scores', { params }) }

// ── Pipeline ──
export function triggerPipeline(trade_date = null, expand = false) {
  return api.post('/pipeline/trigger', { trade_date, expand })
}
export function fetchPipelineStatus() { return api.get('/pipeline/status') }
export function fetchPipelineLog(lines = 100) { return api.get('/pipeline/log', { params: { lines } }) }
export function fetchPoolStats() { return api.get('/pipeline/pool-stats') }
export function triggerPrecomputeTech(trade_date = null) {
  return api.post('/pipeline/precompute-tech', { trade_date })
}
export function fetchPrecomputeTechStatus() { return api.get('/pipeline/precompute-tech') }
// qlib subprocess cold-start can take 40 s; override the 30 s global timeout
export function fetchQuanStockLevels(stockCode) {
  return api.get(`/quan/scores/${stockCode}/levels`, { timeout: 90000 })
}

export function refreshQuanStockInfo() {
  return api.post('/quan/refresh-stock-info', {}, { timeout: 120000 })
}

// ── HMM 买卖点信号 ──
export function fetchHmmWatchlist() {
  return api.get('/hmm/watchlist')
}
export function fetchHmmSignal(stockCode) {
  return api.get(`/hmm/signal/${stockCode}`, { timeout: 150000 })
}
export function fetchHmmSignalHistory(stockCode, days = 20) {
  return api.get(`/hmm/signal/${stockCode}/history`, { params: { days } })
}

// ── Sector ──

export function fetchSectorTop5ByChange(code) {
  return api.get(`/sectors/${encodeURIComponent(code)}/top5-by-change`)
}

export function fetchSectorFundFlowTop10() {
  return api.get('/sector/fund-flow/top10')
}

export function fetchSectorHeatmap() {
  return api.get('/sector/heatmap')
}

export function fetchXueqiuHot(type = 10, force = false) {
  return api.get('/hot/xueqiu', { params: { type, ...(force ? { force: true } : {}) } })
}

export function fetchEMHot(force = false) {
  return api.get('/hot/eastmoney', { params: force ? { force: true } : {} })
}

export function fetchEMUpHot(force = false) {
  return api.get('/hot/em-up', { params: force ? { force: true } : {} })
}

export function fetchBaiduHot(force = false) {
  return api.get('/hot/baidu', { params: force ? { force: true } : {} })
}


// ── Portfolio ──

export function fetchPortfolioOverview() {
  return api.get('/portfolio/overview')
}

export function fetchPortfolioTransactions() {
  return api.get('/portfolio/transactions')
}

export function addPortfolioTransaction(payload) {
  return api.post('/portfolio/transactions', payload)
}

export function updatePortfolioTransaction(id, payload) {
  return api.put(`/portfolio/transactions/${id}`, payload)
}

export function deletePortfolioTransaction(id) {
  return api.delete(`/portfolio/transactions/${id}`)
}

export function fetchFxRates() {
  return api.get('/portfolio/fx-rates')
}

export function updateFxRate(payload) {
  return api.put('/portfolio/fx-rates', payload)
}

// ── Alerts ──

export function fetchAlertRules() {
  return api.get('/alerts/rules')
}

export function createAlertRule(payload) {
  return api.post('/alerts/rules', payload)
}

export function updateAlertRule(id, payload) {
  return api.put(`/alerts/rules/${id}`, payload)
}

export function deleteAlertRule(id) {
  return api.delete(`/alerts/rules/${id}`)
}

export function fetchAlertEvents(params = {}) {
  return api.get('/alerts/events', { params })
}

export function fetchAlertSummary() {
  return api.get('/alerts/summary')
}

export function markAlertRead(id) {
  return api.post(`/alerts/events/${id}/read`)
}

export function markAllAlertsRead() {
  return api.post('/alerts/events/read-all')
}

export function scanAlertsNow() {
  return api.post('/alerts/scan')
}

export function fetchNotificationChannels() {
  return api.get('/alerts/channels')
}

export function createNotificationChannel(payload) {
  return api.post('/alerts/channels', payload)
}

export function updateNotificationChannel(id, payload) {
  return api.put(`/alerts/channels/${id}`, payload)
}

export function deleteNotificationChannel(id) {
  return api.delete(`/alerts/channels/${id}`)
}

export function testNotificationChannel(id) {
  return api.post(`/alerts/channels/${id}/test`)
}

// ── Source health ──

export function fetchSourceHealth() {
  return api.get('/admin/source-health')
}
