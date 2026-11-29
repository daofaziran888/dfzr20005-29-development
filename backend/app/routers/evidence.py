"""承运取证接口：客服批量提交行程异议回执，发运交付逐单核对签收后回传。

路径独立于通用资源路由，避免与 /api/{module}/{entry_id} 混淆。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.carrier_evidence import CarrierEvidenceService
from app.store import store

router = APIRouter(prefix="/api/evidence", tags=["承运取证"])

service = CarrierEvidenceService()


class TripReceiptPayload(BaseModel):
    complaint_ids: list[int] = Field(default_factory=list)
    operator: str = "客服-林主管"
    reason: str = ""
    remark: str = ""


class SupplementPayload(BaseModel):
    complaint_id: int
    operator: str = "客服-林主管"
    reason: str = ""
    remark: str = ""
    new_trip: str | None = None
    reroute: bool = False


class ResultItem(BaseModel):
    complaint_id: int
    sign_status: str
    actual_time: str = ""
    conclusion: str = ""
    evidence_no: str = ""


class ReturnPayload(BaseModel):
    results: list[ResultItem] = Field(default_factory=list)
    operator: str = "交付-周主管"


class RetryPayload(BaseModel):
    evidences: list[ResultItem] = Field(default_factory=list)
    operator: str = "客服-林主管"


def _normalise_item(item: ResultItem) -> dict[str, Any]:
    return {
        "关联客诉": item.complaint_id,
        "签收状态": item.sign_status,
        "实际签收时间": item.actual_time,
        "核对结论": item.conclusion,
        "凭据编号": item.evidence_no,
    }


@router.get("/complaints")
def list_transport_complaints(trip: str | None = None) -> dict[str, Any]:
    """客服可多选的运输类客诉（迟到 / 缺件 / 改车号）。"""
    rows = service.transport_complaints(trip)
    trips = sorted({str(row.get("车次")) for row in rows if row.get("车次")})
    return {"items": rows, "total": len(rows), "trips": trips}


@router.post("/requests")
def create_trip_receipt(payload: TripReceiptPayload) -> dict[str, Any]:
    """从迟到投诉批量建立行程异议回执，只收同车次单据。"""
    return service.create_trip_receipt(
        payload.complaint_ids,
        operator=payload.operator,
        reason=payload.reason,
        remark=payload.remark,
    )


@router.post("/requests/supplement")
def create_supplement_request(payload: SupplementPayload) -> dict[str, Any]:
    """缺件 / 改车号投诉的单独补证入口。"""
    return service.create_supplement(
        payload.complaint_id,
        operator=payload.operator,
        reason=payload.reason,
        remark=payload.remark,
        new_trip=payload.new_trip,
        reroute=payload.reroute,
    )


@router.get("/requests")
def list_requests() -> dict[str, Any]:
    """客服侧取证单列表，带进度说明和下一步。"""
    items: list[dict[str, Any]] = []
    for request in store.rows(service.MODULE):
        progress = service.progress(request_no=str(request.get("请求单号")))
        items.append({
            **request,
            "下一步": progress.get("next_step", ""),
            "核对结果": progress.get("results", []),
        })
    return {"items": items, "total": len(items)}


@router.get("/requests/{request_id}")
def get_request(request_id: int) -> dict[str, Any]:
    request = service.get_request(request_id)
    if request is None:
        raise HTTPException(status_code=404, detail=f"取证请求 {request_id} 不存在")
    return {
        "ok": True,
        "request": request,
        "results": service.progress(request_no=str(request.get("请求单号")))["results"],
    }


@router.get("/requests/{request_id}/carrier")
def carrier_view(request_id: int) -> dict[str, Any]:
    """承运人视图：只返回该趟发运相关数据。"""
    result = service.carrier_view(request_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.post("/requests/{request_id}/results")
def return_results(request_id: int, payload: ReturnPayload) -> dict[str, Any]:
    """发运交付核对承运权限和车次后逐单回传结果。"""
    return service.return_results(
        request_id,
        [_normalise_item(item) for item in payload.results],
        operator=payload.operator,
    )


@router.post("/requests/{request_id}/retry")
def retry_request(request_id: int, payload: RetryPayload) -> dict[str, Any]:
    """重试首次办理：补齐待补证记录的凭据后重新核对。"""
    return service.retry_request(
        request_id,
        [_normalise_item(item) for item in payload.evidences],
        operator=payload.operator,
    )


@router.get("/progress")
def progress(
    complaint_id: int | None = None,
    request_no: str | None = None,
) -> dict[str, Any]:
    """按客诉或取证单号查询进度，返回下一步动作。"""
    return service.progress(complaint_id=complaint_id, request_no=request_no)


@router.get("/complaints/{complaint_id}/actions")
def complaint_actions(complaint_id: int) -> dict[str, Any]:
    return service.available_actions(complaint_id)


@router.get("/records")
def records() -> dict[str, Any]:
    """查看每件实际已受理的承运记录（含已完成结论）。"""
    items: list[dict[str, Any]] = []
    for request in store.rows(service.MODULE):
        results = service.progress(request_no=str(request.get("请求单号"))).get("results", [])
        for result in results:
            actions = service.available_actions(result.get("关联客诉")).get("actions", [])
            items.append({
                "取证单号": request.get("请求单号"),
                "取证类型": request.get("取证类型"),
                "车次": request.get("车次"),
                "承运人": request.get("承运人"),
                "取证状态": request.get("status"),
                "客诉ID": result.get("关联客诉"),
                "客诉登记编号": result.get("客户"),
                "签收状态": result.get("签收状态"),
                "实际签收时间": result.get("实际签收时间"),
                "核对结论": result.get("核对结论"),
                "回传时间": result.get("回传时间"),
                "客服可做": actions,
            })
    return {"items": items, "total": len(items)}
