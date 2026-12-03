import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  OverviewResult,
  PageResult,
  VoyageCheck,
  VoyageCheckRecover,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

/** 海洋数据总览看板 */
export async function loadDashboard(): Promise<any> {
  const response = await request('/api/analysis/dashboard')
  if (!response.ok) throw new Error('数据看板读取失败')
  return await response.json()
}

/** 站点地图数据 */
export async function loadStationMap(): Promise<any> {
  const response = await request('/api/analysis/station-map')
  if (!response.ok) throw new Error('站点地图读取失败')
  return await response.json()
}

/** 赤潮预警面板 */
export async function loadRedTidePanel(): Promise<any> {
  const response = await request('/api/analysis/red-tide-panel')
  if (!response.ok) throw new Error('赤潮预警数据读取失败')
  return await response.json()
}

/** 跨模块数据链路查询 */
export async function loadCrossChain(endpoint: string, param: string): Promise<any> {
  const response = await request(`/api/analysis/chain/${endpoint}?${param}`)
  if (!response.ok) throw new Error('数据链路查询失败')
  return await response.json()
}

/** 设备与校准状态 */
export async function loadEquipmentStatus(): Promise<any> {
  const response = await request('/api/analysis/equipment-status')
  if (!response.ok) throw new Error('设备状态读取失败')
  return await response.json()
}

/** 栖息地总览 */
export async function loadHabitatOverview(): Promise<any> {
  const response = await request('/api/analysis/habitat-overview')
  if (!response.ok) throw new Error('栖息地数据读取失败')
  return await response.json()
}

/** 局部更新记录字段（复查更正、航次号改挂等补办）。 */
export async function updateEntry(
  key: string,
  id: number,
  values: Record<string, unknown>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

/** 发出航次核对轮次，返回稳定核对号；stage 非空时模拟读完某类后断包。 */
export async function createVoyageCheck(payload: {
  voyage_number?: string
  voyage_id?: number | string
  operator?: string
  owner?: string
  stage?: string
  interrupted?: boolean
  remark?: string
}): Promise<{ ok: boolean; message: string; check: VoyageCheck }> {
  const response = await request('/api/voyage-checks', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail || '航次核对发起失败')
  }
  return await response.json()
}

/** 按原核对号恢复核对结果（含当前一致材料与可结航判定）。 */
export async function getVoyageCheck(checkNo: string): Promise<VoyageCheckRecover> {
  const response = await request(`/api/voyage-checks/${encodeURIComponent(checkNo)}`)
  if (!response.ok) throw new Error('核对号不存在或核对结果恢复失败')
  return await response.json()
}

/** 按原航次号重新打开最近一轮核对结果。 */
export async function getLatestVoyageCheck(
  voyageNumber: string,
): Promise<VoyageCheckRecover | { voyage_number: string; check: null; verdict: null }> {
  const response = await request(
    `/api/voyage-checks/by-voyage/${encodeURIComponent(voyageNumber)}`,
  )
  if (!response.ok) throw new Error('航次核对结果读取失败')
  return await response.json()
}

/** 用原核对号刷新：同一核对号下重新归集整份一致材料。 */
export async function refreshVoyageCheck(
  checkNo: string,
  operator?: string,
): Promise<VoyageCheckRecover & { ok: boolean; message: string }> {
  const response = await request(
    `/api/voyage-checks/${encodeURIComponent(checkNo)}/refresh`,
    { method: 'POST', body: JSON.stringify({ operator }) },
  )
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail || '核对刷新失败')
  }
  return await response.json()
}

/** 签实整份核对材料。 */
export async function signVoyageCheck(
  checkNo: string,
  operator?: string,
): Promise<VoyageCheckRecover & { ok: boolean; message: string }> {
  const response = await request(
    `/api/voyage-checks/${encodeURIComponent(checkNo)}/sign`,
    { method: 'POST', body: JSON.stringify({ operator }) },
  )
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail || '核对签实失败')
  }
  return await response.json()
}