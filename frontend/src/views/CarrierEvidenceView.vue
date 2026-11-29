<template>
  <section class="page evidence-page" data-testid="evidence-page">
    <header class="page-head">
      <div>
        <h2>承运取证</h2>
        <p class="page-desc">
          客服从迟到投诉批量建立行程异议回执，发运交付核对承运权限与车次后逐单回传签收结果。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="evidence-refresh" type="button" @click="reloadAll">
          刷新
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="evidence-error">{{ errorMessage }}</p>
    <p v-if="noticeMessage" class="notice-text" data-testid="evidence-notice">{{ noticeMessage }}</p>

    <section class="evidence-block">
      <div class="block-head">
        <h3>待取证投诉</h3>
        <label class="filter-item">
          <span>车次</span>
          <select v-model="tripFilter" data-testid="evidence-trip-filter" @change="reloadComplaints">
            <option value="">全部车次</option>
            <option v-for="trip in trips" :key="trip" :value="trip">{{ trip }}</option>
          </select>
        </label>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th class="check-col">选择</th>
            <th>登记编号</th>
            <th>客户</th>
            <th>投诉类型</th>
            <th>车次</th>
            <th>要求签收时间</th>
            <th>已有取证</th>
            <th>可执行动作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in complaints"
            :key="item.id"
            :data-testid="`complaint-${item.id}`"
            :data-trip="item.车次"
          >
            <td class="check-col">
              <input
                type="checkbox"
                :value="item.id"
                :data-testid="`select-complaint-${item.id}`"
                v-model="selectedIds"
              />
            </td>
            <td>{{ item.登记编号 }}</td>
            <td>{{ item.客户 }}</td>
            <td>{{ item.投诉类型 }}</td>
            <td>{{ item.车次 }}</td>
            <td>{{ item.要求签收时间 || '—' }}</td>
            <td>
              <span v-if="item.取证单号" data-testid="complaint-request-no">
                {{ item.取证单号 }}（{{ item.取证状态 }}）
              </span>
              <span v-else>—</span>
            </td>
            <td class="row-actions">
              <button
                v-if="item.投诉类型 !== '迟到投诉' && !item.已有取证"
                class="link"
                type="button"
                :data-testid="`supplement-${item.id}`"
                @click="submitSupplement(item)"
              >
                发起补证
              </button>
              <button
                v-if="item.已有取证"
                class="link"
                type="button"
                :data-testid="`progress-${item.id}`"
                @click="checkProgress(item.id)"
              >
                查询进度
              </button>
            </td>
          </tr>
          <tr v-if="!complaints.length">
            <td colspan="8" class="empty-state">暂无待取证的运输类投诉</td>
          </tr>
        </tbody>
      </table>
      <div class="page-actions evidence-submit">
        <span class="hint">已选 {{ selectedIds.length }} 条</span>
        <button
          class="btn primary"
          data-testid="submit-trip-receipt"
          type="button"
          :disabled="submitting || !selectedIds.length"
          @click="submitTripReceipt"
        >
          {{ submitting ? '提交中…' : '提交行程异议回执' }}
        </button>
      </div>
    </section>

    <section class="evidence-block">
      <div class="block-head">
        <h3>取证单</h3>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th>取证单号</th>
            <th>类型</th>
            <th>车次</th>
            <th>承运人</th>
            <th>状态</th>
            <th>进度说明</th>
            <th>可执行动作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="request in requests"
            :key="request.id"
            :data-testid="`request-${request.id}`"
          >
            <td>{{ request.请求单号 }}</td>
            <td>{{ request.取证类型 }}</td>
            <td>{{ request.车次 }}</td>
            <td>{{ request.承运人 }}</td>
            <td :data-testid="`request-status-${request.id}`">{{ request.status }}</td>
            <td>{{ request.进度说明 }}<span v-if="request.下一步">；{{ request.下一步 }}</span></td>
            <td class="row-actions">
              <button
                class="link"
                type="button"
                :data-testid="`carrier-${request.id}`"
                @click="openCarrier(request.id)"
              >
                核对签收
              </button>
              <button
                v-if="request.status === '待补证'"
                class="link"
                type="button"
                :data-testid="`retry-${request.id}`"
                @click="openRetry(request)"
              >
                补证重试
              </button>
            </td>
          </tr>
          <tr v-if="!requests.length">
            <td colspan="7" class="empty-state">暂无取证单</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="evidence-block" v-if="progress">
      <div class="block-head">
        <h3>取证进度</h3>
        <span :data-testid="progress.request_no">{{ progress.request_no }}</span>
      </div>
      <p class="hint">
        当前状态：<strong data-testid="progress-status">{{ progress.status }}</strong>；
        下一步：<span data-testid="progress-next-step">{{ progress.next_step }}</span>
      </p>
      <table class="data-table">
        <thead>
          <tr><th>客户</th><th>签收状态</th><th>实际签收时间</th><th>核对结论</th><th>下一步</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in progress.results" :key="row.关联客诉">
            <td>{{ row.客户 }}</td>
            <td>{{ row.签收状态 }}</td>
            <td>{{ row.实际签收时间 || '—' }}</td>
            <td>{{ row.核对结论 }}</td>
            <td>{{ row.下一步 || '—' }}</td>
          </tr>
          <tr v-if="!progress.results?.length">
            <td colspan="5" class="empty-state">尚未回传核对结果</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="evidence-block" v-if="carrier">
      <div class="block-head">
        <h3>承运人视图：{{ carrier.request.请求单号 }}</h3>
        <span class="hint" data-testid="carrier-scope">
          车次 {{ carrier.shipment['车次'] }}，仅 {{ carrier.documents.length }} 条本趟单据
        </span>
      </div>
      <p class="hint">
        承运授权：{{ carrier.shipment['承运授权'] }}；承运人：{{ carrier.shipment['承运人'] }}
      </p>
      <table class="data-table">
        <thead>
          <tr>
            <th>客诉 ID</th>
            <th>登记编号</th>
            <th>投诉类型</th>
            <th>签收状态</th>
            <th>实际签收时间</th>
            <th>凭据编号</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="doc in carrier.documents" :key="String(doc['客诉ID'])">
            <td>{{ doc['客诉ID'] }}</td>
            <td>{{ doc['登记编号'] }}</td>
            <td>{{ doc['投诉类型'] }}</td>
            <td>
              <select
                v-model="resultDraft[Number(doc['客诉ID'])].status"
                :data-testid="`result-status-${doc['客诉ID']}`"
              >
                <option v-for="option in signOptions" :key="option" :value="option">
                  {{ option }}
                </option>
              </select>
            </td>
            <td>
              <input
                v-model="resultDraft[Number(doc['客诉ID'])].actual"
                :data-testid="`result-time-${doc['客诉ID']}`"
                placeholder="YYYY-MM-DD"
              />
            </td>
            <td>
              <input
                v-model="resultDraft[Number(doc['客诉ID'])].evidenceNo"
                :data-testid="`result-evidence-${doc['客诉ID']}`"
                placeholder="凭据编号"
              />
            </td>
          </tr>
        </tbody>
      </table>
      <div class="page-actions evidence-submit">
        <button
          class="btn primary"
          data-testid="submit-results"
          type="button"
          :disabled="submitting"
          @click="submitResults"
        >
          {{ submitting ? '回传中…' : '回传核对结果' }}
        </button>
      </div>
    </section>

    <section class="evidence-block" v-if="retryTarget">
      <div class="block-head">
        <h3>补证重试：{{ retryTarget.请求单号 }}</h3>
      </div>
      <table class="data-table">
        <thead>
          <tr><th>客户</th><th>补签收时间</th><th>凭据编号</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in retryRows" :key="row.关联客诉">
            <td>{{ row.客户 }}</td>
            <td>
              <input
                v-model="retryDraft[row.关联客诉].actual"
                :data-testid="`retry-time-${row.关联客诉}`"
                placeholder="YYYY-MM-DD"
              />
            </td>
            <td>
              <input
                v-model="retryDraft[row.关联客诉].evidenceNo"
                :data-testid="`retry-evidence-${row.关联客诉}`"
                placeholder="凭据编号"
              />
            </td>
          </tr>
        </tbody>
      </table>
      <div class="page-actions evidence-submit">
        <button class="btn" type="button" @click="retryTarget = null">取消</button>
        <button
          class="btn primary"
          data-testid="submit-retry"
          type="button"
          :disabled="submitting"
          @click="submitRetry"
        >
          {{ submitting ? '提交中…' : '补齐并重试' }}
        </button>
      </div>
    </section>

    <section class="evidence-block">
      <div class="block-head">
        <h3>已受理承运记录</h3>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th>取证单号</th>
            <th>类型</th>
            <th>车次</th>
            <th>客诉</th>
            <th>签收状态</th>
            <th>实际签收时间</th>
            <th>核对结论</th>
            <th>客服可做</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(record, index) in records"
            :key="`${record.取证单号}-${record.客诉ID}-${index}`"
            :data-testid="`record-${record.客诉ID}`"
          >
            <td>{{ record.取证单号 }}</td>
            <td>{{ record.取证类型 }}</td>
            <td>{{ record.车次 }}</td>
            <td>{{ record.客诉登记编号 }}</td>
            <td>{{ record.签收状态 }}</td>
            <td>{{ record.实际签收时间 || '—' }}</td>
            <td>{{ record.核对结论 }}</td>
            <td>{{ record.客服可做.join('、') || '—' }}</td>
          </tr>
          <tr v-if="!records.length">
            <td colspan="8" class="empty-state">暂无已受理的承运记录</td>
          </tr>
        </tbody>
      </table>
    </section>
  </section>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'

import {
  createSupplement,
  createTripReceipt,
  listEvidenceRecords,
  listEvidenceRequests,
  listTransportComplaints,
  loadCarrierView,
  loadProgress,
  retryRequest,
  returnResults,
  type CarrierView,
  type EvidenceProgress,
  type EvidenceRecord,
  type EvidenceRequest,
  type EvidenceResult,
  type TransportComplaint,
} from '@/api/evidence'

const signOptions = ['已签收', '无签收凭据', '不属本车次']
const complaints = ref<TransportComplaint[]>([])
const trips = ref<string[]>([])
const tripFilter = ref('')
const selectedIds = ref<number[]>([])
const requests = ref<EvidenceRequest[]>([])
const records = ref<EvidenceRecord[]>([])
const progress = ref<EvidenceProgress | null>(null)
const carrier = ref<CarrierView | null>(null)
const retryTarget = ref<EvidenceRequest | null>(null)
const retryRows = ref<EvidenceResult[]>([])
const resultDraft = reactive<Record<number, { status: string; actual: string; evidenceNo: string }>>({})
const retryDraft = reactive<Record<number, { actual: string; evidenceNo: string }>>({})
const submitting = ref(false)
const errorMessage = ref('')
const noticeMessage = ref('')

function resetMessages() {
  errorMessage.value = ''
  noticeMessage.value = ''
}

async function reloadComplaints() {
  const payload = await listTransportComplaints(tripFilter.value || undefined)
  complaints.value = payload.items
  trips.value = payload.trips
  selectedIds.value = selectedIds.value.filter((id) => payload.items.some((item) => item.id === id))
}

async function reload() {
  const [requestPayload, recordPayload] = await Promise.all([
    listEvidenceRequests(),
    listEvidenceRecords(),
  ])
  requests.value = requestPayload.items
  records.value = recordPayload.items
}

async function reloadAll() {
  resetMessages()
  try {
    await Promise.all([reloadComplaints(), reload()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '承运取证数据读取失败'
  }
}

async function submitTripReceipt() {
  resetMessages()
  submitting.value = true
  try {
    const result = await createTripReceipt(selectedIds.value)
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    selectedIds.value = []
    await reloadAll()
    if (result.request_no) await showProgress(result.request_no)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提交行程异议回执失败'
  } finally {
    submitting.value = false
  }
}

async function submitSupplement(item: TransportComplaint) {
  resetMessages()
  submitting.value = true
  try {
    const result = await createSupplement(item.id)
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    await reloadAll()
    if (result.request_no) await showProgress(result.request_no)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '发起补证失败'
  } finally {
    submitting.value = false
  }
}

async function checkProgress(complaintId: number) {
  const item = complaints.value.find((row) => row.id === complaintId)
  if (item?.取证单号) await showProgress(item.取证单号)
}

async function showProgress(requestNo: string) {
  try {
    const payload = await loadProgress(requestNo)
    progress.value = payload.ok ? payload : null
    if (!payload.ok) errorMessage.value = payload.message
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '查询取证进度失败'
  }
}

async function openCarrier(requestId: number) {
  resetMessages()
  try {
    const payload = await loadCarrierView(requestId)
    for (const doc of payload.documents) {
      const id = Number(doc['客诉ID'])
      resultDraft[id] = {
        status: resultDraft[id]?.status ?? '已签收',
        actual: resultDraft[id]?.actual ?? String(doc['签收时间更正'] || ''),
        evidenceNo: resultDraft[id]?.evidenceNo ?? '',
      }
    }
    carrier.value = payload
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '承运人数据读取失败'
  }
}

async function submitResults() {
  if (!carrier.value) return
  resetMessages()
  submitting.value = true
  try {
    const results = carrier.value.documents.map((doc) => {
      const id = Number(doc['客诉ID'])
      const draft = resultDraft[id]
      return {
        complaint_id: id,
        sign_status: draft.status,
        actual_time: draft.actual,
        evidence_no: draft.evidenceNo,
      }
    })
    const payload = await returnResults(carrier.value.request.id, results)
    if (!payload.ok) throw new Error(payload.message)
    noticeMessage.value = payload.message
    await reloadAll()
    if (payload.request?.请求单号) await showProgress(payload.request.请求单号)
    carrier.value = null
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回传承运核对结果失败'
  } finally {
    submitting.value = false
  }
}

function openRetry(request: EvidenceRequest) {
  resetMessages()
  retryTarget.value = request
  retryRows.value = (request.核对结果 ?? []).filter((row) => row.签收状态 === '无签收凭据')
  for (const row of retryRows.value) {
    retryDraft[row.关联客诉] = { actual: '', evidenceNo: '' }
  }
}

async function submitRetry() {
  if (!retryTarget.value) return
  resetMessages()
  submitting.value = true
  try {
    const evidences = retryRows.value.map((row) => ({
      complaint_id: row.关联客诉,
      sign_status: '已签收',
      actual_time: retryDraft[row.关联客诉]?.actual ?? '',
      evidence_no: retryDraft[row.关联客诉]?.evidenceNo ?? '',
    }))
    const payload = await retryRequest(retryTarget.value.id, evidences)
    if (!payload.ok) throw new Error(payload.message)
    noticeMessage.value = payload.message
    await reloadAll()
    if (payload.request?.请求单号) await showProgress(payload.request.请求单号)
    retryTarget.value = null
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补证重试失败'
  } finally {
    submitting.value = false
  }
}

void reloadAll()
</script>
