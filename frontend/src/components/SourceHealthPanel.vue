<template>
  <div class="sh-mask" @click.self="$emit('close')">
    <div class="sh-modal">
      <div class="sh-hdr">
        <div>
          <h2>数据源健康</h2>
          <span class="sh-sub">上游主机熔断 / 延迟 / 数据新鲜度（仅管理员）</span>
        </div>
        <div class="sh-hdr-r">
          <button class="sh-btn" @click="load" :disabled="loading">{{ loading ? '刷新中...' : '刷新' }}</button>
          <button class="sh-x" @click="$emit('close')">×</button>
        </div>
      </div>

      <div v-if="error" class="sh-error">{{ error }}</div>

      <h3 class="sh-title">数据新鲜度</h3>
      <div class="sh-cards">
        <div v-for="item in freshness" :key="item.label" class="sh-card" :class="item.status">
          <div class="sh-card-top">
            <span>{{ item.label }}</span>
            <span class="sh-badge">{{ statusText(item.status) }}</span>
          </div>
          <strong>{{ item.value ?? '—' }}</strong>
          <small>
            <template v-if="item.rows != null">{{ item.rows }} 行</template>
            <template v-if="item.rows != null && (item.enabled_rules != null || item.unread_events != null)"> · </template>
            <template v-if="item.enabled_rules != null">启用规则 {{ item.enabled_rules }} · 未读 {{ item.unread_events }}</template>
            <template v-if="item.rows != null && item.enabled_rules == null && item.unread_events == null && item.status"> </template>
          </small>
          <small v-if="item.age_days != null">{{ item.age_days }} 天前</small>
          <small v-if="item.updated_at">更新：{{ item.updated_at }}</small>
        </div>
      </div>

      <h3 class="sh-title">上游主机</h3>
      <div v-if="!upstreamRows.length" class="sh-empty">暂无上游请求记录（服务启动后产生请求即显示）</div>
      <div v-else class="sh-table-wrap">
        <table class="sh-table">
          <thead>
            <tr>
              <th>主机</th>
              <th>状态</th>
              <th class="num">成功</th>
              <th class="num">失败</th>
              <th class="num">平均耗时</th>
              <th>最近成功</th>
              <th>最近失败</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in upstreamRows" :key="row.host">
              <td class="sh-host">{{ row.host }}</td>
              <td>
                <span class="sh-state" :class="row.circuit_open ? 'open' : 'ok'">
                  {{ row.circuit_open ? '熔断中 ' + row.circuit_remaining_s + 's' : '正常' }}
                </span>
              </td>
              <td class="num">{{ row.ok }}</td>
              <td class="num">{{ row.fail }}</td>
              <td class="num">{{ row.avg_ms != null ? row.avg_ms + ' ms' : '—' }}</td>
              <td>{{ fmtEpoch(row.last_ok_at) }}</td>
              <td>{{ fmtEpoch(row.last_fail_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <h3 class="sh-title">接口请求概览</h3>
      <div class="sh-req-top">运行 {{ uptime }}</div>
      <div v-if="endpointRows.length" class="sh-table-wrap">
        <table class="sh-table">
          <thead><tr><th>端点</th><th class="num">请求数</th><th class="num">错误数</th><th class="num">平均耗时</th></tr></thead>
          <tbody>
            <tr v-for="e in endpointRows" :key="e.path">
              <td class="sh-host">{{ e.path }}</td>
              <td class="num">{{ e.count }}</td>
              <td class="num" :class="{ bad: e.errors > 0 }">{{ e.errors }}</td>
              <td class="num">{{ e.avg_ms }} ms</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="sh-empty">暂无请求记录</div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { fetchSourceHealth } from '../api/index.js'

const data = ref({ upstream: {}, freshness: [], requests: { endpoints: {}, uptime_s: 0 } })
const loading = ref(false)
const error = ref('')

const freshness = computed(() => data.value.freshness || [])
const upstreamRows = computed(() => Object.entries(data.value.upstream || {}).map(([host, v]) => ({ host, ...v })))
const endpointRows = computed(() => Object.entries(data.value.requests?.endpoints || {}).map(([path, v]) => ({ path, ...v })))
const uptime = computed(() => {
  const s = Math.round(data.value.requests?.uptime_s || 0)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
  return `${h}h ${m}m`
})

function fmtEpoch(ts) {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  return d.toLocaleString('zh-CN', { hour12: false })
}
function statusText(s) {
  return { ok: '正常', warning: '偏旧', empty: '无数据' }[s] || s
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await fetchSourceHealth()
    data.value = res.data || {}
  } catch (e) {
    error.value = e.response?.data?.detail || '加载失败'
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<style scoped>
.sh-mask { position: fixed; inset: 0; background: rgba(0,0,0,.35); z-index: 1300; display: flex; align-items: center; justify-content: center; padding: 16px; }
.sh-modal { background: #fff; border-radius: 10px; width: 960px; max-width: 100%; max-height: 88vh; overflow-y: auto; padding: 16px; box-shadow: 0 20px 50px rgba(0,0,0,.25); }
.sh-hdr { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 12px; }
.sh-hdr h2 { margin: 0; font-size: 17px; }
.sh-sub { font-size: 12px; color: #6b7280; }
.sh-hdr-r { display: flex; gap: 8px; align-items: center; }
.sh-btn { border: 1px solid #d1d5db; background: #fff; color: #374151; border-radius: 6px; padding: 5px 10px; cursor: pointer; font-size: 12px; }
.sh-x { border: none; background: none; font-size: 24px; color: #9ca3af; cursor: pointer; }
.sh-error { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; padding: 8px 10px; border-radius: 6px; margin-bottom: 10px; font-size: 13px; }
.sh-title { font-size: 14px; margin: 14px 0 8px; color: #111827; }
.sh-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; }
.sh-card { border: 1px solid #e5e7eb; border-radius: 8px; padding: 9px 10px; display: flex; flex-direction: column; gap: 3px; background: #fff; }
.sh-card.warning { border-color: #fcd34d; background: #fffbeb; }
.sh-card.empty { border-color: #fecaca; background: #fef2f2; }
.sh-card-top { display: flex; justify-content: space-between; font-size: 12px; color: #6b7280; }
.sh-badge { font-size: 11px; border-radius: 4px; padding: 0 5px; background: #f3f4f6; }
.sh-card.warning .sh-badge { background: #fde68a; color: #92400e; }
.sh-card.empty .sh-badge { background: #fecaca; color: #b91c1c; }
.sh-card strong { font-size: 14px; color: #111827; }
.sh-card small { font-size: 11px; color: #9ca3af; }
.sh-table-wrap { overflow-x: auto; }
.sh-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.sh-table th, .sh-table td { padding: 7px 6px; border-bottom: 1px solid #f3f4f6; text-align: left; white-space: nowrap; }
.sh-table th { color: #6b7280; font-weight: 600; }
.sh-table .num { text-align: right; font-variant-numeric: tabular-nums; }
.sh-host { font-family: ui-monospace, monospace; color: #374151; }
.sh-state { border-radius: 4px; padding: 1px 6px; font-size: 11px; }
.sh-state.ok { background: #dcfce7; color: #15803d; }
.sh-state.open { background: #fee2e2; color: #b91c1c; }
.bad { color: #dc2626; font-weight: 600; }
.sh-empty { color: #9ca3af; font-size: 13px; padding: 10px 0; }
.sh-req-top { font-size: 12px; color: #6b7280; margin-bottom: 6px; }
</style>
