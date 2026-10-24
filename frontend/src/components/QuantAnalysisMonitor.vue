<template>
  <div class="quan-wrap">
    <!-- Header -->
    <div class="quan-hdr">
      <div class="quan-hdr-l">
        <span class="quan-title clickable-title" @click="rulesModal = true"
              title="点击查看规则说明">⚡ 量化分析评分</span>
        <span class="model-badge">FACTOR</span>
        <span v-if="tradeDate" class="date-badge">📅 {{ tradeDate }}</span>
      </div>
      <div class="quan-hdr-r">
        <span v-if="!hasData && !loading" class="no-data-hint">暂无数据，请先运行量化模型</span>
        <input
          v-if="hasData"
          v-model="searchQuery"
          class="search-input"
          placeholder="代码 / 名称搜索..."
          @input="currentPage = 0"
        />
        <button class="refresh-btn" :class="{ spinning: loading }" @click="load" title="刷新">↻</button>
        <button class="pipeline-btn"
                :class="pipelineStatusCls"
                @click="pipelineModal = true"
                :title="`训练流水线 (${pipelineState.status})`">
          ⚙ 训练
        </button>
      </div>
    </div>

    <!-- Pipeline control modal -->
    <Teleport to="body">
      <div v-if="pipelineModal" class="modal-overlay" @click.self="pipelineModal = false">
        <div class="modal pipeline-modal">
          <div class="modal-hdr">
            <span class="modal-title">⚙ 训练流水线</span>
            <button class="close-btn" @click="pipelineModal = false">×</button>
          </div>
          <div class="modal-body pipeline-body">
            <!-- Pool stats -->
            <div class="pipe-section">
              <div class="pipe-sec-title">AI产业链股票池</div>
              <div v-if="poolStats.total" class="pipe-stats">
                <span class="pipe-stat">共 <strong>{{ poolStats.total }}</strong> 只</span>
                <span v-for="c in poolStats.by_chain" :key="c.chain" class="pipe-stat">
                  {{ c.chain || '其他' }}: <strong>{{ c.n }}</strong>
                </span>
              </div>
              <div v-else class="pipe-empty">股票池未构建 — 运行流水线后填充</div>
            </div>

            <!-- Trigger controls -->
            <div class="pipe-section">
              <div class="pipe-sec-title">触发训练</div>
              <div class="pipe-controls">
                <input v-model="pipelineDate" class="pipe-date-input" type="date" />
                <button class="pipe-run-btn"
                        :disabled="pipelineRunning"
                        @click="runPipeline">
                  {{ pipelineRunning ? '运行中…' : '▶ 执行' }}
                </button>
              </div>
            </div>

            <!-- Status -->
            <div class="pipe-section">
              <div class="pipe-sec-title">
                运行状态
                <!-- 运行中由进度条表达状态，徽章仅在 未运行/成功/出错 时显示 -->
                <span v-if="pipelineState.status !== 'running' && pipelineState.status !== 'pending'"
                      :class="['pipe-status-badge', 'pipe-st-' + pipelineState.status]">
                  {{ statusLabel(pipelineState.status) }}
                </span>
                <button class="pipe-refresh-btn" @click="refreshPipelineStatus">↻</button>
              </div>

              <!-- Progress bar + ETA (only while running) -->
              <div v-if="pipelineState.status === 'running' || pipelineState.status === 'pending'" class="pipe-progress-wrap">
                <div class="pipe-progress-head">
                  <span class="pipe-step-label">
                    [{{ pipelineState.step_index || 0 }}/{{ pipelineState.total_steps || 10 }}]
                    {{ pipelineState.step_name || '准备中…' }}
                  </span>
                  <span class="pipe-eta">
                    {{ pipelineState.progress_pct ?? 0 }}%
                    <span v-if="pipelineState.eta_seconds != null" class="pipe-eta-time">
                      · 剩余 {{ fmtEta(pipelineState.eta_seconds) }}
                    </span>
                  </span>
                </div>
                <div class="pipe-progress-bar">
                  <div class="pipe-progress-fill" :style="{ width: (pipelineState.progress_pct ?? 0) + '%' }"></div>
                </div>
              </div>

              <div v-if="pipelineState.started" class="pipe-meta">
                开始: {{ pipelineState.started?.slice(0,19) }}
                <span v-if="pipelineState.ended">  结束: {{ pipelineState.ended?.slice(0,19) }}</span>
              </div>
            </div>

            <!-- Log -->
            <div class="pipe-section pipe-log-section">
              <div class="pipe-sec-title">
                最近日志
                <button class="pipe-refresh-btn" @click="refreshPipelineLog">↻</button>
              </div>
              <pre class="pipe-log">{{ pipelineLog || '(暂无日志)' }}</pre>
            </div>

            <!-- Precompute tech levels -->
            <div class="pipe-section">
              <div class="pipe-sec-title">
                预计算技术指标
                <span :class="['pipe-status-badge', 'pipe-st-' + precomputeState.status]">
                  {{ precomputeState.status }}
                </span>
                <button class="pipe-refresh-btn" @click="refreshPrecomputeStatus">↻</button>
              </div>
              <div class="pipe-desc">
                <strong>推荐：</strong>在本地执行训练流水线（已含预计算 + 同步），无需点此按钮。<br>
                此处为<strong>应急备用</strong>：对云端缺失的股票，通过腾讯 K 线接口（单只按需计算）补充技术指标。
              </div>
              <div class="pipe-controls">
                <button class="pipe-run-btn"
                        :disabled="precomputeState.status === 'running'"
                        @click="runPrecomputeTech">
                  {{ precomputeState.status === 'running' ? `计算中 ${precomputeState.done}/${precomputeState.total}…` : '▶ 预计算' }}
                </button>
              </div>
              <div v-if="precomputeState.started" class="pipe-meta">
                开始: {{ precomputeState.started?.slice(0,19) }}
                <span v-if="precomputeState.ended"> 结束: {{ precomputeState.ended?.slice(0,19) }}</span>
                <span v-if="precomputeState.total"> · 完成: {{ precomputeState.done }}/{{ precomputeState.total }}，失败: {{ precomputeState.failed }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <div v-if="loading && !hasData" class="loading-tip">量化数据加载中...</div>

    <template v-else-if="hasData">
      <!-- Universe tabs (between header and stats) -->
      <div class="universe-tabs h-scroll">
        <button
          v-for="tab in universeTabs" :key="tab.key"
          :class="['utab no-shrink', { active: activeUniverse === tab.key }]"
          @click="activeUniverse = tab.key; currentPage = 0; searchQuery = ''"
        >
          {{ tab.label }}
          <span class="utab-cnt">{{ tab.count }}</span>
        </button>
      </div>

      <!-- Subsector selector (theme tab only) — dropdown + "更多" popup -->
      <div v-if="activeUniverse === 'theme'" class="ssec-bar">
        <!-- Compact select for top slots -->
        <div class="ssec-select-wrap">
          <select class="ssec-select" :value="selectedSubsector ?? '__all__'"
                  @change="onSsecSelect($event.target.value)">
            <option value="__all__">全部板块（{{ themeScores.length }}只）</option>
            <optgroup v-for="chain in ssecByChain" :key="chain.key" :label="chain.label">
              <option v-for="ss in chain.items" :key="ss.key" :value="ss.key">
                {{ ss.name }}（{{ ss.n_stocks }}只）
              </option>
            </optgroup>
          </select>
          <span class="ssec-select-arrow">▾</span>
        </div>
        <!-- Active badge -->
        <span v-if="selectedSubsector" class="ssec-active-badge">
          {{ subsectorDisplayName(selectedSubsector) }}
          <button class="ssec-clear-btn" @click="selectedSubsector = null; currentPage = 0" title="清除筛选">×</button>
        </span>
        <button class="fill-info-btn" :disabled="fillInfoLoading" @click="fillStockInfo"
                title="补全主题链股票缺失的名称和行业数据">
          {{ fillInfoLoading ? '补全中…' : '⟳ 补全信息' }}
        </button>
      </div>

      <!-- Stats row (clickable) -->
      <div class="stats-row">
        <div class="stat-card" @click="showStockList('all')">
          <div class="stat-val c-dark">{{ activeStats.total }}</div>
          <div class="stat-lbl">覆盖股票</div>
        </div>
        <div class="stat-card stat-card--strong" @click="showStockList('strong')">
          <div class="stat-val c-green">{{ activeStats.strongBuy }}</div>
          <div class="stat-lbl">强烈推荐 ≥90</div>
        </div>
        <div class="stat-card stat-card--buy" @click="showStockList('buy')">
          <div class="stat-val c-lime">{{ activeStats.buy }}</div>
          <div class="stat-lbl">推荐 75–90</div>
        </div>
        <div class="stat-card stat-card--neutral" @click="showStockList('neutral')">
          <div class="stat-val c-sky">{{ activeStats.neutral }}</div>
          <div class="stat-lbl">中性 50–75</div>
        </div>
        <div class="stat-card stat-card--avoid" @click="showStockList('avoid')">
          <div class="stat-val c-red">{{ activeStats.avoid }}</div>
          <div class="stat-lbl">回避 &lt;50</div>
        </div>
      </div>

      <!-- Full list (paginated) -->
      <div class="section">
        <div class="section-hdr">
          <span class="section-title">🏆
            {{ activeUniverse === 'theme'
                ? (selectedSubsector ? subsectorDisplayName(selectedSubsector) : '主题链')
                : (activeUniverse === 'star50' ? '科创50' : '沪深300') }}全量评分</span>
          <span class="section-sub">{{ filteredActiveScores.length }} 只符合条件</span>
          <div class="page-nav">
            <select class="page-size-sel" :value="pageSize" @change="onPageSizeChange($event.target.value)" title="每页条数">
              <option v-for="n in PAGE_SIZE_OPTIONS" :key="n" :value="n">{{ n }}条/页</option>
            </select>
            <template v-if="totalPages > 1">
              <button class="page-btn" :disabled="currentPage === 0" @click="currentPage--">‹</button>
              <span class="page-info">{{ currentPage + 1 }}/{{ totalPages }}</span>
              <button class="page-btn" :disabled="currentPage >= totalPages - 1" @click="currentPage++">›</button>
            </template>
          </div>
        </div>
        <div class="tbl-head">
          <span>排名</span><span>代码 / 名称</span><span>行业</span>
          <span>行业排名</span><span>PE</span><span>PEG</span>
          <span>股价 / 涨跌</span><span>百分位</span><span>评级</span><span>自选</span>
        </div>
        <div v-for="row in pagedScores" :key="row.stock_code"
             class="tbl-row" :class="labelCls(row.label)" @click="openDetail(row)" style="cursor:pointer">
          <span class="rank-num">#{{ row.rank }}</span>
          <div class="code-col">
            <span class="code-text">{{ row.stock_code }}</span>
            <span class="name-text">{{ row.stock_name || '—' }}</span>
          </div>
          <div class="industry-col" :title="row.industry || ''">
            <span>{{ row.industry || '—' }}</span>
            <span v-if="activeUniverse === 'theme' && row.subsector && !selectedSubsector"
                  class="subsector-tag"
                  :class="{ 'has-multi': row.subsectors_all?.length }"
                  :data-tip="row.subsectors_all?.length ? subsectorTooltip(row) : null">
              {{ subsectorDisplayName(row.subsector) }}
            </span>
          </div>
          <span class="ind-rank-col">
            <span v-if="row.industry_rank" class="ind-rank-val">{{ row.industry_rank }}</span>
            <span v-if="row.industry_total" class="ind-rank-sep">/</span>
            <span v-if="row.industry_total" class="ind-rank-total">{{ row.industry_total }}</span>
            <span v-else class="ind-rank-na">—</span>
          </span>
          <span class="pe-col">
            <span v-if="row.pe != null" :class="['pe-val', peCls(row.pe)]">
              {{ row.pe.toFixed(1) }}<span class="pe-sym">×</span>
            </span>
            <span v-else class="pe-na">—</span>
          </span>
          <span class="peg-col">
            <span v-if="row.peg != null" :class="pegCls(row.peg)">{{ row.peg.toFixed(2) }}</span>
            <span v-else class="peg-na">—</span>
          </span>
          <div class="price-col">
            <span class="price-val">{{ row.price != null ? row.price.toFixed(2) : '—' }}</span>
            <span :class="['chg-val', chgCls(row.change_pct)]">{{ fmtChg(row.change_pct) }}</span>
          </div>
          <div class="pct-col">
            <div class="pct-bar-wrap">
              <div class="pct-bar" :class="barCls(row.percentile_score)"
                   :style="{ width: row.percentile_score + '%' }"></div>
            </div>
            <span class="pct-val">{{ row.percentile_score.toFixed(1) }}</span>
          </div>
          <div class="label-col">
            <span :class="['label-tag', labelCls(row.label)]">{{ row.label }}</span>
            <span v-if="row.opportunity_tag === '成长窗口'"
                  :class="['opp-tag', row.stock_code?.startsWith('688') ? 'opp-tag--star' : '']"
                  :title="oppTagTip(row)">
              {{ row.stock_code?.startsWith('688') ? '⚡ 科创成长' : '⚡ 成长窗口' }}
            </span>
            <span v-if="row.sector_warning" :class="['warn-tag', warnCls(row.sector_warning)]"
                  :title="warnTip(row.sector_warning)">
              {{ row.sector_warning === '板块拥挤' ? '⚠ 拥挤' : '🔥 过热' }}
            </span>
          </div>
          <div class="action-col">
            <span v-if="props.watchlistCodes.includes(row.stock_code)" class="wl-added" title="已在自选">✓</span>
            <button v-else class="wl-add-btn"
                    :disabled="addingCodes.has(row.stock_code)"
                    :class="{ 'wl-adding': addingCodes.has(row.stock_code) }"
                    @click="handleAdd(row, $event)">
              {{ addingCodes.has(row.stock_code) ? '…' : '+' }}
            </button>
          </div>
        </div>
        <div v-if="filteredActiveScores.length === 0" class="empty-tip">
          {{ searchQuery ? '无匹配结果' : '暂无数据' }}
        </div>
      </div>
    </template>

    <!-- Rules explanation modal -->
    <Teleport to="body">
      <div v-if="rulesModal" class="modal-overlay" @click.self="rulesModal = false">
        <div class="modal rules-modal">
          <div class="modal-hdr">
            <span class="modal-title">📊 量化分析规则说明</span>
            <a href="/quan-rules.html" target="_blank" class="rules-ext-link" title="在新标签页打开">↗ 独立页面</a>
            <button class="close-btn" @click="rulesModal = false">×</button>
          </div>
          <div class="rules-iframe-wrap">
            <iframe src="/quan-rules.html" class="rules-iframe" title="量化分析规则说明"></iframe>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Stock list modal (white card style matching dashboard) -->
    <Teleport to="body">
      <div v-if="listModal.show" class="modal-overlay" @click.self="listModal.show = false">
        <div class="modal">
          <div class="modal-hdr">
            <span class="modal-title">{{ listModal.title }}</span>
            <input v-model="modalSearch" class="modal-search" placeholder="搜索..." />
            <button class="close-btn" @click="listModal.show = false">×</button>
          </div>
          <div class="modal-body">
            <div class="tbl-head modal-tbl-head">
              <span>排名</span><span>代码 / 名称</span><span>行业</span>
              <span>行业排名</span><span>PE</span><span>PEG</span>
              <span>股价 / 涨跌</span><span>百分位</span><span>评级</span><span>自选</span>
            </div>
            <div v-for="row in filteredModalStocks" :key="row.stock_code"
                 class="tbl-row modal-tbl-row" :class="labelCls(row.label)" @click="openDetail(row)" style="cursor:pointer">
              <span class="rank-num">#{{ row.rank }}</span>
              <div class="code-col">
                <span class="code-text code-text--dark">{{ row.stock_code }}</span>
                <span class="name-text name-text--dark">{{ row.stock_name || '—' }}</span>
              </div>
              <span class="industry-col industry-col--dark" :title="row.industry || ''">{{ row.industry || '—' }}</span>
              <span class="ind-rank-col">
                <span v-if="row.industry_rank" class="ind-rank-val">{{ row.industry_rank }}</span>
                <span v-if="row.industry_total" class="ind-rank-sep">/</span>
                <span v-if="row.industry_total" class="ind-rank-total">{{ row.industry_total }}</span>
                <span v-else class="ind-rank-na">—</span>
              </span>
              <span class="pe-col">
                <span v-if="row.pe != null" :class="['pe-val', peCls(row.pe)]">
                  {{ row.pe.toFixed(1) }}<span class="pe-sym">×</span>
                </span>
                <span v-else class="pe-na">—</span>
              </span>
              <span class="peg-col">
                <span v-if="row.peg != null" :class="pegCls(row.peg)">{{ row.peg.toFixed(2) }}</span>
                <span v-else class="peg-na">—</span>
              </span>
              <div class="price-col">
                <span class="price-val">{{ row.price != null ? row.price.toFixed(2) : '—' }}</span>
                <span :class="['chg-val', chgCls(row.change_pct)]">{{ fmtChg(row.change_pct) }}</span>
              </div>
              <div class="pct-col">
                <div class="pct-bar-wrap">
                  <div class="pct-bar" :class="barCls(row.percentile_score)"
                       :style="{ width: row.percentile_score + '%' }"></div>
                </div>
                <span class="pct-val pct-val--dark">{{ row.percentile_score.toFixed(1) }}</span>
              </div>
              <div class="label-col">
                <span :class="['label-tag', labelCls(row.label)]">{{ row.label }}</span>
                <span v-if="row.opportunity_tag === '成长窗口'"
                      :class="['opp-tag', row.stock_code?.startsWith('688') ? 'opp-tag--star' : '']"
                      :title="oppTagTip(row)">
                  {{ row.stock_code?.startsWith('688') ? '⚡ 科创成长' : '⚡ 成长窗口' }}
                </span>
                <span v-if="row.sector_warning" :class="['warn-tag', warnCls(row.sector_warning)]"
                      :title="warnTip(row.sector_warning)">
                  {{ row.sector_warning === '板块拥挤' ? '⚠ 拥挤' : '🔥 过热' }}
                </span>
              </div>
              <div class="action-col">
                <span v-if="props.watchlistCodes.includes(row.stock_code)" class="wl-added" title="已在自选">✓</span>
                <button v-else class="wl-add-btn"
                        :disabled="addingCodes.has(row.stock_code)"
                        :class="{ 'wl-adding': addingCodes.has(row.stock_code) }"
                        @click="handleAdd(row, $event)">
                  {{ addingCodes.has(row.stock_code) ? '…' : '+' }}
                </button>
              </div>
            </div>
            <div v-if="filteredModalStocks.length === 0" class="empty-tip empty-tip--dark">无匹配结果</div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Stock detail / buy-sell levels modal -->
    <Teleport to="body">
      <div v-if="detailModal.show" class="modal-overlay" @click.self="detailModal.show = false">
        <div class="modal detail-modal">
          <div class="modal-hdr">
            <div class="detail-hdr-info">
              <span class="detail-name">{{ detailModal.stock?.stock_name || detailModal.stock?.stock_code }}</span>
              <span class="detail-code">{{ detailModal.stock?.stock_code }}</span>
              <span v-if="detailModal.stock?.label" :class="['label-tag', labelCls(detailModal.stock.label)]">
                {{ detailModal.stock.label }}
              </span>
              <span v-if="detailModal.stock?.opportunity_tag === '成长窗口'"
                    :class="['opp-tag', detailModal.stock?.stock_code?.startsWith('688') ? 'opp-tag--star' : '']"
                    :title="oppTagTip(detailModal.stock)">
                {{ detailModal.stock?.stock_code?.startsWith('688') ? '⚡ 科创成长' : '⚡ 成长窗口' }}
              </span>
              <span v-if="detailModal.stock?.subsector"
                    class="subsector-badge">
                {{ subsectorDisplayName(detailModal.stock.subsector) }}
              </span>
              <span v-if="detailModal.stock?.sector_warning"
                    :class="['warn-tag', warnCls(detailModal.stock.sector_warning)]">
                {{ detailModal.stock.sector_warning === '板块拥挤' ? '⚠ 拥挤' : '🔥 过热' }}
              </span>
            </div>
            <button class="close-btn" @click="detailModal.show = false">×</button>
          </div>

          <div class="modal-body detail-body">
            <!-- Factor score breakdown (always shown when stock data available) -->
            <div v-if="detailModal.stock && (detailModal.stock.growth_score || detailModal.stock.quality_score || detailModal.stock.valuation_score || detailModal.stock.momentum_score)"
                 class="factor-breakdown">
              <div class="detail-sec-title">因子得分
                <span class="fb-total">综合 {{ detailModal.stock.percentile_score?.toFixed(0) }} 分</span>
                <span v-if="detailModal.stock?.subsector && themeWeightsMap[detailModal.stock.subsector]"
                      class="fb-calibrated" title="权重由IC/ICIR校准训练得出，非固定默认值">IC校准权重</span>
              </div>
              <div class="fb-bars">
                <template v-for="f in detailFactorWeights" :key="f.key">
                  <div class="fb-row">
                    <span class="fb-label" :title="f.tip">
                      {{ f.label }}
                      <span class="fb-weight">×{{ f.w }}%</span>
                    </span>
                    <div class="fb-bar-bg">
                      <div :class="['fb-bar-fill', fbCls(detailModal.stock[f.key])]"
                           :style="{ width: (detailModal.stock[f.key] || 0) + '%' }"></div>
                    </div>
                    <span :class="['fb-val', fbCls(detailModal.stock[f.key])]">
                      {{ detailModal.stock[f.key]?.toFixed(0) ?? '—' }}
                    </span>
                  </div>
                  <!-- Surprise sub-row: indented under growth (it's 10% of growth weight) -->
                  <div v-if="f.key === 'growth_score' && detailModal.stock?.surprise_score != null"
                       class="fb-subrow"
                       title="业绩超预期子项：实际增速 vs 历史趋势预测 + 业绩预告事件（预增/扭亏加分）。在成长因子内占10%权重。">
                    <span class="fb-sublabel">└ 超预期</span>
                    <div class="fb-bar-bg">
                      <div :class="['fb-bar-fill', fbCls(detailModal.stock.surprise_score)]"
                           :style="{ width: (detailModal.stock.surprise_score || 0) + '%' }"></div>
                    </div>
                    <span :class="['fb-val', 'fb-subval', fbCls(detailModal.stock.surprise_score)]">
                      {{ detailModal.stock.surprise_score?.toFixed(0) }}
                    </span>
                  </div>
                  <!-- Valuation suppression note: 科创板 high-PE structural warning -->
                  <div v-if="f.key === 'valuation_score'
                             && detailModal.stock?.valuation_score < 25
                             && detailModal.stock?.stock_code?.startsWith('688')"
                       class="fb-val-note">
                    ↑ 科创板早期成长期TTM PE偏高·已用PB/ROE前瞻PE参与估值
                  </div>
                  <!-- Valuation suppression note: non-科创板 high PE -->
                  <div v-else-if="f.key === 'valuation_score'
                                  && detailModal.stock?.valuation_score < 20
                                  && !detailModal.stock?.stock_code?.startsWith('688')"
                       class="fb-val-note">
                    ↑ PE偏高，估值分受抑·若处于困境反转期可参考动量和超预期信号
                  </div>
                </template>
              </div>
            </div>

            <!-- Loading -->
            <div v-if="detailModal.loading" class="detail-state">
              <div class="detail-spinner"></div>
              <span>正在获取技术指标（首次约5秒，已缓存1小时）…</span>
            </div>

            <!-- Error -->
            <div v-else-if="detailModal.error" class="detail-state detail-err">
              {{ detailModal.error }}
            </div>

            <template v-else-if="detailModal.levels">
              <!-- Quote strip -->
              <div class="detail-quote">
                <div class="dq-item">
                  <span class="dq-val" :class="chgCls(detailModal.levels.change_pct)">
                    {{ detailModal.levels.price?.toFixed(2) ?? '—' }}
                  </span>
                  <span class="dq-lbl">当前价</span>
                </div>
                <div class="dq-item">
                  <span class="dq-val" :class="chgCls(detailModal.levels.change_pct)">
                    {{ fmtChg(detailModal.levels.change_pct) }}
                  </span>
                  <span class="dq-lbl">涨跌幅</span>
                </div>
                <div class="dq-item" v-if="detailModal.levels.pe">
                  <span class="dq-val">{{ detailModal.levels.pe?.toFixed(1) }}x</span>
                  <span class="dq-lbl">动态PE</span>
                </div>
                <div class="dq-item" v-if="detailModal.levels.pb">
                  <span class="dq-val">{{ detailModal.levels.pb?.toFixed(2) }}x</span>
                  <span class="dq-lbl">PB</span>
                </div>
                <div class="dq-item" v-if="detailModal.levels.mktcap">
                  <span class="dq-val">{{ detailModal.levels.mktcap?.toFixed(0) }}亿</span>
                  <span class="dq-lbl">市值</span>
                </div>
                <div class="dq-item" v-if="detailModal.levels.fundamentals?.profit_yoy != null">
                  <span class="dq-val" :class="detailModal.levels.fundamentals.profit_yoy >= 0 ? 'c-up' : 'c-dn'">
                    {{ (detailModal.levels.fundamentals.profit_yoy >= 0 ? '+' : '') + detailModal.levels.fundamentals.profit_yoy?.toFixed(1) + '%' }}
                  </span>
                  <span class="dq-lbl">净利润同比</span>
                </div>
              </div>

              <!-- Sector valuation comparison -->
              <template v-if="detailModal.levels.sector_valuation?.peer_count >= 3">
                <div class="detail-sec-title">
                  板块估值对比
                  <span class="fund-period">{{ detailModal.levels.sector_valuation.industry }} · {{ detailModal.levels.sector_valuation.peer_count }} 只同业</span>
                </div>
                <div class="sector-val-row">
                  <div class="sv-item">
                    <span class="sv-val">{{ detailModal.levels.sector_valuation.stock_pe?.toFixed(1) ?? '—' }}x</span>
                    <span class="sv-lbl">本股PE</span>
                  </div>
                  <div class="sv-divider">vs</div>
                  <div class="sv-item">
                    <span class="sv-val">{{ detailModal.levels.sector_valuation.sector_median_pe?.toFixed(1) }}x</span>
                    <span class="sv-lbl">行业中位PE</span>
                  </div>
                  <div class="sv-item">
                    <span class="sv-val">{{ detailModal.levels.sector_valuation.sector_mean_pe?.toFixed(1) }}x</span>
                    <span class="sv-lbl">行业平均PE</span>
                  </div>
                  <div class="sv-verdict" :class="`sv-${detailModal.levels.sector_valuation.verdict_level}`"
                       v-if="detailModal.levels.sector_valuation.verdict">
                    <span class="sv-prem">
                      {{ detailModal.levels.sector_valuation.pe_premium_pct >= 0 ? '+' : '' }}{{ detailModal.levels.sector_valuation.pe_premium_pct }}%
                    </span>
                    <span class="sv-tag">{{ detailModal.levels.sector_valuation.verdict }}</span>
                  </div>
                </div>
              </template>

              <!-- Sentiment bar -->
              <div class="detail-sentiment" :class="`senti-${detailModal.levels.sentiment_level}`">
                <span class="senti-icon">
                  {{ detailModal.levels.sentiment_level === 'warn' ? '⚠️' :
                     detailModal.levels.sentiment_level === 'buy'  ? '✅' : '⏳' }}
                </span>
                <span class="senti-text">{{ detailModal.levels.sentiment }}</span>
                <span class="senti-sub">
                  RSI {{ detailModal.levels.rsi14 }} · {{ detailModal.levels.rsi_tag }} &nbsp;|&nbsp; ATR {{ detailModal.levels.atr14 }} 元/日
                </span>
              </div>

              <!-- MA grid -->
              <div class="detail-sec-title">
                均线位置
                <span v-if="detailModal.levels.ma?.ma60 == null" class="fund-period" title="上市时间较短，60/120日均线暂无数据">（上市较短，长期均线暂缺）</span>
              </div>
              <div class="ma-grid">
                <div v-for="(val, key) in detailModal.levels.ma" :key="key"
                     v-if="val != null" class="ma-item">
                  <div class="ma-row">
                    <span class="ma-name">{{ key.toUpperCase() }}</span>
                    <span class="ma-val">{{ val?.toFixed(2) }}</span>
                    <span :class="['ma-dev', maPct(val) >= 0 ? 'dev-above' : 'dev-below']">
                      {{ (maPct(val) >= 0 ? '+' : '') + maPct(val) }}%
                    </span>
                  </div>
                  <div class="ma-bar-bg">
                    <div class="ma-bar-fill" :class="maBarCls(maPct(val))"
                         :style="{ width: Math.min(Math.abs(maPct(val)) * 3, 100) + '%' }"></div>
                  </div>
                </div>
              </div>

              <!-- HMM 状态机 -->
              <div class="detail-sec-title">
                🎯 HMM 状态机买卖点
                <span v-if="detailModal.hmmLoading" class="fund-period">（加载中…）</span>
              </div>

              <!-- HMM 信号缺失 -->
              <div v-if="!detailModal.hmmLoading && !detailModal.hmm" class="detail-state" style="padding:8px 0;font-size:0.8em;">
                HMM 买卖点信号暂未生成（运行训练流水线后自动计算），此处按需首算可能要数秒。
              </div>

              <template v-if="detailModal.hmm">
                <!-- 信号徽章 + 概率条（统一融合评价 verdict） -->
                <div class="hmm-overview">
                  <div class="hmm-verdict" :class="`hmm-${detailModal.hmm.fused_verdict?.level || detailModal.hmm.signal}`">
                    {{ detailModal.hmm.fused_verdict?.verdict || '持币观望' }}
                    <span class="hmm-regime" v-if="detailModal.hmm.regime">
                      {{ {bull:'牛态', range:'震荡', bear:'熊态'}[detailModal.hmm.regime] || detailModal.hmm.regime }}
                    </span>
                    <span class="hmm-conf" v-if="detailModal.hmm.confidence != null">置信度 {{ detailModal.hmm.confidence }}%</span>
                  </div>
                  <!-- 双维度说明：质量(factor) × 时机(HMM) -->
                  <div class="hmm-meta" v-if="detailModal.hmm.fused_verdict">
                    <span class="meta-kv">质量 <b>{{
                      detailModal.hmm.fused_verdict.factor_label || '无评分'
                    }}<template v-if="detailModal.hmm.fused_verdict.factor_pct != null">({{ Math.round(detailModal.hmm.fused_verdict.factor_pct) }})</template></b></span>
                    <span class="meta-kv">时机 <b>{{
                      detailModal.hmm.signal === 'buy' ? '技术强' :
                      detailModal.hmm.signal === 'sell' ? '技术弱' : '技术中性'
                    }}</b></span>
                    <span v-if="detailModal.hmm.fused_verdict.conflict" class="meta-conf">⚠ 两维度背离，建议谨慎</span>
                  </div>
                  <div class="hmm-prob-bar">
                    <div class="hmm-prob-seg seg-bull" :style="{ width: ((detailModal.hmm.prob_bull||0)*100).toFixed(0)+'%' }"
                         title="牛态概率"></div>
                    <div class="hmm-prob-seg seg-neutral" :style="{ width: ((detailModal.hmm.prob_neutral||0)*100).toFixed(0)+'%' }"
                         title="震荡概率"></div>
                    <div class="hmm-prob-seg seg-bear" :style="{ width: ((detailModal.hmm.prob_bear||0)*100).toFixed(0)+'%' }"
                         title="熊态概率"></div>
                  </div>
                  <div class="hmm-prob-labels">
                    <span class="c-red">牛 {{ ((detailModal.hmm.prob_bull||0)*100).toFixed(0) }}%</span>
                    <span class="c-gray">震 {{ ((detailModal.hmm.prob_neutral||0)*100).toFixed(0) }}%</span>
                    <span class="c-green">熊 {{ ((detailModal.hmm.prob_bear||0)*100).toFixed(0) }}%</span>
                  </div>
                </div>

                <!-- 建议价位 -->
                <div class="hmm-prices" v-if="detailModal.levels?.price != null">
                  <div class="hp-item hp-buy">
                    <span class="hp-lbl">建议买点</span>
                    <span class="hp-val">{{ detailModal.hmm.buy_price?.toFixed(2) }}</span>
                  </div>
                  <div class="hp-item hp-target">
                    <span class="hp-lbl">目标价</span>
                    <span class="hp-val">{{ detailModal.hmm.target_price?.toFixed(2) }}</span>
                  </div>
                  <div class="hp-item hp-stop">
                    <span class="hp-lbl">移动止损</span>
                    <span class="hp-val">{{ detailModal.hmm.stop_price?.toFixed(2) }}</span>
                  </div>
                  <div class="hp-item hp-now">
                    <span class="hp-lbl">现价</span>
                    <span class="hp-val">{{ detailModal.levels.price?.toFixed(2) }}</span>
                  </div>
                </div>

                <!-- 双轴叠加图 -->
                <div class="hmm-chart-wrap" v-if="detailModal.hmmHistory?.length">
                  <canvas ref="hmmChartCanvasRef"></canvas>
                </div>
                <div class="hmm-chart-legend">
                  <span><i class="dot dot-red"></i>牛态</span>
                  <span><i class="dot dot-gray"></i>震荡</span>
                  <span><i class="dot dot-green"></i>熊态</span>
                  <span class="fund-period">色带=状态 · 蓝线=收盘 · 虚线=牛/熊概率</span>
                </div>

                <!-- reason -->
                <div class="hmm-reason" v-if="detailModal.hmm.reason">{{ detailModal.hmm.reason }}</div>
              </template>

              <!-- Buy zones -->
              <div class="detail-sec-title">买入区间参考</div>
              <div v-if="!detailModal.levels.buy_zones?.length" class="detail-state" style="padding:8px 0;font-size:0.8em;">数据不足，无法计算买入区间</div>
              <div class="zones-list">
                <div v-for="z in detailModal.levels.buy_zones" :key="z.tier"
                     class="zone-card" :class="`zone-t${z.tier}`">
                  <div class="zone-hdr">
                    <span class="zone-num">{{ ['①','②','③'][z.tier-1] }}</span>
                    <span class="zone-label">{{ z.label }}</span>
                    <span class="zone-range">{{ z.low?.toFixed(2) }} ~ {{ z.high?.toFixed(2) }}</span>
                  </div>
                  <div class="zone-detail">{{ z.basis }} · <em>{{ z.note }}</em></div>
                </div>
              </div>

              <!-- Targets & Stop in 2 cols -->
              <div class="ts-row">
                <div class="ts-col">
                  <div class="detail-sec-title">目标价</div>
                  <div v-for="t in detailModal.levels.targets" :key="t.tier" class="ts-item target-item">
                    <span class="ts-num">{{ ['①','②'][t.tier-1] }}</span>
                    <span class="ts-price target-price">{{ t.price?.toFixed(2) }}</span>
                    <span class="ts-basis">{{ t.basis }}</span>
                  </div>
                </div>
                <div class="ts-col">
                  <div class="detail-sec-title">止损线</div>
                  <div v-for="s in detailModal.levels.stop_loss" :key="s.label" class="ts-item stop-item">
                    <span class="ts-num stop-dot">·</span>
                    <span class="ts-price stop-price">{{ s.price?.toFixed(2) }}</span>
                    <span class="ts-basis">{{ s.basis }}</span>
                  </div>
                </div>
              </div>

              <!-- Fundamentals -->
              <template v-if="detailModal.levels.fundamentals && Object.keys(detailModal.levels.fundamentals).length > 1">
                <div class="detail-sec-title">
                  基本面
                  <span v-if="detailModal.levels.fundamentals.report_date" class="fund-period">
                    {{ detailModal.levels.fundamentals.report_date }}
                  </span>
                </div>
                <div class="fund-grid">
                  <div class="fund-item" v-if="detailModal.levels.fundamentals.profit_yoy != null">
                    <span class="fund-val" :class="detailModal.levels.fundamentals.profit_yoy >= 0 ? 'c-up' : 'c-dn'">
                      {{ (detailModal.levels.fundamentals.profit_yoy >= 0 ? '+' : '') + detailModal.levels.fundamentals.profit_yoy?.toFixed(1) + '%' }}
                    </span>
                    <span class="fund-lbl">净利润同比</span>
                  </div>
                  <div class="fund-item" v-if="detailModal.levels.fundamentals.revenue_yoy != null">
                    <span class="fund-val" :class="detailModal.levels.fundamentals.revenue_yoy >= 0 ? 'c-up' : 'c-dn'">
                      {{ (detailModal.levels.fundamentals.revenue_yoy >= 0 ? '+' : '') + detailModal.levels.fundamentals.revenue_yoy?.toFixed(1) + '%' }}
                    </span>
                    <span class="fund-lbl">营收同比</span>
                  </div>
                  <div class="fund-item" v-if="detailModal.levels.fundamentals.roe != null">
                    <span class="fund-val">{{ detailModal.levels.fundamentals.roe?.toFixed(2) + '%' }}</span>
                    <span class="fund-lbl">ROE</span>
                  </div>
                  <div class="fund-item" v-if="detailModal.levels.fundamentals.gross_margin != null">
                    <span class="fund-val">{{ detailModal.levels.fundamentals.gross_margin?.toFixed(1) + '%' }}</span>
                    <span class="fund-lbl">毛利率</span>
                  </div>
                  <div class="fund-item" v-if="detailModal.levels.fundamentals.cash_profit_ratio != null">
                    <span class="fund-val" :class="detailModal.levels.fundamentals.cash_profit_ratio >= 0 ? '' : 'c-dn'">
                      {{ detailModal.levels.fundamentals.cash_profit_ratio?.toFixed(1) + '%' }}
                    </span>
                    <span class="fund-lbl">TTM现金利润率</span>
                  </div>
                </div>
              </template>

              <div class="detail-disclaimer">以上建议基于量化模型计算，不构成投资建议，仅供参考。</div>
            </template>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import {
  Chart, LineController, LineElement, PointElement,
  LinearScale, CategoryScale, Tooltip, Filler,
} from 'chart.js'
import { fetchQuanScores, fetchQuanStockLevels, fetchQuanThemeScores,
         fetchHmmSignal, fetchHmmSignalHistory,
         triggerPipeline, fetchPipelineStatus, fetchPipelineLog, fetchPoolStats,
         triggerPrecomputeTech, fetchPrecomputeTechStatus,
         refreshQuanStockInfo } from '../api/index.js'

// chart.js 全局注册
Chart.register(LineController, LineElement, PointElement, LinearScale, CategoryScale, Tooltip, Filler)

// ── HMM 状态色带插件：按 regime 在表体背景画彩色分段条 ──
const stateBandPlugin = {
  id: 'hmmStateBands',
  afterDatasetsDraw(chart, _args, opts) {
    const segs = opts?.segments || []
    if (!segs.length) return
    const { ctx, chartArea, scales } = chart
    const x = scales.x
    const yTop = chartArea.top
    const yBottom = chartArea.bottom
    const h = yBottom - yTop
    const colors = { bull: 'rgba(239,68,68,0.13)', neutral: 'rgba(107,114,128,0.10)', bear: 'rgba(34,197,94,0.13)' }
    for (const seg of segs) {
      const x0 = x.getPixelForValue(seg.from)
      const x1 = x.getPixelForValue(seg.to)
      if (x0 == null || x1 == null) continue
      ctx.save()
      ctx.fillStyle = colors[seg.regime] || 'rgba(100,116,139,0.08)'
      ctx.fillRect(x0, yTop, Math.max(x1 - x0, 0), h)
      ctx.restore()
    }
  },
}

let hmmChart = null

const props = defineProps({
  watchlistCodes:  { type: Array, default: () => [] },
  watchlistStocks: { type: Array, default: () => [] },
})

const emit = defineEmits(['add-to-watchlist'])

const addingCodes = ref(new Set())

async function handleAdd(row, event) {
  event.stopPropagation()
  if (addingCodes.value.has(row.stock_code)) return
  addingCodes.value = new Set([...addingCodes.value, row.stock_code])
  try {
    emit('add-to-watchlist', { code: row.stock_code, name: row.stock_name || row.stock_code })
  } finally {
    setTimeout(() => {
      addingCodes.value = new Set([...addingCodes.value].filter(c => c !== row.stock_code))
    }, 1500)
  }
}

const PAGE_SIZE_OPTIONS = [20, 50]
const pageSize = ref(20)

const tradeDate      = ref(null)
const allScores      = ref([])
const star50Scores   = ref([])
const themeScores    = ref([])      // all theme_3chain scores
const subsectorList  = ref([])      // [{key, name, chain, chain_key, n_stocks, weights}]
const selectedSubsector = ref(null) // null = all sub-sectors
const loading        = ref(false)
const fillInfoLoading = ref(false)
const searchQuery    = ref('')
const currentPage    = ref(0)
const activeUniverse = ref('csi300')
const modalSearch    = ref('')
const listModal      = ref({ show: false, title: '', stocks: [] })
const rulesModal     = ref(false)
const detailModal    = ref({ show: false, stock: null, levels: null, loading: false, error: null })

// Pipeline control
const pipelineModal   = ref(false)
const pipelineDate    = ref(new Date().toISOString().slice(0, 10))
const pipelineState   = ref({ status: 'idle', pid: null, started: null, ended: null, date: null, tail: '' })
const pipelineLog     = ref('')
const poolStats       = ref({ total: 0, by_chain: [], by_source: [] })

// Precompute tech levels
const precomputeState = ref({ status: 'idle', started: null, ended: null, total: 0, done: 0, failed: 0 })

const watchMap = computed(() => {
  const m = {}
  for (const s of props.watchlistStocks) {
    if (s.stock_code && s.data) m[s.stock_code] = s.data
  }
  return m
})

function enrich(rows) {
  return rows.map((r, i) => {
    const live = watchMap.value[r.stock_code]
    return {
      ...r,
      rank:       r.rank ?? i + 1,
      stock_name: r.stock_name || live?.stock_name || '',
      industry:   r.industry || '',
      price:      r.price      ?? live?.price      ?? null,
      change_pct: r.change_pct ?? live?.change_pct ?? null,
    }
  })
}

const hasData = computed(() =>
  allScores.value.length > 0 || themeScores.value.length > 0
)

// RAW source for the active universe — NOT enriched, so heavy enrich() does not
// run over the full (up to ~2000-row) array on every reactive recompute.
// enrich() is applied later only to the ~20-50 rows actually rendered.
const activeScoresRaw = computed(() => {
  if (activeUniverse.value === 'theme') {
    return selectedSubsector.value
      ? themeScores.value.filter(r => r.subsector === selectedSubsector.value)
      : themeScores.value
  }
  return activeUniverse.value === 'star50' ? star50Scores.value : allScores.value
})

const filteredActiveScores = computed(() => {
  let rows = activeScoresRaw.value
  const q = searchQuery.value.trim().toLowerCase()
  if (q) {
    rows = rows.filter(r =>
      r.stock_code.includes(q) || (r.stock_name || '').toLowerCase().includes(q)
    )
  }
  return rows
})

const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredActiveScores.value.length / pageSize.value))
)
// Enrich ONLY the current page slice (cheap: 20-50 rows instead of thousands)
const pagedScores = computed(() => {
  const start = currentPage.value * pageSize.value
  return enrich(filteredActiveScores.value.slice(start, start + pageSize.value))
})

const activeStats = computed(() => {
  const src = activeScoresRaw.value
  return {
    total:     src.length,
    strongBuy: src.filter(r => r.percentile_score >= 90).length,
    buy:       src.filter(r => r.percentile_score >= 75 && r.percentile_score < 90).length,
    neutral:   src.filter(r => r.percentile_score >= 50 && r.percentile_score < 75).length,
    avoid:     src.filter(r => r.percentile_score < 50).length,
  }
})

const universeTabs = computed(() => [
  { key: 'csi300', label: '沪深300', count: allScores.value.length },
  { key: 'star50', label: '科创50',  count: star50Scores.value.length },
  { key: 'theme',  label: '主题链',  count: themeScores.value.length },
])

// Sub-sector chips ordered tech → space → bio
const orderedSubsectors = computed(() => {
  const order = ['tech', 'space', 'bio', 'other']
  return [...subsectorList.value].sort((a, b) =>
    order.indexOf(a.chain_key) - order.indexOf(b.chain_key)
  )
})

// Grouped by chain for the dropdown optgroups and picker modal
const ssecByChain = computed(() => {
  // 从 API 返回的 subsectors 数据动态推导链标签，不硬编码
  const chainLabels = {}
  for (const ss of subsectorList.value) {
    if (ss.chain && ss.chain_key && !chainLabels[ss.chain_key]) {
      chainLabels[ss.chain_key] = ss.chain
    }
  }
  const chains = [
    { key: 'tech',  label: chainLabels['tech']  || '科技链' },
    { key: 'space', label: chainLabels['space'] || '航天军工' },
    { key: 'bio',   label: chainLabels['bio']   || '生物医药' },
    { key: 'other', label: '其他' },
  ]
  return chains
    .map(c => ({ ...c, items: orderedSubsectors.value.filter(s => s.chain_key === c.key) }))
    .filter(c => c.items.length > 0)
})

// Per-subsector weights map for detail modal
const themeWeightsMap = computed(() => {
  const m = {}
  for (const ss of subsectorList.value) {
    if (ss.weights && Object.keys(ss.weights).length > 0) m[ss.key] = ss.weights
  }
  return m
})

const DEFAULT_FACTOR_WEIGHTS = [
  { key: 'growth_score',    label: '成长', w: 35, tip: '利润/营收YoY增速 + 加速度 + Capex周期 + 业绩超预期（含10%超预期权重）' },
  { key: 'quality_score',   label: '质量', w: 22, tip: 'ROE / 毛利率 / 现金利润率' },
  { key: 'valuation_score', label: '估值', w: 20, tip: 'PEG + 行业相对PE；PE>150且营收增长时用PB/ROE前瞻PE替代TTM PE；科创板早期成长期TTM PE结构性偏高' },
  { key: 'momentum_score',  label: '动量', w: 13, tip: 'Alpha158多周期趋势+量价确认' },
  { key: 'sentiment_score', label: '情绪', w: 10, tip: '换手率异动（成交量/MA20）× 60% + 成交额截面排名 × 40%' },
]

const detailFactorWeights = computed(() => {
  const stock = detailModal.value.stock
  const ss = stock?.subsector
  const w = ss ? themeWeightsMap.value[ss] : null
  if (!w) return DEFAULT_FACTOR_WEIGHTS
  const total = Object.values(w).reduce((a, b) => a + b, 0)
  return [
    { key: 'growth_score',    label: '成长', w: Math.round((w.growth    ?? 0) / total * 100), tip: DEFAULT_FACTOR_WEIGHTS[0].tip },
    { key: 'quality_score',   label: '质量', w: Math.round((w.quality   ?? 0) / total * 100), tip: DEFAULT_FACTOR_WEIGHTS[1].tip },
    { key: 'valuation_score', label: '估值', w: Math.round((w.valuation ?? 0) / total * 100), tip: DEFAULT_FACTOR_WEIGHTS[2].tip },
    { key: 'momentum_score',  label: '动量', w: Math.round((w.momentum  ?? 0) / total * 100), tip: DEFAULT_FACTOR_WEIGHTS[3].tip },
    { key: 'sentiment_score', label: '情绪', w: Math.round((w.sentiment ?? 0) / total * 100), tip: DEFAULT_FACTOR_WEIGHTS[4].tip },
  ]
})

function subsectorDisplayName(key) {
  return subsectorList.value.find(s => s.key === key)?.name || key
}

function subsectorTooltip(row) {
  if (!row.subsectors_all?.length) return ''
  const names = row.subsectors_all.map(k => subsectorDisplayName(k))
  return '归属板块：' + names.join('、')
}

function onSsecSelect(val) {
  selectedSubsector.value = val === '__all__' ? null : val
  currentPage.value = 0
  searchQuery.value = ''
}

const filteredModalStocks = computed(() => {
  const q = modalSearch.value.trim().toLowerCase()
  if (!q) return listModal.value.stocks
  return listModal.value.stocks.filter(r =>
    r.stock_code.includes(q) || (r.stock_name || '').toLowerCase().includes(q)
  )
})

function onPageSizeChange(val) {
  pageSize.value = parseInt(val, 10) || 20
  currentPage.value = 0   // reset to first page so the view stays consistent
}

function showStockList(kind) {
  const src = activeScoresRaw.value
  modalSearch.value = ''
  let stocks, title
  if (kind === 'all')     { stocks = src; title = '全部覆盖股票' }
  else if (kind === 'strong') { stocks = src.filter(r => r.percentile_score >= 90); title = '强烈推荐 (≥90)' }
  else if (kind === 'buy')    { stocks = src.filter(r => r.percentile_score >= 75 && r.percentile_score < 90); title = '推荐 (75–90)' }
  else if (kind === 'neutral'){ stocks = src.filter(r => r.percentile_score >= 50 && r.percentile_score < 75); title = '中性 (50–75)' }
  else                        { stocks = src.filter(r => r.percentile_score < 50); title = '回避 (<50)' }
  // enrich once here (modal is user-triggered, on-demand)
  listModal.value = { show: true, title, stocks: enrich(stocks) }
}

function labelCls(label) {
  if (label === '强烈推荐') return 'lbl-strong'
  if (label === '推荐')     return 'lbl-buy'
  if (label === '中性')     return 'lbl-neutral'
  return 'lbl-avoid'
}
function barCls(pct) {
  if (pct >= 90) return 'bar-strong'
  if (pct >= 75) return 'bar-buy'
  if (pct >= 50) return 'bar-neutral'
  return 'bar-avoid'
}
function warnCls(w)  { return w === '板块拥挤' ? 'warn-crowded' : 'warn-hot' }
function warnTip(w)  {
  if (w === '板块拥挤') return '该股3月涨幅远超行业均值（>3×），且行业整体已过热，追高风险高'
  if (w === '板块过热') return '所属行业3月平均涨幅>50%或趋势强度过高，板块整体处于过热区间'
  return ''
}
function chgCls(v) { return v == null ? '' : v >= 0 ? 'c-up' : 'c-dn' }
function fmtChg(v) {
  if (v == null) return '—'
  return (v >= 0 ? '+' : '') + v.toFixed(2) + '%'
}
function pegCls(v) {
  if (v == null) return 'peg-na'
  if (v <= 1) return 'peg-low'
  if (v <= 2) return 'peg-mid'
  return 'peg-high'
}
function peCls(v) {
  if (v == null) return ''
  return v > 0 ? 'pe-pos' : 'pe-neg'
}

// ── Detail modal helpers ────────────────────────────────────────────────────
function fbCls(v) {
  if (v == null) return ''
  if (v >= 75) return 'fb-high'
  if (v >= 50) return 'fb-mid'
  return 'fb-low'
}
function maPct(val) {
  const price = detailModal.value.levels?.price
  if (!price || !val) return 0
  return Math.round((price - val) / val * 1000) / 10   // 1 decimal
}
function maBarCls(pct) {
  if (pct > 20) return 'bar-far-above'
  if (pct > 5)  return 'bar-above'
  if (pct > -5) return 'bar-near'
  return 'bar-below'
}

async function openDetail(row) {
  detailModal.value = { show: true, stock: row, levels: null, loading: true, error: null,
                        hmm: null, hmmHistory: null, hmmLoading: false }
  try {
    const res = await fetchQuanStockLevels(row.stock_code)
    if (res.data?.error) {
      detailModal.value.error = res.data.error
    } else {
      detailModal.value.levels = res.data
    }
  } catch (err) {
    const isTimeout = err?.code === 'ECONNABORTED' || err?.message?.includes('timeout')
    detailModal.value.error = isTimeout
      ? '技术指标获取超时，请稍候重试'
      : '获取数据失败，请检查网络后重试'
  } finally {
    detailModal.value.loading = false
  }

  // HMM 信号（并行拉取，独立于 levels 失败）
  loadHmmDetail(row.stock_code)
}

async function loadHmmDetail(code) {
  detailModal.value.hmm = null
  detailModal.value.hmmHistory = null
  detailModal.value.hmmLoading = true
  try {
    const [sig, hist] = await Promise.all([
      fetchHmmSignal(code),
      fetchHmmSignalHistory(code, 20).catch(() => ({ data: { history: [] } })),
    ])
    detailModal.value.hmm = sig.data
    const hh = hist.data?.history
    if (Array.isArray(hh) && hh.length) {
      detailModal.value.hmmHistory = hh
      await nextTick()
      renderHmmChart()
    }
  } catch {
    // HMM 数据可能尚未生成 —— 保持占位
  } finally {
    detailModal.value.hmmLoading = false
  }
}

const hmmChartCanvasRef = ref(null)

function destroyHmmChart() {
  if (hmmChart) {
    hmmChart.destroy()
    hmmChart = null
  }
}

function renderHmmChart() {
  const canvas = hmmChartCanvasRef.value
  const hist = detailModal.value?.hmmHistory
  if (!canvas || !hist || !hist.length) return
  destroyHmmChart()

  const isDark = () => document.documentElement.classList.contains('dark')
  const gridColor  = () => isDark() ? '#334155' : '#f3f4f6'
  const labelColor = () => isDark() ? '#94a3b8' : '#9ca3af'

  const labels = hist.map(h => {
    const d = String(h.trade_date).slice(5)  // MM-DD
    return d
  })
  const closes = hist.map(h => h.close ?? null)
  const bull = hist.map(h => Math.round((h.prob_bull ?? 0) * 100))
  const bear = hist.map(h => Math.round((h.prob_bear ?? 0) * 100))

  // 连续 regime 分段
  const segments = []
  let cur = null
  for (let i = 0; i < hist.length; i++) {
    const rg = hist[i].regime || 'range'
    if (!cur || cur.regime !== rg) {
      cur = { regime: rg, from: i, to: i }
      segments.push(cur)
    } else {
      cur.to = i
    }
  }

  hmmChart = new Chart(canvas, {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: '收盘价',
          data: closes,
          borderColor: '#2563eb',
          backgroundColor: 'rgba(37,99,235,0.08)',
          borderWidth: 2,
          pointRadius: 0,
          pointHitRadius: 8,
          tension: 0.25,
          fill: true,
          yAxisID: 'y',
          spanGaps: true,
          order: 1,
        },
        {
          label: 'P_牛%',
          data: bull,
          borderColor: '#ef4444',
          backgroundColor: 'rgba(239,68,68,0.06)',
          borderWidth: 1.5,
          borderDash: [5, 4],
          pointRadius: 0,
          tension: 0.3,
          fill: false,
          yAxisID: 'y1',
          order: 2,
        },
        {
          label: 'P_熊%',
          data: bear,
          borderColor: '#22c55e',
          backgroundColor: 'rgba(34,197,94,0.06)',
          borderWidth: 1.5,
          borderDash: [5, 4],
          pointRadius: 0,
          tension: 0.3,
          fill: false,
          yAxisID: 'y1',
          order: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          position: 'top',
          labels: {
            color: labelColor(),
            font: { size: 10 },
            boxWidth: 16,
            padding: 10,
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const v = ctx.raw
              if (ctx.dataset.label === '收盘价') return `收盘: ${v ?? '--'}`
              return `${ctx.dataset.label}: ${v}%`
            },
          },
        },
        hmmStateBands: { segments },
      },
    },
    plugins: [stateBandPlugin],
    scales: {
      x: {
        ticks: { color: labelColor(), font: { size: 9 }, maxRotation: 30 },
        grid: { color: gridColor() },
      },
      y: {
        position: 'left',
        ticks: { color: labelColor(), font: { size: 9 } },
        grid: { color: gridColor() },
        title: { display: true, text: '价格', color: labelColor(), font: { size: 9 } },
      },
      y1: {
        position: 'right',
        min: 0, max: 100,
        ticks: { color: labelColor(), font: { size: 9 }, callback: v => v + '%' },
        grid: { drawOnChartArea: false },
        title: { display: true, text: '牛/熊概率', color: labelColor(), font: { size: 9 } },
      },
    },
  })
}

watch(() => detailModal.value.show, (v) => {
  if (!v) destroyHmmChart()
})
onUnmounted(destroyHmmChart)

async function load() {
  loading.value = true
  try {
    const [res, resStar, resTheme] = await Promise.all([
      fetchQuanScores({ model: 'factor', min_percentile: 0 }),
      fetchQuanScores({ model: 'factor_star50', min_percentile: 0 }),
      fetchQuanThemeScores(),
    ])
    tradeDate.value     = res.data.trade_date
    allScores.value     = (res.data.scores     || []).map((r, i) => ({ ...r, rank: i + 1 }))
    star50Scores.value  = (resStar.data.scores  || []).map((r, i) => ({ ...r, rank: i + 1 }))
    themeScores.value   = resTheme.data.scores   || []
    subsectorList.value = resTheme.data.subsectors || []
  } catch {
    allScores.value = []
  } finally {
    loading.value = false
  }
}

async function fillStockInfo() {
  fillInfoLoading.value = true
  try {
    const res = await refreshQuanStockInfo()
    const d = res.data
    alert(`补全完成：共 ${d.candidates} 只，更新 ${d.updated} 只（名称 ${d.names_resolved}，行业 ${d.industries_resolved}）[${d.mode}]`)
    load()  // reload scores to show updated names/industries
  } catch (e) {
    alert('补全失败：' + (e?.response?.data?.detail || e.message))
  } finally {
    fillInfoLoading.value = false
  }
}

const pipelineRunning = computed(() =>
  pipelineState.value.status === 'running' || pipelineState.value.status === 'pending'
)

const pipelineStatusCls = computed(() => ({
  'pipe-running': pipelineState.value.status === 'running',
  'pipe-success': pipelineState.value.status === 'success',
  'pipe-error':   pipelineState.value.status === 'error',
}))

async function runPipeline() {
  try {
    const res = await triggerPipeline(pipelineDate.value)
    pipelineState.value = res.data.state || pipelineState.value
    startPipelinePolling()
  } catch (e) {
    console.error('Pipeline trigger failed', e)
  }
}

let _pipelinePoll = null
function startPipelinePolling() {
  if (_pipelinePoll) clearInterval(_pipelinePoll)
  _pipelinePoll = setInterval(async () => {
    await refreshPipelineStatus()
    const st = pipelineState.value.status
    if (st === 'running' || st === 'pending') {
      refreshPipelineLog()   // keep log live while running
    } else {
      clearInterval(_pipelinePoll)
      _pipelinePoll = null
      await refreshPipelineLog()
      load()  // refresh scores when done
    }
  }, 5000)
}

async function refreshPipelineStatus() {
  try {
    const res = await fetchPipelineStatus()
    pipelineState.value = res.data
  } catch {}
}

function fmtEta(secs) {
  if (secs == null || secs < 0) return '—'
  if (secs < 60) return `${Math.round(secs)} 秒`
  const m = Math.floor(secs / 60)
  const s = Math.round(secs % 60)
  return s > 0 ? `${m} 分 ${s} 秒` : `${m} 分`
}

function statusLabel(s) {
  return { idle: '未运行', success: '已完成', error: '执行出错' }[s] || s
}

async function refreshPipelineLog() {
  try {
    const res = await fetchPipelineLog(80)
    pipelineLog.value = res.data.log || ''
  } catch {}
}

async function loadPoolStats() {
  try {
    const res = await fetchPoolStats()
    poolStats.value = res.data
  } catch {}
}

async function runPrecomputeTech() {
  try {
    const res = await triggerPrecomputeTech(pipelineDate.value)
    precomputeState.value = res.data.state || precomputeState.value
    const poll = setInterval(async () => {
      try {
        const s = await fetchPrecomputeTechStatus()
        precomputeState.value = s.data
        if (s.data.status !== 'running') clearInterval(poll)
      } catch { clearInterval(poll) }
    }, 4000)
  } catch (e) {
    console.error('Precompute trigger failed', e)
  }
}

async function refreshPrecomputeStatus() {
  try {
    const res = await fetchPrecomputeTechStatus()
    precomputeState.value = res.data
  } catch {}
}

onMounted(async () => {
  load()
  await refreshPipelineStatus()
  // If a pipeline is already running (e.g. page was reloaded), resume polling
  const st = pipelineState.value.status
  if (st === 'running' || st === 'pending') startPipelinePolling()
  loadPoolStats()
  refreshPrecomputeStatus()
})

onUnmounted(() => {
  if (_pipelinePoll) { clearInterval(_pipelinePoll); _pipelinePoll = null }
})

function oppTagTip(row) {
  if (row?.stock_code?.startsWith('688')) {
    return '科创板成长窗口：TTM PE偏高属早期成长期结构性特征，系统已用PB/ROE前瞻PE参与估值评分。超预期+动量信号显著，关注后续季度营收兑现。（科创板专项宽松标准：综合分<68、超预期>55、营收增速>5%）'
  }
  return '成长动能强但估值偏高：超预期信号+营收加速。综合评分受高估值拖累，但成长催化因子显著，关注后续季度业绩兑现情况。'
}
</script>

<style scoped>
.quan-wrap {
  display: flex; flex-direction: column; gap: 16px;
  padding: 0 0 28px; color: #1f2937;
}

/* ── Header ── */
.quan-hdr {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 18px 12px;
  border-bottom: 1px solid #e5e7eb;
  background: #fff;
}
.quan-hdr-l { display: flex; align-items: center; gap: 10px; }
.quan-title  { font-size: 0.92em; font-weight: 800; color: #111827; letter-spacing: .4px; }
.clickable-title {
  cursor: pointer; border-bottom: 1px dashed #a5b4fc;
  transition: color 0.15s;
}
.clickable-title:hover { color: #4f46e5; }
.model-badge {
  font-size: 0.67em; background: #eff6ff; color: #2563eb;
  border: 1px solid #bfdbfe; border-radius: 6px; padding: 2px 8px; font-weight: 700;
}
.date-badge {
  font-size: 0.7em; color: #6b7280;
  background: #f3f4f6; border-radius: 6px; padding: 2px 8px;
}
.quan-hdr-r { display: flex; align-items: center; gap: 8px; }
.no-data-hint { font-size: 0.72em; color: #9ca3af; }
.search-input {
  background: #fff; border: 1px solid #d1d5db;
  border-radius: 7px; color: #374151; font-size: 0.78em;
  padding: 5px 12px; width: 160px; outline: none; transition: border-color 0.15s;
}
.search-input::placeholder { color: #9ca3af; }
.search-input:focus { border-color: #6366f1; }
.refresh-btn {
  background: #f3f4f6; border: 1px solid #d1d5db;
  color: #374151; border-radius: 7px; padding: 4px 12px; cursor: pointer;
  font-size: 15px; transition: background 0.15s;
}
.refresh-btn:hover { background: #e5e7eb; }
.refresh-btn.spinning { animation: spin 0.7s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.loading-tip { text-align: center; color: #9ca3af; font-size: 0.82em; padding: 48px; }

/* ── Pipeline button ── */
.pipeline-btn {
  background: #f3f4f6; border: 1px solid #d1d5db;
  color: #374151; border-radius: 7px; padding: 4px 12px; cursor: pointer;
  font-size: 0.76em; font-weight: 600; transition: background 0.15s;
}
.pipeline-btn:hover { background: #e5e7eb; }
.pipeline-btn.pipe-running { background: #fef9c3; border-color: #fde047; color: #854d0e; }
.pipeline-btn.pipe-success { background: #f0fdf4; border-color: #86efac; color: #166534; }
.pipeline-btn.pipe-error   { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }

/* ── Pipeline modal ── */
.pipeline-modal { max-width: 700px; width: 95vw; }
.pipeline-body  { display: flex; flex-direction: column; gap: 16px; padding: 18px; }
.pipe-section   { display: flex; flex-direction: column; gap: 8px; }
.pipe-sec-title {
  font-size: 0.78em; font-weight: 700; color: #374151;
  display: flex; align-items: center; gap: 8px;
}
.pipe-stats { display: flex; flex-wrap: wrap; gap: 10px; }
.pipe-stat  { font-size: 0.75em; color: #6b7280; }
.pipe-stat strong { color: #111827; }
.pipe-empty { font-size: 0.72em; color: #9ca3af; }
.pipe-desc  { font-size: 0.70em; color: #6b7280; margin-bottom: 8px; }
.pipe-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.pipe-date-input {
  border: 1px solid #d1d5db; border-radius: 7px;
  font-size: 0.78em; padding: 5px 10px; outline: none; color: #374151;
}
.pipe-date-input:focus { border-color: #6366f1; }
.pipe-expand-lbl { font-size: 0.74em; color: #374151; display: flex; align-items: center; gap: 5px; cursor: pointer; }
.pipe-run-btn {
  background: #4f46e5; border: none; border-radius: 7px;
  color: #fff; font-size: 0.78em; font-weight: 700;
  padding: 6px 18px; cursor: pointer; transition: background 0.15s;
}
.pipe-run-btn:hover:not(:disabled) { background: #4338ca; }
.pipe-run-btn:disabled { background: #a5b4fc; cursor: not-allowed; }
.pipe-status-badge {
  font-size: 0.65em; border-radius: 4px; padding: 1px 8px; font-weight: 700;
}
.pipe-st-idle    { background: #f3f4f6; color: #6b7280; }
.pipe-st-pending { background: #fef9c3; color: #854d0e; }
.pipe-st-running { background: #dbeafe; color: #1d4ed8; }
.pipe-st-success { background: #dcfce7; color: #166534; }
.pipe-st-error   { background: #fee2e2; color: #991b1b; }
.pipe-meta       { font-size: 0.70em; color: #9ca3af; }

/* Progress bar + ETA */
.pipe-progress-wrap { margin: 8px 0 4px; }
.pipe-progress-head {
  display: flex; justify-content: space-between; align-items: baseline;
  font-size: 0.72em; margin-bottom: 5px; gap: 8px;
}
.pipe-step-label { font-weight: 600; color: #374151; }
.pipe-eta { color: #6b7280; white-space: nowrap; font-weight: 600; }
.pipe-eta-time { color: #9ca3af; font-weight: 400; }
.pipe-progress-bar {
  height: 8px; background: #e5e7eb; border-radius: 5px; overflow: hidden;
}
.pipe-progress-fill {
  height: 100%; border-radius: 5px;
  background: linear-gradient(90deg, #3b82f6, #60a5fa);
  transition: width 0.5s ease;
}

.pipe-refresh-btn {
  background: none; border: none; cursor: pointer;
  font-size: 1em; color: #9ca3af; padding: 0 4px;
}
.pipe-refresh-btn:hover { color: #6b7280; }
.pipe-log-section { flex: 1; }
.pipe-log {
  background: #111827; border-radius: 8px; color: #e5e7eb;
  font-family: monospace; font-size: 0.70em; line-height: 1.5;
  max-height: 300px; overflow-y: auto; padding: 12px 16px;
  white-space: pre-wrap; word-break: break-all;
}

/* ── Subsector selector bar (theme tab) ── */
.ssec-bar {
  display: flex; align-items: center; gap: 8px;
  padding: 0 18px; flex-wrap: wrap;
}
.ssec-select-wrap {
  position: relative; display: flex; align-items: center;
}
.ssec-select-arrow {
  position: absolute; right: 10px; top: 50%;
  transform: translateY(-50%); pointer-events: none;
  font-size: 0.72em; color: #6b7280;
}
.ssec-select {
  appearance: none; -webkit-appearance: none;
  background: #fff; border: 1px solid #d1d5db;
  border-radius: 8px; color: #374151; font-size: 0.78em;
  padding: 5px 30px 5px 12px; cursor: pointer;
  outline: none; min-width: 200px;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.ssec-select:focus { border-color: #6366f1; box-shadow: 0 0 0 2px #e0e7ff; }
.ssec-active-badge {
  display: flex; align-items: center; gap: 4px;
  font-size: 0.74em; font-weight: 600; color: #059669;
  background: #ecfdf5; border: 1px solid #a7f3d0;
  border-radius: 16px; padding: 3px 10px;
}
.ssec-clear-btn {
  background: none; border: none; cursor: pointer;
  font-size: 1.1em; color: #6b7280; padding: 0; line-height: 1;
}
.ssec-clear-btn:hover { color: #374151; }

.fill-info-btn {
  margin-left: auto; font-size: 0.72em; padding: 3px 9px;
  border: 1px solid #d1d5db; border-radius: 5px; background: #f9fafb;
  color: #374151; cursor: pointer; white-space: nowrap;
}
.fill-info-btn:hover:not(:disabled) { background: #f3f4f6; border-color: #9ca3af; }
.fill-info-btn:disabled { opacity: 0.6; cursor: not-allowed; }

.subsector-tag {
  display: inline-block; margin-top: 2px;
  font-size: 0.65em; color: #059669;
  background: #ecfdf5; border: 1px solid #a7f3d0;
  border-radius: 4px; padding: 1px 5px; white-space: nowrap;
  position: relative; cursor: default;
}
.subsector-tag.has-multi {
  border-color: #6ee7b7; cursor: help;
  border-bottom: 1px dashed #059669;
}
.subsector-tag[data-tip]:hover::after {
  content: attr(data-tip);
  position: absolute; bottom: calc(100% + 6px); left: 50%; transform: translateX(-50%);
  background: #1f2937; color: #f9fafb;
  padding: 6px 10px; border-radius: 6px;
  font-size: 0.72em; white-space: nowrap;
  font-weight: 400; z-index: 100;
  box-shadow: 0 2px 8px rgba(0,0,0,0.2);
  pointer-events: none;
}
.subsector-tag[data-tip]:hover::before {
  content: '';
  position: absolute; bottom: calc(100% + 2px); left: 50%; transform: translateX(-50%);
  border: 5px solid transparent; border-top-color: #1f2937;
  z-index: 100; pointer-events: none;
}

.subsector-badge {
  font-size: 0.68em; color: #059669;
  background: #ecfdf5; border: 1px solid #a7f3d0;
  border-radius: 5px; padding: 2px 8px; font-weight: 600;
}

.fb-calibrated {
  font-size: 0.65em; color: #7c3aed;
  background: #ede9fe; border: 1px solid #c4b5fd;
  border-radius: 4px; padding: 1px 6px; margin-left: 6px; font-weight: 600;
}

/* ── Universe tabs ── */
.universe-tabs {
  display: flex; gap: 6px; padding: 0 18px;
}
.utab {
  background: #f9fafb; border: 1px solid #e5e7eb;
  border-radius: 8px; color: #374151; font-size: 0.78em; font-weight: 600;
  padding: 6px 16px; cursor: pointer; display: flex; align-items: center; gap: 6px;
  transition: all 0.15s;
}
.utab:hover { background: #f3f4f6; }
.utab.active {
  background: #eff6ff; border-color: #bfdbfe; color: #2563eb;
}
.utab-cnt {
  font-size: 0.85em; background: #e5e7eb;
  border-radius: 10px; padding: 1px 7px; color: #6b7280;
}
.utab.active .utab-cnt { background: #dbeafe; color: #1d4ed8; }

/* ── Stats ── */
.stats-row { display: flex; gap: 10px; padding: 0 18px; flex-wrap: wrap; }
.stat-card {
  flex: 1; min-width: 72px; text-align: center;
  background: #fff; border: 1px solid #e5e7eb;
  border-radius: 12px; padding: 12px 8px;
  cursor: pointer; transition: background 0.15s, transform 0.1s, box-shadow 0.15s;
}
.stat-card:hover { background: #f9fafb; transform: translateY(-1px); box-shadow: 0 2px 8px rgba(0,0,0,.06); }
.stat-val       { font-size: 1.6em; font-weight: 800; line-height: 1; margin-bottom: 4px; }
.stat-val.c-dark  { color: #111827; }
.stat-val.c-green { color: #16a34a; }
.stat-val.c-lime  { color: #65a30d; }
.stat-val.c-sky   { color: #0284c7; }
.stat-val.c-red   { color: #dc2626; }
.stat-lbl         { font-size: 0.61em; color: #6b7280; }

/* ── Section ── */
.section { padding: 0 18px; }
.section-hdr { display: flex; align-items: baseline; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
.section-title { font-size: 0.83em; font-weight: 700; color: #374151; }
.section-sub   { font-size: 0.67em; color: #9ca3af; }
.page-nav { display: flex; align-items: center; gap: 6px; margin-left: auto; }
.page-size-sel {
  font-size: 0.7em; color: #374151; background: #fff;
  border: 1px solid #e5e7eb; border-radius: 6px; padding: 3px 6px;
  cursor: pointer; outline: none; margin-right: 2px;
}
.page-size-sel:focus { border-color: #6366f1; }
.page-btn {
  background: #f3f4f6; border: 1px solid #e5e7eb;
  color: #374151; border-radius: 6px; padding: 2px 8px; cursor: pointer; font-size: 0.85em;
}
.page-btn:hover:not(:disabled) { background: #e5e7eb; }
.page-btn:disabled { opacity: 0.35; cursor: default; }
.page-info { font-size: 0.7em; color: #9ca3af; }
.empty-tip { text-align: center; color: #9ca3af; font-size: 0.8em; padding: 24px; }

/* ── Table ── */
.tbl-head {
  display: grid;
  grid-template-columns: 44px 160px 100px 80px 70px 75px 100px 1fr 120px 52px;
  font-size: 0.63em; color: #6b7280;
  padding: 3px 10px 5px; font-weight: 600; letter-spacing: .3px;
  border-bottom: 1px solid #e5e7eb; margin-bottom: 4px;
}
.tbl-row {
  display: grid;
  grid-template-columns: 44px 160px 100px 80px 70px 75px 100px 1fr 120px 52px;
  align-items: center;
  padding: 7px 10px; border-radius: 8px;
  background: #f9fafb;
  border-left: 3px solid transparent;
  margin-bottom: 3px; transition: background 0.12s;
}
.tbl-row:hover { background: #f3f4f6; }
.tbl-row.lbl-strong { border-left-color: #16a34a; background: #f0fdf4; }
.tbl-row.lbl-buy    { border-left-color: #65a30d; background: #f7fee7; }
.tbl-row.lbl-neutral{ border-left-color: #2563eb; background: #eff6ff; }
.tbl-row.lbl-avoid  { border-left-color: #dc2626; background: #fef2f2; }
.tbl-row.lbl-strong:hover { background: #dcfce7; }
.tbl-row.lbl-buy:hover    { background: #ecfccb; }
.tbl-row.lbl-neutral:hover{ background: #dbeafe; }
.tbl-row.lbl-avoid:hover  { background: #fee2e2; }

.rank-num    { font-size: 0.75em; color: #9ca3af; font-weight: 700; }
.code-col    { display: flex; flex-direction: column; gap: 2px; overflow: hidden; }
.code-text   { font-size: 0.8em; font-weight: 700; color: #111827; font-family: monospace; }
.name-text   { font-size: 0.68em; color: #374151; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.industry-col {
  font-size: 0.68em; color: #6b7280;
  display: flex; flex-direction: column; gap: 2px;
  overflow: hidden; cursor: default;
}
.industry-col > span:first-child {
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.ind-rank-col {
  font-size: 0.75em; display: flex; align-items: center; gap: 2px;
}
.ind-rank-val   { font-weight: 700; color: #111827; }
.ind-rank-sep   { color: #9ca3af; font-size: 0.85em; }
.ind-rank-total { color: #9ca3af; }
.ind-rank-na    { color: #d1d5db; }
.pe-col {
  font-size: 0.78em; font-weight: 600; font-family: monospace;
}
.pe-pos        { color: #374151; }
.pe-neg        { color: #dc2626; }
.pe-sym        { color: #9ca3af; font-weight: 400; }
.pe-na          { color: #d1d5db; font-weight: 400; }
.peg-col   { font-size: 0.72em; font-family: monospace; font-weight: 700; }
.peg-low   { color: #16a34a; }   /* PEG ≤ 1 — attractive */
.peg-mid   { color: #ca8a04; }   /* 1 < PEG ≤ 2 — fair */
.peg-high  { color: #dc2626; }   /* PEG > 2 — expensive */
.peg-na    { color: #d1d5db; font-weight: 400; }
.price-col   { display: flex; flex-direction: column; gap: 2px; }
.price-val   { font-size: 0.82em; font-weight: 600; color: #111827; }
.chg-val     { font-size: 0.72em; font-weight: 700; }
.c-up        { color: #dc2626; }
.c-dn        { color: #16a34a; }
.pct-col     { display: flex; align-items: center; gap: 7px; }
.pct-bar-wrap{ flex: 1; height: 7px; background: #e5e7eb; border-radius: 4px; overflow: hidden; min-width: 40px; }
.pct-bar     { height: 100%; border-radius: 4px; transition: width 0.4s ease; }
.pct-val     { font-size: 0.77em; color: #111827; min-width: 36px; text-align: right; font-weight: 700; }
.bar-strong  { background: linear-gradient(90deg, #16a34a, #4ade80); }
.bar-buy     { background: linear-gradient(90deg, #65a30d, #a3e635); }
.bar-neutral { background: linear-gradient(90deg, #2563eb, #60a5fa); }
.bar-avoid   { background: linear-gradient(90deg, #dc2626, #f87171); }
.label-col   { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; }
.label-tag {
  font-size: 0.71em; font-weight: 700; border-radius: 6px; padding: 2px 8px; white-space: nowrap;
}
.label-tag.lbl-strong { background: #dcfce7; color: #15803d; border: 1px solid #86efac; }
.label-tag.lbl-buy    { background: #d9f99d; color: #3f6212; border: 1px solid #bef264; }
.label-tag.lbl-neutral{ background: #dbeafe; color: #1d4ed8; border: 1px solid #93c5fd; }
.label-tag.lbl-avoid  { background: #fee2e2; color: #dc2626; border: 1px solid #fca5a5; }

/* ── Warning badges ── */
.warn-tag {
  font-size: 0.65em; font-weight: 700; border-radius: 5px;
  padding: 1px 6px; white-space: nowrap; cursor: default;
}
.warn-tag.warn-hot     { background: #fef3c7; color: #b45309; border: 1px solid #fcd34d; }
.warn-tag.warn-crowded { background: #ffedd5; color: #c2410c; border: 1px solid #fdba74; }

/* ── Rules modal ── */
.rules-modal {
  max-width: 860px; width: 100%; max-height: 90vh;
}
.rules-iframe-wrap {
  flex: 1; overflow: hidden;
}
.rules-iframe {
  width: 100%; height: 100%; min-height: 520px;
  border: none; display: block;
}
.rules-ext-link {
  font-size: 0.75em; color: #4f46e5; text-decoration: none;
  padding: 3px 10px; border: 1px solid #c7d2fe; border-radius: 6px;
  background: #eff6ff; white-space: nowrap; transition: background 0.15s;
}
.rules-ext-link:hover { background: #e0e7ff; }

/* ── Modal (white card) ── */
.modal-overlay {
  position: fixed; inset: 0;
  background: rgba(0,0,0,.45);
  display: flex; align-items: center; justify-content: center;
  z-index: 600; padding: 16px;
}
.modal {
  background: #fff; border-radius: 14px;
  width: 100%; max-width: 720px; max-height: 88vh;
  display: flex; flex-direction: column;
  box-shadow: 0 20px 60px rgba(0,0,0,.2); overflow: hidden;
}
.modal-hdr {
  display: flex; align-items: center; gap: 12px;
  padding: 16px 20px; border-bottom: 1px solid #e5e7eb; flex-shrink: 0;
}
.modal-title { font-size: 16px; font-weight: 800; color: #111827; flex: 1; }
.modal-search {
  border: 1px solid #d1d5db; border-radius: 8px; font-size: 13px;
  padding: 5px 10px; color: #374151; outline: none; width: 150px;
}
.modal-search:focus { border-color: #6366f1; }
.close-btn {
  background: none; border: none; font-size: 22px; color: #9ca3af;
  cursor: pointer; width: 32px; height: 32px;
  display: flex; align-items: center; justify-content: center;
  border-radius: 6px; flex-shrink: 0;
}
.close-btn:hover { background: #f3f4f6; color: #374151; }
.modal-body { overflow-y: auto; padding: 12px 16px 20px; }

/* Modal table */
.modal-tbl-head {
  grid-template-columns: 44px 160px 100px 80px 70px 75px 90px 1fr 120px 52px;
  color: #6b7280; border-bottom-color: #e5e7eb;
}
.modal-tbl-row {
  grid-template-columns: 44px 160px 100px 80px 70px 75px 90px 1fr 120px 52px;
  background: #f9fafb;
}
.modal-tbl-row:hover { background: #f3f4f6; }

.action-col {
  display: flex;
  align-items: center;
  justify-content: center;
}
.wl-added {
  font-size: 13px;
  font-weight: 700;
  color: #16a34a;
  line-height: 1;
}
.wl-add-btn {
  width: 26px;
  height: 22px;
  border: 1px solid #d1d5db;
  border-radius: 4px;
  background: #f9fafb;
  color: #4b5563;
  font-size: 15px;
  line-height: 1;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background 0.15s, border-color 0.15s;
}
.wl-add-btn:hover:not(:disabled) {
  background: #eff6ff;
  border-color: #3b82f6;
  color: #2563eb;
}
.wl-add-btn:disabled,
.wl-add-btn.wl-adding {
  opacity: 0.5;
  cursor: default;
}

.modal-tbl-row.lbl-strong { border-left-color: #16a34a; background: #f0fdf4; }
.modal-tbl-row.lbl-buy    { border-left-color: #65a30d; background: #f7fee7; }
.modal-tbl-row.lbl-neutral{ border-left-color: #2563eb; background: #eff6ff; }
.modal-tbl-row.lbl-avoid  { border-left-color: #dc2626; background: #fef2f2; }
.modal-tbl-row.lbl-strong:hover { background: #dcfce7; }
.modal-tbl-row.lbl-buy:hover    { background: #ecfccb; }
.modal-tbl-row.lbl-neutral:hover{ background: #dbeafe; }
.modal-tbl-row.lbl-avoid:hover  { background: #fee2e2; }

/* these modifier classes are now redundant (same values as base), kept for compat */
.code-text--dark    { color: #111827; }
.name-text--dark    { color: #374151; }
.industry-col--dark { color: #6b7280; }
.pct-val--dark      { color: #111827; }
.empty-tip--dark    { color: #9ca3af; }

.modal-tbl-row .rank-num    { color: #9ca3af; }
.modal-tbl-row .pct-bar-wrap { background: #e5e7eb; }

@media (max-width: 640px) {
  /* Condensed 4-col layout: rank | code+name | score | label */
  .tbl-head, .tbl-row { grid-template-columns: 32px 1fr 48px 82px; }
  .tbl-head span:nth-child(3),
  .tbl-head span:nth-child(4) { display: none; }
  .modal-tbl-head, .modal-tbl-row { grid-template-columns: 32px 1fr 48px 82px; }
  .modal-tbl-head span:nth-child(3),
  .modal-tbl-head span:nth-child(4) { display: none; }
  .industry-col { display: none; }
  .price-col    { display: none; }
  .pct-bar-wrap { display: none; }
  .pct-val      { min-width: unset; font-size: 0.72em; }
  /* Stats */
  .stats-row { gap: 6px; }
  .stat-card { min-width: 60px; padding: 10px 4px; }
  .stat-val  { font-size: 1.3em; }
  /* Header controls */
  .quan-hdr   { flex-wrap: wrap; gap: 6px; padding: 10px 14px; }
  .quan-hdr-l { flex-wrap: wrap; }
  .search-input { width: 110px; }
  .warn-tag { font-size: 0.60em; padding: 1px 4px; }
}

/* ── Detail modal ─────────────────────────────────────────────────────── */
.detail-modal {
  max-width: 580px;
}
.detail-hdr-info {
  display: flex; align-items: center; gap: 8px; flex: 1; flex-wrap: wrap;
}
.detail-name {
  font-size: 1em; font-weight: 800; color: #111827;
}
.detail-code {
  font-size: 0.75em; font-family: monospace; color: #6b7280;
  background: #f3f4f6; border-radius: 5px; padding: 1px 7px;
}
.detail-body { display: flex; flex-direction: column; gap: 14px; }

/* Loading/error */
.detail-state {
  display: flex; align-items: center; gap: 10px; justify-content: center;
  padding: 32px 0; color: #6b7280; font-size: 0.85em;
}
.detail-err { color: #dc2626; }
.detail-spinner {
  width: 18px; height: 18px; border: 2px solid #e5e7eb;
  border-top-color: #6366f1; border-radius: 50%;
  animation: spin 0.7s linear infinite; flex-shrink: 0;
}

/* Quote strip */
.detail-quote {
  display: flex; gap: 6px; flex-wrap: wrap;
  background: #f9fafb; border: 1px solid #e5e7eb;
  border-radius: 10px; padding: 10px 14px;
}
.dq-item {
  display: flex; flex-direction: column; align-items: center;
  min-width: 64px; flex: 1;
}
.dq-val { font-size: 1.05em; font-weight: 800; color: #111827; }
.dq-lbl { font-size: 0.6em; color: #9ca3af; margin-top: 2px; }

/* Sentiment bar */
.detail-sentiment {
  display: flex; align-items: center; gap: 10px;
  border-radius: 10px; padding: 10px 14px; flex-wrap: wrap;
}
.senti-warn { background: #fef3c7; border: 1px solid #fcd34d; }
.senti-buy  { background: #dcfce7; border: 1px solid #86efac; }
.senti-neutral { background: #eff6ff; border: 1px solid #bfdbfe; }
.senti-icon { font-size: 1.1em; }
.senti-text { font-size: 0.9em; font-weight: 800; color: #111827; }
.senti-sub  { font-size: 0.72em; color: #6b7280; margin-left: auto; }

/* Section titles */
/* ── Factor breakdown ── */
.factor-breakdown {
  background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 8px;
  padding: 12px 14px; display: flex; flex-direction: column; gap: 8px;
}
.fb-total { font-size: 0.85em; font-weight: 600; color: #4f46e5; text-transform: none; letter-spacing: 0; }
.fb-bars  { display: flex; flex-direction: column; gap: 6px; }
.fb-row   { display: grid; grid-template-columns: 72px 1fr 36px; align-items: center; gap: 8px; }
.fb-label { font-size: 0.75em; font-weight: 600; color: #374151; white-space: nowrap; }
.fb-weight  { font-size: 0.82em; font-weight: 400; color: #9ca3af; margin-left: 2px; }
.fb-sub-tag { font-size: 0.72em; font-weight: 400; color: #a78bfa; margin-left: 3px; background: #f5f3ff; padding: 1px 4px; border-radius: 3px; }
.fb-subrow   { display: grid; grid-template-columns: 72px 1fr 36px; align-items: center; gap: 8px; margin-top: -2px; }
.fb-sublabel { font-size: 0.68em; font-weight: 500; color: #a78bfa; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; padding-left: 8px; }
.fb-subval   { font-size: 0.68em; }
.opp-tag    { font-size: 0.72em; font-weight: 600; color: #d97706; background: #fef3c7; border: 1px solid #fcd34d; padding: 1px 5px; border-radius: 4px; margin-left: 4px; cursor: default; white-space: nowrap; }
.opp-tag--star { color: #0e7490; background: #ecfeff; border-color: #67e8f9; }
.fb-val-note { font-size: 0.63em; color: #9ca3af; padding-left: 8px; margin-top: -2px; }
.fb-bar-bg { height: 8px; background: #e5e7eb; border-radius: 4px; overflow: hidden; }
.fb-bar-fill { height: 100%; border-radius: 4px; transition: width 0.4s ease; background: linear-gradient(90deg,#22c55e,#4ade80); }
.fb-bar-fill.fb-high { background: linear-gradient(90deg,#22c55e,#4ade80); }
.fb-bar-fill.fb-mid  { background: linear-gradient(90deg,#f59e0b,#fbbf24); }
.fb-bar-fill.fb-low  { background: linear-gradient(90deg,#ef4444,#f87171); }
.fb-val { font-size: 0.75em; font-weight: 700; text-align: right; }
.fb-val.fb-high { color: #16a34a; }
.fb-val.fb-mid  { color: #d97706; }
.fb-val.fb-low  { color: #dc2626; }

.detail-sec-title {
  font-size: 0.72em; font-weight: 700; color: #374151;
  letter-spacing: .4px; text-transform: uppercase;
  display: flex; align-items: center; gap: 8px;
}
.fund-period {
  font-size: 0.9em; font-weight: 400; color: #9ca3af;
  text-transform: none; letter-spacing: 0;
}

/* MA grid */
.ma-grid {
  display: grid; grid-template-columns: 1fr 1fr; gap: 8px;
}
.ma-item { display: flex; flex-direction: column; gap: 4px; }
.ma-row  { display: flex; align-items: baseline; gap: 6px; }
.ma-name { font-size: 0.72em; font-weight: 700; color: #374151; min-width: 42px; }
.ma-val  { font-size: 0.85em; font-weight: 600; color: #111827; }
.ma-dev  { font-size: 0.72em; font-weight: 700; margin-left: auto; }
.dev-above { color: #dc2626; }
.dev-below { color: #16a34a; }
.ma-bar-bg { height: 5px; background: #e5e7eb; border-radius: 3px; overflow: hidden; }
.ma-bar-fill { height: 100%; border-radius: 3px; transition: width 0.4s ease; }
.bar-far-above { background: #dc2626; }
.bar-above     { background: #f97316; }
.bar-near      { background: #22c55e; }
.bar-below     { background: #3b82f6; }

/* Buy zones */
.zones-list { display: flex; flex-direction: column; gap: 6px; }
.zone-card {
  border-radius: 9px; padding: 9px 12px;
  border-left: 3px solid transparent;
}
.zone-t1 { background: #fefce8; border-left-color: #eab308; }
.zone-t2 { background: #eff6ff; border-left-color: #3b82f6; }
.zone-t3 { background: #f0fdf4; border-left-color: #16a34a; }
.zone-hdr { display: flex; align-items: center; gap: 8px; margin-bottom: 3px; }
.zone-num { font-size: 1em; }
.zone-label { font-size: 0.8em; font-weight: 700; color: #374151; flex: 1; }
.zone-range { font-size: 0.88em; font-weight: 800; color: #111827; font-family: monospace; }
.zone-detail { font-size: 0.7em; color: #6b7280; }
.zone-detail em { font-style: normal; color: #374151; font-weight: 600; }

/* ── HMM 状态机 ─────────────────────────────────────────────── */
.hmm-overview {
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}
.hmm-verdict {
  display: inline-flex; align-items: center; gap: 8px;
  font-size: 1em; font-weight: 800;
  padding: 3px 12px; border-radius: 20px;
}
.hmm-strong_buy,
.hmm-buy  { background: #fee2e2; color: #dc2626; }
.hmm-sell { background: #dcfce7; color: #15803d; }
.hmm-hold,
.hmm-hold_strong { background: #dbeafe; color: #1d4ed8; }
.hmm-watch,
.hmm-wait { background: #fef3c7; color: #b45309; }
.hmm-meta {
  display: flex; align-items: center; gap: 14px;
  font-size: 0.72em; color: #6b7280; margin-top: 8px;
}
.hmm-meta b { color: #374151; }
.meta-conf { color: #dc2626; font-weight: 700; }
.hmm-regime {
  font-size: 0.72em; font-weight: 600; color: #6b7280;
  background: #fff; border: 1px solid #e2e8f0;
  padding: 1px 8px; border-radius: 12px;
}
.hmm-prob-bar {
  display: flex; height: 12px; border-radius: 8px; overflow: hidden; margin-top: 10px;
}
.hmm-prob-seg { height: 100%; min-width: 0; }
.seg-bull    { background: #ef4444; }
.seg-neutral { background: #9ca3af; }
.seg-bear    { background: #22c55e; }
.hmm-prob-labels {
  display: flex; align-items: center; gap: 14px;
  font-size: 0.72em; margin-top: 4px; color: #6b7280;
}
.hmm-conf { margin-left: auto; font-weight: 700; color: #374151; }
.c-red { color: #dc2626; }
.c-gray { color: #6b7280; }
.c-green { color: #16a34a; }

.hmm-prices {
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 12px 0;
}
.hp-item {
  border-radius: 8px; padding: 6px 10px; text-align: center;
  background: #fff; border: 1px solid #e5e7eb;
}
.hp-lbl { display: block; font-size: 0.65em; color: #6b7280; }
.hp-val { display: block; font-size: 0.92em; font-weight: 800; font-family: monospace; }
.hp-buy .hp-val    { color: #dc2626; }
.hp-target .hp-val { color: #16a34a; }
.hp-stop .hp-val   { color: #f59e0b; }
.hp-now .hp-val    { color: #374151; }

.hmm-chart-wrap {
  position: relative; height: 200px; margin: 10px 0 2px;
  border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden;
}
.hmm-chart-legend {
  display: flex; gap: 12px; font-size: 0.68em; color: #6b7280;
  margin-top: 4px;
}
.dot { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 3px; }
.dot-red { background: #ef4444; }
.dot-gray { background: #9ca3af; }
.dot-green { background: #22c55e; }

.hmm-reason {
  font-size: 0.74em; color: #374151; line-height: 1.55;
  background: #eff6ff; border-left: 3px solid #3b82f6;
  padding: 7px 10px; border-radius: 6px; margin-top: 8px;
}

/* Targets & Stop */
.ts-row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.ts-col { display: flex; flex-direction: column; gap: 6px; }
.ts-item { display: flex; align-items: baseline; gap: 6px; }
.ts-num  { font-size: 0.95em; flex-shrink: 0; }
.ts-price {
  font-size: 0.95em; font-weight: 800; font-family: monospace; flex-shrink: 0;
}
.ts-basis { font-size: 0.67em; color: #6b7280; }
.target-price { color: #16a34a; }
.stop-price   { color: #dc2626; }
.stop-dot { color: #dc2626; font-weight: 900; }

/* Fundamentals */
.fund-grid {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px;
}
.fund-item { display: flex; flex-direction: column; align-items: center; gap: 2px; }
.fund-val  { font-size: 0.95em; font-weight: 800; color: #111827; }
.fund-lbl  { font-size: 0.62em; color: #9ca3af; }

/* Disclaimer */
.detail-disclaimer {
  font-size: 0.63em; color: #9ca3af; border-top: 1px solid #f3f4f6;
  padding-top: 10px; text-align: center;
}

/* ── Sector valuation comparison ── */
.sector-val-row {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  background: #f9fafb; border: 1px solid #e5e7eb;
  border-radius: 10px; padding: 10px 14px; margin-bottom: 4px;
}
.sv-item { display: flex; flex-direction: column; align-items: center; min-width: 64px; }
.sv-val  { font-size: 1.05em; font-weight: 800; color: #111827; font-family: 'SF Mono', monospace; }
.sv-lbl  { font-size: 0.66em; color: #6b7280; margin-top: 1px; }
.sv-divider { font-size: 0.78em; color: #9ca3af; font-weight: 600; padding: 0 2px; }
.sv-verdict {
  display: flex; flex-direction: column; align-items: center;
  margin-left: auto; padding: 5px 12px; border-radius: 8px;
}
.sv-prem {
  font-size: 0.88em; font-weight: 800; font-family: 'SF Mono', monospace;
}
.sv-tag  { font-size: 0.66em; font-weight: 700; margin-top: 1px; }

.sv-cheap     { background: #dcfce7; color: #16a34a; }
.sv-fair      { background: #f0fdf4; color: #15803d; }
.sv-pricey    { background: #fff7ed; color: #c2410c; }
.sv-expensive { background: #fee2e2; color: #dc2626; }

/* ── 移动端：所有弹窗改为底部弹出 (bottom sheet) ── */
@media (max-width: 640px) {
  .modal-overlay { padding: 0; align-items: flex-end; }
  .modal {
    max-width: 100vw !important; width: 100%;
    border-radius: 16px 16px 0 0; max-height: 92dvh;
  }
  .detail-modal { border-radius: 20px 20px 0 0; max-height: 96dvh; }
  .rules-modal  { border-radius: 0; max-height: 100dvh; max-width: 100vw; }
  .fund-grid { grid-template-columns: repeat(2, 1fr); }
  .sector-val-row { gap: 6px; padding: 8px 10px; }
  .sv-verdict { margin-left: 0; }
}
</style>
