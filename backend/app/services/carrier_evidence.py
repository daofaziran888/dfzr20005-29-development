"""承运取证领域服务：从迟到/缺件/改车号客诉建立行程异议回执，交发运交付逐单核对签收。

核心约束：
- 一份取证请求只收同一趟发运、且关联发运单一致的单据；承运人只能看到该趟数据。
- 同一客诉重复提交不产生另一份有效异议，沿用已受理的取证单号。
- 发运交付回传前核对承运授权和车次；缺签收凭据的记录留待补证。
- 缺件、改车号客诉有各自的补证入口；已完成结论可回查。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

TRIP_RECEIPT = "行程异议回执"
SUPPLEMENT_TYPES = {"缺件投诉": "缺件补证", "改车号投诉": "改车号补证"}
TRANSPORT_TYPES = {"迟到投诉", "缺件投诉", "改车号投诉"}
SIGN_STATUSES = {"已签收", "无签收凭据", "不属本车次"}
REQUEST_STATUSES = ["待承运", "待补证", "已完成", "已撤回"]

REQUEST_LINK_FIELD = "关联客诉"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _next_id(module: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(module)), default=0) + 1


def _request_number(entry_id: int) -> str:
    return f"EVID-2026-{entry_id:03d}"


def _request_complaint_ids(request: dict[str, Any]) -> list[int]:
    raw = str(request.get(REQUEST_LINK_FIELD) or "")
    ids: list[int] = []
    for part in raw.replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.append(int(part))
        except ValueError:
            continue
    return ids


class CarrierEvidenceService:
    MODULE = "evidence_request"
    RESULT_MODULE = "evidence_result"

    # ---------- 查询辅助 ----------

    def get_request(self, request_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, request_id)

    def find_by_number(self, request_no: str) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if str(row.get("请求单号", "")) == request_no:
                return row
        return None

    def active_request_for_complaint(self, complaint_id: int) -> dict[str, Any] | None:
        matches = [
            row for row in store.rows(self.MODULE)
            if row.get("status") != "已撤回"
            and complaint_id in _request_complaint_ids(row)
        ]
        if not matches:
            return None
        return sorted(matches, key=lambda row: int(row.get("id", 0)))[-1]

    def _shipment_for_trip(self, trip: str) -> dict[str, Any] | None:
        for row in store.rows("shipment_honey"):
            if str(row.get("车次", "")) == trip and row.get("status") != "已撤回":
                return row
        return None

    def _shipment_for_complaint(self, complaint: dict[str, Any]) -> dict[str, Any] | None:
        shipment_id = complaint.get("关联发运单")
        if shipment_id not in (None, ""):
            try:
                return store.find("shipment_honey", int(shipment_id))
            except (TypeError, ValueError):
                return None
        return self._shipment_for_trip(str(complaint.get("车次", "")))

    def _results_for(self, request_no: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.RESULT_MODULE)
            if str(row.get("取证单号", "")) == request_no
            and row.get("status") != "已撤回"
        ]

    def _carrier_trip_documents(self, request: dict[str, Any]) -> list[dict[str, Any]]:
        """只挑真正属于该趟发运的客诉单据，供承运人查看。"""
        trip = str(request.get("车次", ""))
        shipment_id = request.get("关联发运单")
        documents: list[dict[str, Any]] = []
        for complaint_id in _request_complaint_ids(request):
            complaint = store.find("customer_fb", complaint_id)
            if complaint is None or complaint.get("status") == "已撤回":
                continue
            if str(complaint.get("车次", "")) != trip:
                continue
            linked = complaint.get("关联发运单")
            if shipment_id not in (None, "") and linked not in (None, ""):
                if str(linked) != str(shipment_id):
                    continue
            documents.append(complaint)
        return documents

    @staticmethod
    def _document_view(complaint: dict[str, Any]) -> dict[str, Any]:
        return {
            "客诉ID": complaint.get("id"),
            "登记编号": complaint.get("登记编号"),
            "客户": complaint.get("投诉客户") or complaint.get("负责人"),
            "投诉类型": complaint.get("投诉类型"),
            "客诉内容": complaint.get("客诉内容"),
            "涉及批次": complaint.get("涉及批次"),
            "车次": complaint.get("车次"),
            "要求签收时间": complaint.get("要求签收时间"),
            "签收时间更正": complaint.get("签收时间更正"),
        }

    @staticmethod
    def _carrier_shipment_view(shipment: dict[str, Any]) -> dict[str, Any]:
        return {
            "发运单ID": shipment.get("id"),
            "登记编号": shipment.get("登记编号"),
            "车次": shipment.get("车次"),
            "承运人": shipment.get("承运人"),
            "承运授权": shipment.get("承运授权"),
            "物流方式": shipment.get("物流方式"),
            "发运日期": shipment.get("发运日期"),
            "温控要求": shipment.get("温控要求"),
        }

    # ---------- 客服入口 ----------

    def transport_complaints(self, trip: str | None = None) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for complaint in store.rows("customer_fb"):
            if complaint.get("status") != "已确认":
                continue
            if complaint.get("投诉类型") not in TRANSPORT_TYPES:
                continue
            if trip and str(complaint.get("车次", "")) != trip:
                continue
            request = self.active_request_for_complaint(int(complaint["id"]))
            rows.append({
                **self._document_view(complaint),
                "id": complaint["id"],
                "客诉状态": complaint.get("status"),
                "取证单号": request.get("请求单号") if request else "",
                "取证状态": request.get("status") if request else "",
                "已有取证": request is not None,
            })
        return rows

    def create_trip_receipt(
        self,
        complaint_ids: list[Any],
        operator: str = "客服-林主管",
        reason: str = "",
        remark: str = "",
    ) -> dict[str, Any]:
        ids = self._normalise_ids(complaint_ids)
        if not ids:
            return {"ok": False, "message": "请至少选择一条同车次的客诉记录"}
        complaints, error = self._load_complaints(ids)
        if error:
            return {"ok": False, "message": error}

        for complaint in complaints:
            complaint_type = str(complaint.get("投诉类型") or "")
            if complaint_type not in TRANSPORT_TYPES:
                return {
                    "ok": False,
                    "message": f"客诉 {complaint.get('登记编号')} 不是运输类投诉，不能提交行程异议回执",
                }
            if not str(complaint.get("车次") or "").strip():
                return {
                    "ok": False,
                    "message": f"客诉 {complaint.get('登记编号')} 缺少车次，无法建立承运取证",
                }

        trips: dict[str, list[dict[str, Any]]] = {}
        for complaint in complaints:
            trips.setdefault(str(complaint.get("车次")), []).append(complaint)
        if len(trips) > 1:
            detail = "；".join(
                f"{trip}：{'、'.join(str(item.get('登记编号')) for item in group)}"
                for trip, group in trips.items()
            )
            return {
                "ok": False,
                "message": (
                    "所选客诉分属不同车次，同一取证请求只能提交真实属于同一趟发运的单据"
                    f"（{detail}）。请按车次分别提交。"
                ),
            }

        trip = next(iter(trips))
        shipment = self._shipment_for_trip(trip)
        if shipment is None:
            return {"ok": False, "message": f"车次 {trip} 未找到有效发运单，请先确认发运记录"}
        if shipment.get("status") != "已确认":
            return {
                "ok": False,
                "message": f"发运单 {shipment.get('登记编号')} 未确认，不能向承运人发起取证",
            }
        if shipment.get("承运授权") != "已授权":
            return {
                "ok": False,
                "message": f"车次 {trip} 的承运人尚未授权，不能提交行程异议回执",
            }
        for complaint in complaints:
            linked = complaint.get("关联发运单")
            if linked not in (None, "") and str(linked) != str(shipment.get("id")):
                return {
                    "ok": False,
                    "message": (
                        f"客诉 {complaint.get('登记编号')} 关联的发运单与车次 {trip} 不一致，"
                        "不能纳入本趟取证"
                    ),
                }

        reused: dict[int, dict[str, Any]] = {}
        fresh: list[dict[str, Any]] = []
        for complaint in complaints:
            existing = self.active_request_for_complaint(int(complaint["id"]))
            if existing is not None:
                reused[int(complaint["id"])] = existing
            else:
                fresh.append(complaint)

        if not fresh:
            request = sorted(reused.values(), key=lambda row: int(row.get("id", 0)))[0]
            return {
                "ok": True,
                "message": (
                    f"该客诉已由取证单 {request.get('请求单号')} 受理，"
                    "本次沿用实际受理单号，不重复生成有效异议"
                ),
                "request": request,
                "request_no": request.get("请求单号"),
                "reused": True,
                "results": self._results_for(request.get("请求单号")),
            }

        entry_id = _next_id(self.MODULE)
        request = {
            "id": entry_id,
            "status": "待承运",
            "pending": True,
            "abnormal": False,
            "请求单号": _request_number(entry_id),
            "取证类型": TRIP_RECEIPT,
            "车次": trip,
            "承运人": shipment.get("承运人"),
            "关联发运单": shipment.get("id"),
            "关联客诉": ",".join(str(int(item["id"])) for item in fresh),
            "申请客服": operator,
            "受理时间": _now(),
            "完成时间": "",
            "进度说明": f"已提交行程异议回执，等待发运交付按车次 {trip} 逐单核对签收",
            "登记编号": _request_number(entry_id),
            "负责人": operator,
            "生效版本": "V1.0",
            "备注说明": reason or remark or "仅包含本趟发运单据",
        }
        store.rows(self.MODULE).append(request)
        for complaint in fresh:
            self._link_complaint(
                complaint,
                request,
                next_step="等待发运交付核对承运权限与签收结果",
            )

        message = f"行程异议回执 {request['请求单号']} 已提交，包含 {len(fresh)} 条本趟客诉"
        if reused:
            reused_numbers = "、".join(
                sorted({str(item.get("请求单号")) for item in reused.values()})
            )
            message += f"；另有 {len(reused)} 条客诉已由 {reused_numbers} 受理，未重复建单"
        return {
            "ok": True,
            "message": message,
            "request": request,
            "request_no": request.get("请求单号"),
            "reused": False,
            "results": [],
        }

    def create_supplement(
        self,
        complaint_id: Any,
        operator: str = "客服-林主管",
        reason: str = "",
        remark: str = "",
        new_trip: str | None = None,
        reroute: bool = False,
    ) -> dict[str, Any]:
        try:
            cid = int(complaint_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": f"客诉 ID 无效：{complaint_id}"}
        complaint = store.find("customer_fb", cid)
        if complaint is None or complaint.get("status") == "已撤回":
            return {"ok": False, "message": f"客诉 {cid} 不存在或已被撤回"}
        if complaint.get("status") != "已确认":
            return {"ok": False, "message": f"客诉 {cid} 尚未受理，不能发起补证"}
        complaint_type = str(complaint.get("投诉类型") or "")
        if complaint_type not in SUPPLEMENT_TYPES and not reroute:
            return {
                "ok": False,
                "message": (
                    f"客诉 {complaint.get('登记编号')} 不是缺件或改车号投诉，"
                    "迟到投诉请从行程异议回执批量提交"
                ),
            }

        existing = self.active_request_for_complaint(cid)
        reroute_source: dict[str, Any] | None = None
        if existing is not None:
            if not reroute:
                return {
                    "ok": True,
                    "message": f"该客诉已由取证单 {existing.get('请求单号')} 受理，沿用实际受理单号",
                    "request": existing,
                    "request_no": existing.get("请求单号"),
                    "reused": True,
                    "results": self._results_for(existing.get("请求单号")),
                }
            reroute_source = next(
                (
                    row for row in self._results_for(existing.get("请求单号"))
                    if int(row.get("关联客诉", 0)) == cid and row.get("签收状态") == "不属本车次"
                ),
                None,
            )
            if reroute_source is None:
                return {
                    "ok": False,
                    "message": (
                        f"客诉 {complaint.get('登记编号')} 的承运结论不是「不属本车次」，"
                        "无需改派补证"
                    ),
                }
            if not new_trip:
                return {"ok": False, "message": "改派补证需要填写客户核实后的实际车次"}
        elif not new_trip:
            new_trip = str(complaint.get("车次") or "").strip() or None

        trip = str(new_trip or complaint.get("车次") or "").strip()
        if not trip:
            return {"ok": False, "message": f"客诉 {complaint.get('登记编号')} 缺少实际车次，无法补证"}
        shipment = self._shipment_for_complaint(complaint)
        if new_trip and new_trip != str(complaint.get("车次") or ""):
            # 改车号投诉：按客服补录的实际车次重新定位发运单
            shipment = self._shipment_for_trip(trip)
        if shipment is None or shipment.get("status") != "已确认":
            return {"ok": False, "message": f"车次 {trip} 未找到已确认的发运单，不能补证"}
        if shipment.get("承运授权") != "已授权":
            return {"ok": False, "message": f"车次 {trip} 的承运人尚未授权，不能补证"}
        if trip != str(complaint.get("车次") or "") and complaint_type in {"改车号投诉", "迟到投诉"}:
            complaint["车次"] = trip
            complaint["关联发运单"] = shipment.get("id")
            complaint["处理进展"] = f"已按客户核实结果改录实际车次 {trip}"

        if reroute_source is not None and existing is not None:
            reroute_source["status"] = "已撤回"
            reroute_source["pending"] = False
            reroute_source["abnormal"] = False
            remaining = [
                str(item) for item in _request_complaint_ids(existing) if item != cid
            ]
            existing["关联客诉"] = ",".join(remaining)
            self._refresh_request_status(existing)
            complaint_type = "改车号投诉"

        entry_id = _next_id(self.MODULE)
        evidence_type = SUPPLEMENT_TYPES.get(complaint_type, "改车号补证")
        request = {
            "id": entry_id,
            "status": "待承运",
            "pending": True,
            "abnormal": False,
            "请求单号": _request_number(entry_id),
            "取证类型": evidence_type,
            "车次": trip,
            "承运人": shipment.get("承运人"),
            "关联发运单": shipment.get("id"),
            "关联客诉": str(cid),
            "申请客服": operator,
            "受理时间": _now(),
            "完成时间": "",
            "进度说明": f"{evidence_type}已提交，等待发运交付按车次 {trip} 核对",
            "登记编号": _request_number(entry_id),
            "负责人": operator,
            "生效版本": "V1.0",
            "备注说明": reason or remark or f"{complaint_type}单独补证",
        }
        store.rows(self.MODULE).append(request)
        self._link_complaint(complaint, request, next_step="等待发运交付核对补证材料")
        return {
            "ok": True,
            "message": f"{evidence_type} {request['请求单号']} 已提交",
            "request": request,
            "request_no": request.get("请求单号"),
            "reused": False,
            "results": [],
        }

    # ---------- 承运 / 发运交付 ----------

    def carrier_view(self, request_id: int) -> dict[str, Any]:
        request = self.get_request(request_id)
        if request is None:
            return {"ok": False, "message": f"取证请求 {request_id} 不存在"}
        if request.get("status") == "已撤回":
            return {"ok": False, "message": f"取证请求 {request_id} 已撤回"}

        trip = str(request.get("车次", ""))
        shipment = self._shipment_for_trip(trip)
        if shipment is None:
            return {"ok": False, "message": f"车次 {trip} 未找到有效发运单"}
        documents = self._carrier_trip_documents(request)
        all_ids = set(_request_complaint_ids(request))
        shown_ids = {int(item["id"]) for item in documents}
        return {
            "ok": True,
            "message": f"仅返回车次 {trip} 的 {len(documents)} 条单据",
            "request": request,
            "shipment": self._carrier_shipment_view(shipment),
            "documents": [self._document_view(item) for item in documents],
            "results": self._results_for(request.get("请求单号")),
            "excluded_count": len(all_ids - shown_ids),
        }

    def return_results(
        self,
        request_id: int,
        results: list[dict[str, Any]],
        operator: str = "交付-周主管",
    ) -> dict[str, Any]:
        request = self.get_request(request_id)
        if request is None:
            return {"ok": False, "message": f"取证请求 {request_id} 不存在"}
        if request.get("status") == "已撤回":
            return {"ok": False, "message": f"取证请求 {request_id} 已撤回，不能回传"}

        trip = str(request.get("车次", ""))
        shipment = self._shipment_for_trip(trip)
        if shipment is None:
            return {"ok": False, "message": f"车次 {trip} 未找到有效发运单"}
        if str(shipment.get("车次", "")) != trip or str(request.get("关联发运单")) != str(shipment.get("id")):
            return {"ok": False, "message": f"取证请求 {request.get('请求单号')} 与发运单车次不一致"}
        if shipment.get("承运授权") != "已授权":
            return {
                "ok": False,
                "message": f"车次 {trip} 的承运人未授权，不能回传承运结论",
            }

        documents = self._carrier_trip_documents(request)
        if not documents:
            return {"ok": False, "message": "该取证请求没有属于本趟发运的单据"}

        document_ids = {int(item["id"]) for item in documents}
        provided: dict[int, dict[str, Any]] = {}
        for item in results or []:
            raw_id = item.get("关联客诉", item.get("complaint_id"))
            try:
                cid = int(raw_id)
            except (TypeError, ValueError):
                return {"ok": False, "message": f"核对结果中的客诉 ID 无效：{raw_id}"}
            if cid not in document_ids:
                # 承运人只能核对本趟单据，额外单据一律拒绝
                return {
                    "ok": False,
                    "message": f"客诉 {cid} 不属于取证单 {request.get('请求单号')} 的本趟单据",
                }
            provided[cid] = item

        missing = [
            str(item.get("登记编号")) for item in documents
            if int(item["id"]) not in provided
        ]
        if missing:
            return {"ok": False, "message": f"请逐条回传核对结果，缺少：{'、'.join(missing)}"}

        for complaint in documents:
            cid = int(complaint["id"])
            item = provided[cid]
            status = str(item.get("签收状态") or "")
            if status not in SIGN_STATUSES:
                return {
                    "ok": False,
                    "message": f"客诉 {complaint.get('登记编号')} 的签收状态无效：{status or '空'}",
                }
            actual = str(item.get("实际签收时间") or complaint.get("签收时间更正") or "").strip()
            if status == "已签收" and not actual:
                return {
                    "ok": False,
                    "message": f"客诉 {complaint.get('登记编号')} 标记已签收时必须填写实际签收时间",
                }
            conclusion = str(item.get("核对结论") or "").strip()
            if not conclusion:
                conclusion = self._default_conclusion(status, actual)
            self._upsert_result(
                request=request,
                complaint=complaint,
                sign_status=status,
                actual_time=actual,
                conclusion=conclusion,
                evidence_no=str(item.get("凭据编号") or "").strip(),
                operator=operator,
            )

        self._refresh_request_status(request)
        return {
            "ok": True,
            "message": (
                f"取证单 {request.get('请求单号')} 已回传，当前状态：{request.get('status')}；"
                f"{request.get('进度说明')}"
            ),
            "request": request,
            "results": self._results_for(request.get("请求单号")),
        }

    def retry_request(
        self,
        request_id: int,
        evidences: dict[str, Any] | list[dict[str, Any]] | None = None,
        operator: str = "客服-林主管",
    ) -> dict[str, Any]:
        """重试首次办理：为待补证记录补上签收凭据后重新核对。"""
        request = self.get_request(request_id)
        if request is None:
            return {"ok": False, "message": f"取证请求 {request_id} 不存在"}
        pending = [
            row for row in self._results_for(request.get("请求单号"))
            if row.get("status") == "待补证"
        ]
        if not pending:
            return {
                "ok": True,
                "message": f"取证单 {request.get('请求单号')} 没有待补证记录",
                "request": request,
                "results": self._results_for(request.get("请求单号")),
            }

        evidence_map: dict[int, dict[str, Any]] = {}
        if isinstance(evidences, dict):
            for key, value in evidences.items():
                try:
                    evidence_map[int(key)] = value if isinstance(value, dict) else {}
                except (TypeError, ValueError):
                    continue
        else:
            for item in evidences or []:
                raw_id = item.get("关联客诉", item.get("complaint_id"))
                try:
                    evidence_map[int(raw_id)] = item
                except (TypeError, ValueError):
                    continue

        supplemented = 0
        for result in pending:
            cid = int(result.get("关联客诉"))
            evidence = evidence_map.get(cid) or {}
            actual = str(evidence.get("实际签收时间") or "").strip()
            if not actual:
                continue
            complaint = store.find("customer_fb", cid)
            if complaint is None:
                continue
            self._upsert_result(
                request=request,
                complaint=complaint,
                sign_status="已签收",
                actual_time=actual,
                conclusion=str(evidence.get("核对结论") or "补齐签收凭据，核对通过"),
                evidence_no=str(evidence.get("凭据编号") or "").strip(),
                operator=operator,
            )
            supplemented += 1

        self._refresh_request_status(request)
        still_pending = [
            row for row in self._results_for(request.get("请求单号"))
            if row.get("status") == "待补证"
        ]
        if supplemented == 0:
            return {
                "ok": False,
                "message": "仍未提供签收凭据，待补证记录保持原状",
                "request": request,
                "results": self._results_for(request.get("请求单号")),
            }
        message = (
            f"取证单 {request.get('请求单号')} 已补齐 {supplemented} 条凭据，"
            f"当前状态：{request.get('status')}"
        )
        if still_pending:
            message += f"；仍有 {len(still_pending)} 条缺少签收凭据"
        return {
            "ok": True,
            "message": message,
            "request": request,
            "results": self._results_for(request.get("请求单号")),
        }

    def supplement_result(
        self,
        request_id: int,
        complaint_id: Any,
        actual_time: str,
        evidence_no: str = "",
        operator: str = "客服-林主管",
    ) -> dict[str, Any]:
        return self.retry_request(
            request_id,
            {str(complaint_id): {"实际签收时间": actual_time, "凭据编号": evidence_no}},
            operator=operator,
        )

    # ---------- 进度与回查 ----------

    def progress(
        self,
        complaint_id: Any | None = None,
        request_no: str | None = None,
    ) -> dict[str, Any]:
        request: dict[str, Any] | None = None
        if request_no:
            request = self.find_by_number(str(request_no))
            if request is None:
                return {"ok": False, "message": f"取证单 {request_no} 不存在"}
        elif complaint_id not in (None, ""):
            try:
                cid = int(complaint_id)
            except (TypeError, ValueError):
                return {"ok": False, "message": f"客诉 ID 无效：{complaint_id}"}
            request = self.active_request_for_complaint(cid)
            if request is None:
                return {
                    "ok": False,
                    "message": f"客诉 {cid} 尚未建立承运取证，可先发起行程异议回执或补证",
                }
        else:
            return {"ok": False, "message": "请提供客诉 ID 或取证单号"}

        results = self._results_for(request.get("请求单号"))
        pending = [row for row in results if row.get("status") == "待补证"]
        next_step = self._request_next_step(request, pending)
        return {
            "ok": True,
            "message": f"取证单 {request.get('请求单号')} 当前状态：{request.get('status')}",
            "request_no": request.get("请求单号"),
            "status": request.get("status"),
            "next_step": next_step,
            "request": request,
            "results": results,
            "complaints": self._complaint_states(request),
        }

    def available_actions(self, complaint_id: Any) -> dict[str, Any]:
        try:
            cid = int(complaint_id)
        except (TypeError, ValueError):
            return {"ok": False, "message": f"客诉 ID 无效：{complaint_id}"}
        complaint = store.find("customer_fb", cid)
        if complaint is None:
            return {"ok": False, "message": f"客诉 {cid} 不存在"}
        request = self.active_request_for_complaint(cid)
        actions: list[str] = []
        if request is None:
            if complaint.get("投诉类型") == "迟到投诉":
                actions.append("发起行程异议回执")
            elif complaint.get("投诉类型") in SUPPLEMENT_TYPES:
                actions.append("发起补证")
            if complaint.get("status") == "草稿":
                actions.append("提交确认")
        else:
            actions.append("查看取证进度")
            if request.get("status") == "待补证":
                actions.append("补齐签收凭据")
            not_this_trip = any(
                int(row.get("关联客诉", 0)) == cid and row.get("签收状态") == "不属本车次"
                for row in self._results_for(request.get("请求单号"))
            )
            if not_this_trip:
                actions.append("按实际车次改派补证")
            if request.get("status") == "已完成":
                actions.append("回查承运结论")
                if complaint.get("status") == "已确认":
                    actions.append("关闭客诉")
        pending = [
            row for row in self._results_for(request.get("请求单号"))
            if row.get("status") == "待补证"
        ] if request else []
        return {
            "ok": True,
            "complaint_id": cid,
            "request_no": request.get("请求单号") if request else "",
            "status": request.get("status") if request else "",
            "next_step": self._request_next_step(request, pending) if request else "尚未建立取证",
            "actions": actions,
        }

    # ---------- 内部 ----------

    @staticmethod
    def _normalise_ids(values: list[Any] | Any) -> list[int]:
        if values is None:
            return []
        if not isinstance(values, (list, tuple, set)):
            values = [values]
        ids: list[int] = []
        for value in values:
            try:
                cid = int(value)
            except (TypeError, ValueError):
                continue
            if cid not in ids:
                ids.append(cid)
        return ids

    @staticmethod
    def _load_complaints(ids: list[int]) -> tuple[list[dict[str, Any]], str]:
        complaints: list[dict[str, Any]] = []
        for cid in ids:
            complaint = store.find("customer_fb", cid)
            if complaint is None or complaint.get("status") == "已撤回":
                return [], f"客诉 {cid} 不存在或已被撤回"
            if complaint.get("status") != "已确认":
                return [], f"客诉 {cid} 尚未受理，请先确认客诉后再发起取证"
            complaints.append(complaint)
        return complaints, ""

    @staticmethod
    def _link_complaint(complaint: dict[str, Any], request: dict[str, Any], next_step: str) -> None:
        complaint["取证单号"] = request.get("请求单号")
        complaint["处理进展"] = request.get("进度说明")
        complaint["下一步"] = next_step

    @staticmethod
    def _default_conclusion(status: str, actual: str) -> str:
        if status == "已签收":
            return f"已核对签收，实际签收时间 {actual}"
        if status == "无签收凭据":
            return "承运人无法提供签收凭据，留待补证"
        return "核实该单据不属本趟车次，需按实际车次另行补证"

    def _upsert_result(
        self,
        *,
        request: dict[str, Any],
        complaint: dict[str, Any],
        sign_status: str,
        actual_time: str,
        conclusion: str,
        evidence_no: str,
        operator: str,
    ) -> dict[str, Any]:
        request_no = str(request.get("请求单号"))
        cid = int(complaint["id"])
        existing = next(
            (
                row for row in store.rows(self.RESULT_MODULE)
                if str(row.get("取证单号", "")) == request_no
                and int(row.get("关联客诉", 0)) == cid
                and row.get("status") != "已撤回"
            ),
            None,
        )
        closed = sign_status == "已签收"
        if sign_status == "不属本车次":
            next_step = "按实际车次另行补证"
        elif closed:
            next_step = ""
        else:
            next_step = "补齐签收凭据后重新提交核对"

        values = {
            "取证单号": request_no,
            "关联客诉": cid,
            "车次": request.get("车次"),
            "客户": complaint.get("投诉客户") or complaint.get("登记编号"),
            "签收状态": sign_status,
            "实际签收时间": actual_time if closed else "",
            "凭据编号": evidence_no,
            "核对结论": conclusion,
            "承运人": request.get("承运人"),
            "回传人": operator,
            "回传时间": _now(),
            "下一步": next_step,
            "登记编号": f"EVR-2026-{_next_id(self.RESULT_MODULE):03d}",
            "负责人": operator,
            "生效版本": "V1.0",
            "备注说明": conclusion,
        }
        if existing is None:
            row = {
                "id": _next_id(self.RESULT_MODULE),
                "status": "已回传" if closed or sign_status == "不属本车次" else "待补证",
                "pending": not closed and sign_status != "不属本车次",
                "abnormal": sign_status != "已签收",
            }
            row.update(values)
            store.rows(self.RESULT_MODULE).append(row)
        else:
            row = existing
            row["status"] = "已回传" if closed or sign_status == "不属本车次" else "待补证"
            row["pending"] = not closed and sign_status != "不属本车次"
            row["abnormal"] = sign_status != "已签收"
            for key, value in values.items():
                if key == "登记编号":
                    continue
                row[key] = value

        complaint["取证单号"] = request_no
        complaint["处理进展"] = conclusion
        complaint["下一步"] = next_step or "取证完成，可回查承运结论"
        if closed and actual_time:
            complaint["签收时间更正"] = actual_time
        return row

    def _refresh_request_status(self, request: dict[str, Any]) -> None:
        results = [
            row for row in self._results_for(request.get("请求单号"))
            if row.get("status") != "已撤回"
        ]
        pending = [row for row in results if row.get("status") == "待补证"]
        if pending:
            request["status"] = "待补证"
            request["pending"] = True
            request["abnormal"] = True
            request["完成时间"] = ""
            request["进度说明"] = (
                f"{len(results) - len(pending)} 单已回传，"
                f"{len(pending)} 单缺少签收凭据待补证"
            )
        elif results:
            request["status"] = "已完成"
            request["pending"] = False
            request["abnormal"] = False
            request["完成时间"] = _now()
            request["进度说明"] = "全部单据已回传承运结论"
        else:
            request["status"] = "待承运"
            request["pending"] = True
            request["abnormal"] = False

    @staticmethod
    def _request_next_step(request: dict[str, Any] | None, pending: list[dict[str, Any]]) -> str:
        if request is None:
            return "尚未建立取证"
        status = request.get("status")
        if status == "待承运":
            return "等待发运交付核对承运权限与车次后逐单回传"
        if status == "待补证":
            names = "、".join(str(row.get("客户") or row.get("关联客诉")) for row in pending)
            return f"请客服为 {names} 补齐签收凭据后重试核对"
        if status == "已完成":
            return "取证已完成，可回查每单承运结论"
        return "取证请求已撤回"

    @staticmethod
    def _complaint_states(request: dict[str, Any]) -> list[dict[str, Any]]:
        states: list[dict[str, Any]] = []
        for cid in _request_complaint_ids(request):
            complaint = store.find("customer_fb", cid)
            if complaint is None:
                continue
            states.append({
                "客诉ID": cid,
                "登记编号": complaint.get("登记编号"),
                "投诉类型": complaint.get("投诉类型"),
                "车次": complaint.get("车次"),
                "处理进展": complaint.get("处理进展"),
                "下一步": complaint.get("下一步"),
                "取证单号": complaint.get("取证单号"),
            })
        return states
