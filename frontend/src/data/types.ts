/** 海洋监测数据看板、赤潮预警、站点地图等前端组件的类型定义 */
export type DashboardData = {
  system: string
  version: string
  modules: number
  stations: number
  active_stations: number
  total_records: number
  red_tide_active: number
  deployed_equipment: number
  published_assessments: number
  active_voyages: number
  data_chains: Record<string, boolean>
  generated_at: string
}

export type StationMapData = {
  stations: StationMapItem[]
  total: number
}

export type StationMapItem = {
  station_id: number
  station_name: string
  station_code: string
  sea_area: string
  coords: string
  station_type: string
  status: string
  water_quality: number
  nutrient: number
  current: number
  meteo: number
  equipment: number
  plankton: number
  benthos: number
  sediment: number
  red_tide_risk: boolean
  data_completeness: string
}

export type RedTidePanelData = {
  active_count: number
  total_alerts: number
  risk_areas: RedTideArea[]
  overall_risk: string
}

export type RedTideArea = {
  area: string
  species: string
  density: string
  area_km2: string
  days: string
  quality_records: number
  nutrient_records: number
  severity: string
}

export type ChainData = {
  station: string
  quality_records: number
  nutrient_records: number
  red_tide_alerts: number
  risk_level: string
}

export type BioChainData = {
  area: string
  plankton: number
  benthos: number
  sediment: number
  biodiversity: number
  assessment: number
  avg_shannon: number
  health: string
}

export type HealthIndex = {
  station: string
  total_score: number
  grade: string
  breakdown: {
    water_quality: number
    nutrient: number
    biology: number
    pollution: number
  }
  data_records: number
}

export type OutlierData = {
  total_abnormal: number
  total_pending: number
  module_details: Record<string, {
    total: number
    abnormal: number
    pending: number
    anomaly_rate: string
  }>
  system_status: string
}

export type BiodiversityHotspot = {
  area: string
  shannon: number
  simpson: number
  species_count: number
  status: string
  plankton_records: number
  benthos_records: number
  health_score: number
  grade: string
}

export type PollutionRisk = {
  area: string
  pollution_types: string[]
  confirmed: number
  pending: number
  quality_records: number
  nutrient_records: number
  risk_level: string
}

export type EquipmentStatus = {
  total_equipment: number
  deployed: number
  with_calibration: number
  without_calibration: number
  calibration_coverage: string
  by_type: Record<string, number>
  calibration_summary: Record<string, number>
  equipment_list: {
    equipment_id: string
    type: string
    station: string
    status: string
    calibrations: number
    quality_data: number
    nutrient_data: number
    last_calibration?: string
  }[]
}

export type DependencyMap = {
  modules: string[]
  total_modules: number
  dependencies: Record<string, {
    provides_to: string[]
    depends_on: string[]
    role: string
  }>
}

/** 工作台通用行：字段由各模块 LIST_FIELDS 决定，另有状态与跨模块链接计数。 */
export type EntryRow = Record<string, unknown> & {
  id: number
  status?: string
  pending?: boolean
  abnormal?: boolean
  [link: `_link_${string}`]: number | undefined
  [latest: `_latest_check${string}`]: string | undefined
}

export type PageResult<T = EntryRow> = {
  items: T[]
  total: number
  page?: number
  size?: number
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  assessment?: VoyageClosureAssessment | null
  check?: VoyageCheck | null
}

export type ModuleHold = null | {
  action: string
  match_field: string
  source: string
  source_status: string
  message: string
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  hold: ModuleHold
  actionTargets: Record<string, string>
  metrics: string[]
}

/** 航次核对：单个分类的一致快照明细。 */
export type VoyageCheckCategory = {
  key: 'plankton' | 'benthos' | 'sediment' | string
  module: string
  label: string
  count: number
  record_ids: number[]
  handler?: string
  records?: EntryRow[]
}

export type VoyageMaterial = {
  voyage_number: string
  consistent: boolean
  snapshot_categories: string[]
  categories: VoyageCheckCategory[]
  counts: Record<string, number>
  plankton_surveys: number
  benthos_surveys: number
  sediment_analyses: number
  total_surveys: number
  attributions: [string, number, string][]
  signature: string
}

export type VoyageDriftChange = {
  category: string
  category_label: string
  record_id: number
  change: string
  note?: string
  from_note?: string
  to_note?: string
}

export type VoyageClosureAssessment = {
  has_checks: boolean
  voyage_number: string
  can_close: boolean
  need_recheck: boolean
  reasons: string[]
  check_no: string | null
  status: string | null
  drift: {
    added: VoyageDriftChange[]
    removed: VoyageDriftChange[]
    changed: VoyageDriftChange[]
  }
  live_counts: Record<string, number>
  live_total: number
  live_signature: string
  continuation_owner: { owner: string; role: string; next_action: string }
  closure_check?: VoyageCheck | null
  closure_snapshot?: VoyageMaterial | null
}

/** 持久化的航次核对轮次（核对号稳定，可按号恢复）。 */
export type VoyageCheck = {
  id: number
  check_no: string
  核对号: string
  voyage_id?: number
  voyage_number: string
  航次编号: string
  status: string
  状态: string
  operator?: string
  initiator?: string
  发起人?: string
  owner?: string
  续办人?: string
  remark?: string
  created_at: string
  updated_at: string
  interrupted: boolean
  complete: boolean
  categories_read: string[]
  stage_checkpoints: Record<string, unknown>
  snapshot: VoyageMaterial | null
  baseline?: { signature: string; counts: Record<string, number>; total_surveys: number } | null
  history: { at: string; event: string; [key: string]: unknown }[]
  signed_at?: string | null
  signer?: string | null
}

export type VoyageCheckRecover = {
  check: VoyageCheck
  live: VoyageMaterial
  verdict: VoyageClosureAssessment
}