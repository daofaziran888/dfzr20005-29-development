import { fetchJson, postJson } from './client'

export type TransportComplaint = {
  id: number
  客诉ID: number
  登记编号: string
  客户: string
  投诉类型: string
  客诉内容: string
  涉及批次: string
  车次: string
  要求签收时间: string
  签收时间更正: string
  取证单号: string
  取证状态: string
  已有取证: boolean
}

export type TransportComplaintList = {
  items: TransportComplaint[]
  total: number
  trips: string[]
}

export type EvidenceResult = {
  关联客诉: number
  客户: string
  签收状态: string
  实际签收时间: string
  核对结论: string
  凭据编号: string
  下一步: string
}

export type EvidenceRequest = {
  id: number
  status: string
  请求单号: string
  取证类型: string
  车次: string
  承运人: string
  关联发运单: number
  关联客诉: string
  申请客服: string
  受理时间: string
  完成时间: string
  进度说明: string
  下一步?: string
  核对结果?: EvidenceResult[]
}

export type EvidenceActionResponse = {
  ok: boolean
  message: string
  request?: EvidenceRequest
  request_no?: string
  reused?: boolean
  results?: EvidenceResult[]
}

export type CarrierView = {
  ok: boolean
  message: string
  request: EvidenceRequest
  shipment: Record<string, string | number>
  documents: Record<string, string | number>[]
  results: EvidenceResult[]
  excluded_count: number
}

export type EvidenceProgress = {
  ok: boolean
  message: string
  request_no?: string
  status?: string
  next_step?: string
  request?: EvidenceRequest
  results?: EvidenceResult[]
  complaints?: Record<string, string>[]
}

export type ComplaintActions = {
  ok: boolean
  complaint_id: number
  request_no: string
  status: string
  next_step: string
  actions: string[]
}

export type EvidenceRecord = {
  取证单号: string
  取证类型: string
  车次: string
  承运人: string
  取证状态: string
  客诉ID: number
  客诉登记编号: string
  签收状态: string
  实际签收时间: string
  核对结论: string
  回传时间: string
  客服可做: string[]
}

export type EvidenceRecordList = {
  items: EvidenceRecord[]
  total: number
}

export function listTransportComplaints(trip?: string): Promise<TransportComplaintList> {
  const query = trip ? `?trip=${encodeURIComponent(trip)}` : ''
  return fetchJson<TransportComplaintList>(`/api/evidence/complaints${query}`)
}

export function createTripReceipt(
  complaintIds: number[],
  operator = '客服-林主管',
): Promise<EvidenceActionResponse> {
  return postJson<EvidenceActionResponse>('/api/evidence/requests', {
    complaint_ids: complaintIds,
    operator,
  })
}

export function createSupplement(
  complaintId: number,
  operator = '客服-林主管',
): Promise<EvidenceActionResponse> {
  return postJson<EvidenceActionResponse>('/api/evidence/requests/supplement', {
    complaint_id: complaintId,
    operator,
  })
}

export function listEvidenceRequests(): Promise<{ items: EvidenceRequest[]; total: number }> {
  return fetchJson('/api/evidence/requests')
}

export function loadCarrierView(requestId: number): Promise<CarrierView> {
  return fetchJson<CarrierView>(`/api/evidence/requests/${requestId}/carrier`)
}

export type ResultSubmission = {
  complaint_id: number
  sign_status: string
  actual_time?: string
  conclusion?: string
  evidence_no?: string
}

export function returnResults(
  requestId: number,
  results: ResultSubmission[],
  operator = '交付-周主管',
): Promise<EvidenceActionResponse> {
  return postJson<EvidenceActionResponse>(`/api/evidence/requests/${requestId}/results`, {
    results,
    operator,
  })
}

export function retryRequest(
  requestId: number,
  evidences: ResultSubmission[],
  operator = '客服-林主管',
): Promise<EvidenceActionResponse> {
  return postJson<EvidenceActionResponse>(`/api/evidence/requests/${requestId}/retry`, {
    evidences,
    operator,
  })
}

export function loadProgress(requestNo: string): Promise<EvidenceProgress> {
  return fetchJson<EvidenceProgress>(
    `/api/evidence/progress?request_no=${encodeURIComponent(requestNo)}`,
  )
}

export function loadComplaintActions(complaintId: number): Promise<ComplaintActions> {
  return fetchJson<ComplaintActions>(`/api/evidence/complaints/${complaintId}/actions`)
}

export function listEvidenceRecords(): Promise<EvidenceRecordList> {
  return fetchJson<EvidenceRecordList>('/api/evidence/records')
}
