"""承运取证业务测试：批量行程异议回执、同趟隔离、幂等、补证与回查。"""

import pytest

from app.routers import evidence as evidence_api
from app.schemas import ActionPayload
from app.services.carrier_evidence import CarrierEvidenceService
from app.services import service_for
from app.store import store


@pytest.fixture()
def svc():
    return CarrierEvidenceService()


@pytest.fixture(autouse=True)
def reset_evidence():
    """清空取证表并恢复客诉/发运种子，避免用例互相污染。"""
    from app.seed import SEED_ROWS

    for module in ("evidence_request", "evidence_result"):
        store.rows(module).clear()
    for module in ("customer_fb", "shipment_honey"):
        rows = store.rows(module)
        rows.clear()
        rows.extend(dict(row) for row in SEED_ROWS[module])
    yield


class TestBatchTripReceipt:
    def test_rejects_mixed_trips(self, svc):
        result = svc.create_trip_receipt([3, 4, 5])
        assert not result["ok"]
        assert "不同车次" in result["message"]
        assert "TRIP-2026-1102" in result["message"]

    def test_rejects_cross_trip_shipment_link(self, svc):
        result = svc.create_trip_receipt([3, 5])
        assert not result["ok"]
        assert "不同车次" in result["message"]

    def test_batch_creates_one_receipt_for_same_trip(self, svc):
        result = svc.create_trip_receipt([4, 6])
        assert result["ok"], result["message"]
        request = result["request"]
        assert request["取证类型"] == "行程异议回执"
        assert request["车次"] == "TRIP-2026-1101"
        assert request["关联客诉"] == "4,6"
        assert request["status"] == "待承运"

    def test_requires_confirmed_complaints(self, svc):
        result = svc.create_trip_receipt([2])  # 客诉 2 还是草稿
        assert not result["ok"]
        assert "尚未受理" in result["message"]

    def test_rejects_non_transport_complaint(self, svc):
        result = svc.create_trip_receipt([1])
        assert not result["ok"]
        assert "不是运输类投诉" in result["message"]

    def test_trip_must_match_shipment(self, svc):
        complaint = store.find("customer_fb", 3)
        complaint["车次"] = "TRIP-NOT-EXIST"
        result = svc.create_trip_receipt([3])
        assert not result["ok"]
        assert "未找到有效发运单" in result["message"]


class TestCarrierDataIsolation:
    def test_carrier_only_sees_own_trip(self, svc):
        result = svc.create_trip_receipt([3, 4])
        view = svc.carrier_view(result["request"]["id"])
        assert view["ok"]
        assert view["shipment"]["车次"] == "TRIP-2026-1101"
        assert {item["客诉ID"] for item in view["documents"]} == {3, 4}

    def test_manual_mixed_request_is_filtered(self, svc):
        """即使历史取证单里混入了别的车次，承运人视图也只返回本趟。"""
        store.rows("evidence_request").append({
            "id": 99, "status": "待承运", "pending": True, "abnormal": False,
            "请求单号": "EVID-2026-099", "取证类型": "行程异议回执",
            "车次": "TRIP-2026-1101", "承运人": "顺达冷链-王师傅",
            "关联发运单": 1, "关联客诉": "3,5", "申请客服": "客服-林主管",
        })
        view = svc.carrier_view(99)
        assert view["ok"]
        assert [item["客诉ID"] for item in view["documents"]] == [3]
        assert view["excluded_count"] == 1


class TestResubmissionIsIdempotent:
    def _receipt_ids(self, complaint_id):
        return [
            row["请求单号"] for row in store.rows("evidence_request")
            if str(complaint_id) in str(row.get("关联客诉", "")).split(",")
        ]

    def test_resubmitting_same_complaint_reuses_receipt(self, svc):
        first = svc.create_trip_receipt([4])
        assert first["ok"] and not first["reused"]
        number = first["request_no"]

        second = svc.create_trip_receipt([4])
        assert second["ok"]
        assert second["reused"] is True
        assert second["request_no"] == number
        assert self._receipt_ids(4) == [number]

    def test_mixed_resubmission_only_creates_missing(self, svc):
        first = svc.create_trip_receipt([4])
        second = svc.create_trip_receipt([4, 6])
        assert second["ok"]
        assert second["request_no"] != first["request_no"]
        assert first["request_no"] not in self._receipt_ids(6)
        assert second["request"]["关联客诉"] == "6"

    def test_progress_finds_actual_receipt_number(self, svc):
        created = svc.create_trip_receipt([6])
        progress = svc.progress(6)
        assert progress["ok"]
        assert progress["request_no"] == created["request_no"]


class TestCarrierReturnAndSupplement:
    def test_return_requires_all_items(self, svc):
        created = svc.create_trip_receipt([4, 6])
        request_id = created["request"]["id"]

        partial = svc.return_results(request_id, [
            {"关联客诉": 6, "签收状态": "已签收", "实际签收时间": "2026-11-20"},
        ])
        assert not partial["ok"]
        assert "缺少" in partial["message"]

        full = svc.return_results(request_id, [
            {"关联客诉": 4, "签收状态": "无签收凭据"},
            {"关联客诉": 6, "签收状态": "已签收", "实际签收时间": "2026-11-20"},
        ])
        assert full["ok"], full["message"]
        assert full["request"]["status"] == "待补证"

    def test_return_rejects_extra_complaint(self, svc):
        created = svc.create_trip_receipt([6])
        result = svc.return_results(created["request"]["id"], [
            {"关联客诉": 6, "签收状态": "已签收", "实际签收时间": "2026-11-20"},
            {"关联客诉": 4, "签收状态": "已签收", "实际签收时间": "2026-11-20"},
        ])
        assert not result["ok"]
        assert "不属于" in result["message"]

    def test_signed_requires_actual_time(self, svc):
        created = svc.create_trip_receipt([6])
        result = svc.return_results(created["request"]["id"], [
            {"关联客诉": 6, "签收状态": "已签收"},
        ])
        assert not result["ok"]
        assert "实际签收时间" in result["message"]

    def test_missing_receipt_stays_pending_then_retry_completes(self, svc):
        created = svc.create_trip_receipt([3, 4])
        request_id = created["request"]["id"]
        returned = svc.return_results(request_id, [
            {"关联客诉": 3, "签收状态": "已签收", "实际签收时间": "2026-11-18"},
            {"关联客诉": 4, "签收状态": "无签收凭据"},
        ])
        assert returned["ok"]
        assert returned["request"]["status"] == "待补证"

        progress_a = svc.progress(3)
        assert progress_a["status"] == "待补证"
        assert "补齐签收凭据" in progress_a["next_step"]

        blocked = svc.retry_request(request_id, {})
        assert not blocked["ok"]
        assert svc.progress(4)["status"] == "待补证"

        retried = svc.retry_request(request_id, [
            {"关联客诉": 4, "签收状态": "已签收", "实际签收时间": "2026-11-21"},
        ])
        assert retried["ok"], retried["message"]
        assert retried["request"]["status"] == "已完成"
        progress_b = svc.progress(4)
        assert progress_b["status"] == "已完成"
        result_b = next(item for item in progress_b["results"] if item["关联客诉"] == 4)
        assert result_b["实际签收时间"] == "2026-11-21"
        assert "回查" in progress_b["next_step"]

    def test_hijacked_trip_marks_not_this_trip(self, svc):
        created = svc.create_trip_receipt([3])
        returned = svc.return_results(created["request"]["id"], [
            {"关联客诉": 3, "签收状态": "不属本车次"},
        ])
        assert returned["ok"]
        result = svc.progress(3)["results"][0]
        assert result["签收状态"] == "不属本车次"
        assert "另行补证" in result["下一步"]

    def test_unconfirmed_or_unauthorized_shipment_cannot_open_request(self, svc):
        complaint = store.find("customer_fb", 2)
        complaint.update({"status": "已确认", "投诉类型": "迟到投诉", "车次": "TRIP-2026-1115", "关联发运单": 2})
        result = svc.create_trip_receipt([2])
        assert not result["ok"]
        assert "未确认" in result["message"]

        store.find("shipment_honey", 2)["status"] = "已确认"
        result = svc.create_trip_receipt([2])
        assert not result["ok"]
        assert "承运人尚未授权" in result["message"]


class TestSupplementEntry:
    def test_shortage_complaint_has_own_entry(self, svc):
        result = svc.create_supplement(6)
        assert result["ok"], result["message"]
        assert result["request"]["取证类型"] == "缺件补证"
        assert result["request"]["关联客诉"] == "6"

    def test_late_complaint_rejected_from_supplement(self, svc):
        result = svc.create_supplement(3)
        assert not result["ok"]
        assert "行程异议回执" in result["message"]

    def test_wrong_truck_complaint_uses_supplement(self, svc):
        store.find("customer_fb", 5)["投诉类型"] = "改车号投诉"
        result = svc.create_supplement(5)
        assert result["ok"], result["message"]
        assert result["request"]["取证类型"] == "改车号补证"

    def test_completed_conclusion_can_be_queried(self, svc):
        created = svc.create_trip_receipt([6])
        svc.return_results(created["request"]["id"], [
            {"关联客诉": 6, "签收状态": "已签收", "实际签收时间": "2026-11-20"},
        ])
        progress = svc.progress(request_no=created["request_no"])
        assert progress["status"] == "已完成"
        assert progress["results"][0]["核对结论"]
        assert progress["results"][0]["实际签收时间"] == "2026-11-20"

    def test_wrong_truck_can_be_rerouted_after_carrier_marks_it(self, svc):
        # 迟到投诉按 A/B 同车次建单，承运人核对发现客诉 3 实际走另一台车
        created = svc.create_trip_receipt([3, 4])
        svc.return_results(created["request"]["id"], [
            {"关联客诉": 3, "签收状态": "不属本车次"},
            {"关联客诉": 4, "签收状态": "已签收", "实际签收时间": "2026-11-20"},
        ])
        assert "按实际车次改派补证" in svc.available_actions(3)["actions"]

        rerouted = svc.create_supplement(3, new_trip="TRIP-2026-1102", reroute=True)
        assert rerouted["ok"], rerouted["message"]
        assert rerouted["request"]["取证类型"] == "改车号补证"
        assert rerouted["request"]["车次"] == "TRIP-2026-1102"
        assert store.find("customer_fb", 3)["车次"] == "TRIP-2026-1102"
        # 原取证单只剩客诉 4，且已完成
        original = store.find("evidence_request", created["request"]["id"])
        assert original["关联客诉"] == "4"
        assert original["status"] == "已完成"

    def test_available_actions_track_request_state(self, svc):
        assert "发起补证" in svc.available_actions(6)["actions"]
        created = svc.create_trip_receipt([6])
        assert "补齐签收凭据" in svc.available_actions(6)["actions"] or "查看取证进度" in svc.available_actions(6)["actions"]
        svc.return_results(created["request"]["id"], [
            {"关联客诉": 6, "签收状态": "已签收", "实际签收时间": "2026-11-20"},
        ])
        actions = svc.available_actions(6)["actions"]
        assert "回查承运结论" in actions


class TestEvidenceApi:
    def test_lists_transport_complaints(self):
        payload = evidence_api.list_transport_complaints()
        ids = {row["id"] for row in payload["items"]}
        assert {3, 4, 5, 6}.issubset(ids)
        assert "TRIP-2026-1101" in payload["trips"]

    def test_batch_and_progress(self):
        from app.routers.evidence import TripReceiptPayload

        created = evidence_api.create_trip_receipt(TripReceiptPayload(complaint_ids=[4, 6]))
        assert created["ok"], created["message"]
        number = created["request_no"]

        progress = evidence_api.progress(request_no=number)
        assert progress["ok"]
        assert progress["status"] == "待承运"

        carrier = evidence_api.carrier_view(created["request"]["id"])
        assert carrier["shipment"]["车次"] == "TRIP-2026-1101"

    def test_records_lists_accepted_evidence(self):
        from app.routers.evidence import ResultItem, ReturnPayload, TripReceiptPayload

        created = evidence_api.create_trip_receipt(TripReceiptPayload(complaint_ids=[3]))
        evidence_api.return_results(created["request"]["id"], ReturnPayload(results=[
            ResultItem(complaint_id=3, sign_status="已签收", actual_time="2026-11-18"),
        ]))
        payload = evidence_api.records()
        assert payload["total"] >= 1
        first = payload["items"][0]
        assert {"取证单号", "签收状态", "核对结论", "客服可做"} <= set(first)

    def test_generic_module_routes_unchanged(self):
        assert service_for("customer_fb") is not None
        entry, missing = service_for("customer_fb").create_entry({
            "客诉内容": "测试投诉", "涉及批次": "TRAC-1-1-1",
            "处理进展": "调查中", "关联溯源": 1,
        })
        assert entry is not None and not missing
