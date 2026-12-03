<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>
    <!-- 航次核对工作台：按原航次号归集，核对号可恢复、同号刷新、签实后结航 -->
    <div v-if="meta.key === 'research_voyage'" class="voyage-check-panel" data-testid="voyage-check-panel">
      <h3 class="dash-title">航次核对 · 同轮材料一致归集</h3>
      <div class="vc-controls">
        <label class="vc-field">
          <span>原航次号</span>
          <input v-model="voyageNumber" data-testid="vc-voyage-no" placeholder="如 voy_5" @keyup.enter="openLatest" />
        </label>
        <button class="btn primary" data-testid="vc-open-latest" type="button" :disabled="vcLoading" @click="openLatest">
          重新打开核对结果
        </button>
        <button class="btn" data-testid="vc-issue-full" type="button" :disabled="vcLoading" @click="issueFull">
          发起整轮核对
        </button>
        <label class="vc-field">
          <span>续办人/船长</span>
          <input v-model="operator" data-testid="vc-operator" placeholder="船长" />
        </label>
      </div>
      <div class="vc-controls">
        <label class="vc-field vc-check-no-field">
          <span>原核对号恢复</span>
          <input v-model="checkNoInput" data-testid="vc-check-no" placeholder="如 HD-20261203-0001" @keyup.enter="recoverByNo" />
        </label>
        <button class="btn" data-testid="vc-recover" type="button" :disabled="vcLoading" @click="recoverByNo">
          用原核对号恢复
        </button>
        <label class="vc-field">
          <span>断包演练阶段</span>
          <select v-model="stageInput" data-testid="vc-stage">
            <option value="">整轮一次归集</option>
            <option value="plankton">读完浮游后中断</option>
            <option value="benthos">读完底栖后中断</option>
            <option value="sediment">读完沉积物后中断</option>
          </select>
        </label>
        <button class="btn ghost" data-testid="vc-issue-staged" type="button" :disabled="vcLoading" @click="issueStaged">
          发出并模拟回包中断
        </button>
      </div>
      <p v-if="vcError" class="error-text vc-error" data-testid="vc-error" role="alert">{{ vcError }}</p>
      <div v-if="vcRecover" class="vc-result" data-testid="vc-result">
        <div class="vc-result-head">
          <strong data-testid="vc-check-no">{{ vcRecover.check.check_no }}</strong>
          <span class="vc-status-tag" :class="vcRecover.verdict.can_close ? 'vc-ok' : 'vc-hold'">
            {{ vcRecover.check.status }}
          </span>
          <span class="vc-close-badge" :class="vcRecover.verdict.can_close ? 'vc-ok' : 'vc-hold'" data-testid="vc-can-close">
            {{ vcRecover.verdict.can_close ? '可凭整份材料结航' : '暂不能结航 · 需核对/续办' }}
          </span>
        </div>
        <div class="vc-counts" data-testid="vc-counts">
          <span v-for="cat in vcRecover.live.categories" :key="cat.key" class="vc-count-chip">
            {{ cat.label }}：<strong>{{ cat.count }}</strong> 条
            <em v-if="cat.handler">（经办人 {{ cat.handler }}）</em>
          </span>
          <span class="vc-count-chip vc-total">总量：<strong>{{ vcRecover.live.total_surveys }}</strong></span>
        </div>
        <ul class="vc-reasons" data-testid="vc-reasons">
          <li v-for="(reason, idx) in vcRecover.verdict.reasons" :key="idx">{{ reason }}</li>
        </ul>
        <div v-if="vcDriftText" class="vc-drift" data-testid="vc-drift">{{ vcDriftText }}</div>
        <p class="vc-owner" data-testid="vc-owner">
          续办：<strong>{{ vcRecover.verdict.continuation_owner.role }}</strong>
          （{{ vcRecover.verdict.continuation_owner.owner }}）
        </p>
        <div class="vc-actions">
          <button class="btn" data-testid="vc-refresh" type="button" :disabled="vcLoading" @click="refreshSameNo">
            用原核对号刷新归集
          </button>
          <button class="btn primary" data-testid="vc-sign" type="button" :disabled="vcLoading" @click="signCurrent">
            签实整份材料
          </button>
          <span class="vc-hint">签实后在下方航次表对原航次点击「完成航次」；未签实或关联已变更时，航次会留在「待补」，可继续补办。</span>
        </div>
      </div>
    </div>
    <!-- 跨模块数据看板: 仅特定模块展示 -->
    <div v-if="meta.key === 'station_register'" class="dashboard-panel">
      <h3 class="dash-title">海洋监测数据看板</h3>
      <div class="cross-chain-grid">
        <article class="chain-card" v-for="(chain, idx) in stationChains" :key="idx">
          <strong class="chain-label">{{ chain.label }}</strong>
          <span class="chain-value">{{ chain.value }}</span>
          <span class="chain-detail">{{ chain.detail }}</span>
        </article>
      </div>
    </div>
    <!-- 赤潮预警面板 -->
    <div v-if="meta.key === 'red_tide_alert'" class="redtide-panel">
      <h3 class="dash-title">赤潮预警实时状态</h3>
      <div class="redtide-header-bar">
        <div class="risk-badge" :class="redTideRisk">
          <span>总体风险: <strong>{{ redTideRisk === 'high' ? '高' : redTideRisk === 'medium' ? '中' : '低' }}</strong></span>
        </div>
        <span>活跃预警: <strong>{{ redTideData?.active_count ?? 0 }}</strong> / 总数: <strong>{{ redTideData?.total_alerts ?? 0 }}</strong></span>
      </div>
      <div v-if="redTideData?.risk_areas?.length" class="redtide-list">
        <article v-for="(area, idx) in redTideData.risk_areas" :key="idx" class="redtide-card" :class="area.severity === '严重' ? 'severe' : 'warning'">
          <div class="rt-area">
            <strong>{{ area.area }}</strong>
            <span class="rt-severity">{{ area.severity }}</span>
          </div>
          <span>藻种: {{ area.species }} | 密度: {{ area.density }}</span>
          <span>面积: {{ area.area_km2 }} | 持续: {{ area.days }}天</span>
          <span>水质记录: {{ area.quality_records }} | 营养盐: {{ area.nutrient_records }}</span>
        </article>
      </div>
    </div>
    <!-- 站点地图面板 -->
    <div v-if="meta.key === 'station_register'" class="station-map-panel">
      <h3 class="dash-title">监测站点分布地图</h3>
      <div class="station-map-grid">
        <article v-for="station in stationMapData?.stations" :key="station.station_id" class="station-card" :class="station.status === '运行中' ? 'active' : station.status === '已建站' ? 'built' : 'pending'">
          <div class="station-card-head">
            <strong>{{ station.station_name }}</strong>
            <span class="station-status-tag">{{ station.status }}</span>
          </div>
          <span class="station-coords">{{ station.coords || '未设置坐标' }}</span>
          <span>{{ station.sea_area }} | {{ station.station_type }}</span>
          <div class="station-data-grid">
            <span>水质: {{ station.water_quality }}</span>
            <span>营养盐: {{ station.nutrient }}</span>
            <span>海流: {{ station.current }}</span>
            <span>海气: {{ station.meteo }}</span>
            <span>设备: {{ station.equipment }}</span>
            <span>浮游: {{ station.plankton }}</span>
            <span>底栖: {{ station.benthos }}</span>
            <span>沉积: {{ station.sediment }}</span>
          </div>
          <span class="data-complete">数据完备度: {{ station.data_completeness }}</span>
          <span v-if="station.red_tide_risk" class="red-tide-warn">赤潮风险</span>
        </article>
      </div>
    </div>
    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>
    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>
    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form><div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块链接</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="cross-links-cell"><span class="cross-link-tag" v-for="(link, lk) in extractCrossLinks(row)" :key="String(lk)">{{ link }}</span></td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { useWorkbench } from '@/composables/useWorkbench'
import { useVoyageCheck } from '@/composables/useVoyageCheck'

const props = defineProps<{ moduleKey: string }>()

const {
  meta,
  rows,
  total,
  errorMessage,
  filters,
  filterFields,
  showCreate,
  creating,
  createValues,
  stationMapData,
  redTideData,
  redTideRisk,
  stats,
  stationChains,
  statusSummary,
  extractCrossLinks,
  resetFilters,
  exportRows,
  openCreate,
  submitCreate,
  runAction,
  reload,
} = useWorkbench(props.moduleKey)

const {
  voyageNumber,
  checkNoInput,
  stageInput,
  operator,
  loading: vcLoading,
  actionError: vcError,
  recover: vcRecover,
  openLatest,
  recoverByNo,
  issueFull,
  issueStaged,
  refreshSameNo,
  signCurrent,
} = useVoyageCheck()

const vcDriftText = computed(() => {
  const verdict = vcRecover.value?.verdict
  if (!verdict) return ''
  const parts: string[] = []
  for (const change of verdict.drift.added) {
    parts.push(`新增${change.category_label}记录#${change.record_id}`)
  }
  for (const change of verdict.drift.removed) {
    parts.push(`移出${change.category_label}记录#${change.record_id}`)
  }
  for (const change of verdict.drift.changed) {
    parts.push(`${change.category_label}记录#${change.record_id}归属更正`)
  }
  return parts.length ? `关联变更明细：${parts.join('；')}` : ''
})
</script>

<style scoped>
.dashboard-panel,
.redtide-panel,
.station-map-panel {
  background: linear-gradient(135deg, #e8f4fd 0%, #f0f8ff 100%);
  border: 1px solid #bdd7ee;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.dash-title {
  margin: 0 0 12px;
  font-size: 15px;
  color: #1a5276;
  border-bottom: 2px solid #3498db;
  padding-bottom: 6px;
}
.cross-chain-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 10px;
}
.chain-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px 12px;
  border-left: 3px solid #3498db;
}
.chain-label {
  font-size: 13px;
  color: #555;
}
.chain-value {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: #1a5276;
  margin: 4px 0;
}
.chain-detail {
  font-size: 11px;
  color: #888;
}
.redtide-header-bar {
  display: flex;
  gap: 16px;
  margin-bottom: 10px;
  align-items: center;
}
.risk-badge {
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 13px;
}
.risk-badge.high { background: #fde8e8; color: #c0392b; border: 1px solid #e74c3c; }
.risk-badge.medium { background: #fef5e7; color: #e67e22; border: 1px solid #f39c12; }
.risk-badge.low { background: #e8f8f0; color: #27ae60; border: 1px solid #2ecc71; }
.redtide-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px;
}
.redtide-card {
  background: #fff;
  border-radius: 5px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.redtide-card.severe { border-left: 3px solid #e74c3c; }
.redtide-card.warning { border-left: 3px solid #f39c12; }
.rt-area { display: flex; justify-content: space-between; }
.rt-severity { font-size: 11px; padding: 1px 6px; border-radius: 3px; }
.severe .rt-severity { background: #fde8e8; color: #c0392b; }
.warning .rt-severity { background: #fef5e7; color: #e67e22; }
.station-map-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.station-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.station-card.active { border-left: 3px solid #27ae60; }
.station-card.built { border-left: 3px solid #3498db; }
.station-card.pending { border-left: 3px solid #95a5a6; }
.station-card-head { display: flex; justify-content: space-between; align-items: center; }
.station-status-tag {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
}
.active .station-status-tag { background: #e8f8f0; color: #27ae60; }
.built .station-status-tag { background: #e8f4fd; color: #3498db; }
.pending .station-status-tag { background: #f5f5f5; color: #7f8c8d; }
.station-coords { color: #888; font-size: 11px; }
.station-data-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 2px 6px;
  font-size: 10px;
  color: #666;
}
.data-complete { color: #3498db; font-weight: 600; font-size: 11px; }
.red-tide-warn {
  background: #fde8e8;
  color: #c0392b;
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 10px;
  display: inline-block;
  width: fit-content;
}
.cross-link-tag {
  display: inline-block;
  background: #e8f4fd;
  color: #2980b9;
  font-size: 10px;
  padding: 1px 5px;
  margin: 1px 2px;
  border-radius: 3px;
  white-space: nowrap;
}
.cross-links-cell {
  max-width: 180px;
  overflow: hidden;
}
.cross-links-cell .cross-link-tag {
  display: block;
  margin: 1px 0;
}
.voyage-check-panel {
  background: linear-gradient(135deg, #f3f0ff 0%, #eef6ff 100%);
  border: 1px solid #c7cdf5;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.vc-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
  margin-bottom: 10px;
}
.vc-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: #555;
}
.vc-field input,
.vc-field select {
  min-width: 180px;
  padding: 6px 8px;
  border: 1px solid #b9c2e8;
  border-radius: 5px;
  font-size: 13px;
  background: #fff;
}
.vc-check-no-field input {
  min-width: 240px;
}
.vc-error {
  margin: 6px 0;
}
.vc-result {
  margin-top: 12px;
  background: #fff;
  border: 1px solid #d8dcf2;
  border-radius: 6px;
  padding: 12px 14px;
}
.vc-result-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}
.vc-status-tag,
.vc-close-badge {
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 12px;
  border: 1px solid transparent;
}
.vc-ok {
  background: #e8f8f0;
  color: #1e8449;
  border-color: #9ad9bd;
}
.vc-hold {
  background: #fef5e7;
  color: #b9770e;
  border-color: #f5cba7;
}
.vc-counts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}
.vc-count-chip {
  background: #f4f6ff;
  border: 1px solid #dde3fb;
  border-radius: 5px;
  padding: 4px 10px;
  font-size: 13px;
  color: #333;
}
.vc-count-chip em {
  color: #777;
  font-style: normal;
  font-size: 11px;
}
.vc-total {
  background: #e8f4fd;
  border-color: #bdd7ee;
}
.vc-reasons {
  margin: 0 0 8px;
  padding-left: 18px;
  color: #444;
  font-size: 13px;
  line-height: 1.7;
}
.vc-drift {
  font-size: 12px;
  color: #8a4b08;
  background: #fdf3e7;
  border-radius: 5px;
  padding: 6px 10px;
  margin-bottom: 8px;
}
.vc-owner {
  font-size: 13px;
  color: #2c3e50;
  margin: 4px 0 10px;
}
.vc-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.vc-hint {
  font-size: 11px;
  color: #888;
  flex-basis: 100%;
}
</style>