import { ref } from 'vue'

import {
  createVoyageCheck,
  getLatestVoyageCheck,
  getVoyageCheck,
  refreshVoyageCheck,
  signVoyageCheck,
} from '@/api/backend-service'
import type { VoyageCheckRecover } from '@/data/types'

/**
 * 航次核对工作台状态：发起轮次、按原核对号恢复、同号刷新、签实。
 * 所有结论都来自后端同一套归集与准入逻辑，前端只负责呈现与操作。
 */
export function useVoyageCheck() {
  const voyageNumber = ref('')
  const checkNoInput = ref('')
  const stageInput = ref('')
  const operator = ref('船长')
  const loading = ref(false)
  const actionError = ref('')
  const recover = ref<VoyageCheckRecover | null>(null)

  function applyRecover(payload: VoyageCheckRecover | { check: null; verdict: null }) {
    if (payload.check && payload.verdict) {
      recover.value = payload as VoyageCheckRecover
      checkNoInput.value = payload.check.check_no
      voyageNumber.value = payload.check.voyage_number
    } else {
      recover.value = null
      actionError.value = `航次 ${voyageNumber.value} 还没有核对轮次，请先发起核对`
    }
  }

  async function openLatest() {
    actionError.value = ''
    if (!voyageNumber.value.trim()) {
      actionError.value = '请先输入原航次号（如 voy_5）'
      return
    }
    loading.value = true
    try {
      applyRecover(await getLatestVoyageCheck(voyageNumber.value.trim()))
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '核对结果读取失败'
    } finally {
      loading.value = false
    }
  }

  async function recoverByNo() {
    actionError.value = ''
    if (!checkNoInput.value.trim()) {
      actionError.value = '请输入原核对号'
      return
    }
    loading.value = true
    try {
      recover.value = await getVoyageCheck(checkNoInput.value.trim())
      voyageNumber.value = recover.value.check.voyage_number
    } catch (error) {
      recover.value = null
      actionError.value = error instanceof Error ? error.message : '核对号恢复失败'
    } finally {
      loading.value = false
    }
  }

  async function issueFull() {
    actionError.value = ''
    if (!voyageNumber.value.trim()) {
      actionError.value = '请先输入原航次号（如 voy_5）'
      return
    }
    loading.value = true
    try {
      const result = await createVoyageCheck({
        voyage_number: voyageNumber.value.trim(),
        operator: operator.value.trim() || undefined,
      })
      checkNoInput.value = result.check.check_no
      recover.value = await getVoyageCheck(result.check.check_no)
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '核对发起失败'
    } finally {
      loading.value = false
    }
  }

  async function issueStaged() {
    actionError.value = ''
    if (!voyageNumber.value.trim()) {
      actionError.value = '请先输入原航次号（如 voy_5）'
      return
    }
    if (!stageInput.value) {
      actionError.value = '请选择断包阶段（读完哪一类后中断）'
      return
    }
    loading.value = true
    try {
      const result = await createVoyageCheck({
        voyage_number: voyageNumber.value.trim(),
        operator: operator.value.trim() || undefined,
        stage: stageInput.value,
        interrupted: true,
      })
      checkNoInput.value = result.check.check_no
      recover.value = await getVoyageCheck(result.check.check_no)
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '核对发起失败'
    } finally {
      loading.value = false
    }
  }

  async function refreshSameNo() {
    const no = recover.value?.check.check_no || checkNoInput.value.trim()
    if (!no) {
      actionError.value = '缺少核对号，无法刷新'
      return
    }
    actionError.value = ''
    loading.value = true
    try {
      recover.value = await refreshVoyageCheck(no, operator.value.trim() || undefined)
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '核对刷新失败'
    } finally {
      loading.value = false
    }
  }

  async function signCurrent() {
    const no = recover.value?.check.check_no || checkNoInput.value.trim()
    if (!no) {
      actionError.value = '缺少核对号，无法签实'
      return
    }
    actionError.value = ''
    loading.value = true
    try {
      recover.value = await signVoyageCheck(no, operator.value.trim() || undefined)
    } catch (error) {
      actionError.value = error instanceof Error ? error.message : '核对签实失败'
    } finally {
      loading.value = false
    }
  }

  return {
    voyageNumber,
    checkNoInput,
    stageInput,
    operator,
    loading,
    actionError,
    recover,
    openLatest,
    recoverByNo,
    issueFull,
    issueStaged,
    refreshSameNo,
    signCurrent,
  }
}
