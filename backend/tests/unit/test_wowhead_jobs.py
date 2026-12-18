"""Wowhead 异步查询登记簿（app.wowhead.jobs）单元测试。

不起浏览器：查询函数全部打桩。登记簿行为（提交 / 查询 / FIFO 淘汰）用空执行器
隔离线程时序；``_run`` 的状态流转直接同步调用真实实现；最后保留一条真实线程
端到端用例证明 submit 后 get 能读到最终结果。
"""

from __future__ import annotations

import time

import pytest

from app.wowhead import jobs, wowhead

_REAL_RUN = jobs._run


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    """每个用例独立登记簿，避免跨用例残留。"""
    monkeypatch.setattr(jobs, "_queries", {})


def _make_job(kind: str = "mount", query: str = "无敌") -> jobs.WowheadQuery:
    return jobs.WowheadQuery(
        query_id="q1", kind=kind, query=query, started_at="2026-01-01T00:00:00"
    )


def _stub_all_searches(monkeypatch: pytest.MonkeyPatch, result: object) -> list[str]:
    """三个查询入口打到同一个桩并记录被调用的查询词。"""
    calls: list[str] = []

    def fake_search(query: str) -> object:
        calls.append(query)
        if isinstance(result, Exception):
            raise result
        return result

    for name in ("search_mount", "search_pet", "search_npc"):
        monkeypatch.setattr(wowhead, name, fake_search)
    return calls


def test_submit_registers_entry_and_get_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    """submit 立即返回登记条目（pending），get 按 ID 取回同一对象，to_dict 可序列化。"""
    monkeypatch.setattr(jobs, "_run", lambda job: None)

    job = jobs.submit("mount", "无敌")

    assert jobs.get(job.query_id) is job
    assert jobs.get("missing") is None
    assert job.to_dict() == {
        "query_id": job.query_id,
        "kind": "mount",
        "query": "无敌",
        "status": "pending",
        "result": None,
        "error": None,
        "started_at": job.started_at,
        "finished_at": None,
        "elapsed_ms": None,
    }
    assert job.started_at


def test_submit_evicts_oldest_beyond_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """登记簿最多保留 50 条，超出按先入先出淘汰。"""
    monkeypatch.setattr(jobs, "_run", lambda job: None)

    submitted = [jobs.submit("mount", f"坐骑{i}") for i in range(jobs._MAX_QUERIES + 1)]

    assert jobs.get(submitted[0].query_id) is None
    assert all(jobs.get(job.query_id) is job for job in submitted[1:])
    assert len(jobs._queries) == jobs._MAX_QUERIES


@pytest.mark.parametrize("kind", ["mount", "pet", "npc"])
def test_run_dispatches_by_kind_and_records_success(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """按 kind 分发到对应查询入口；成功时记录结果、耗时与完成时间。"""
    calls = _stub_all_searches(monkeypatch, {"name_zh": "无敌"})
    job = _make_job(kind)

    _REAL_RUN(job)

    assert calls == ["无敌"]
    assert job.status == "succeeded"
    assert job.error is None
    assert job.result == {"name_zh": "无敌"}
    assert isinstance(job.elapsed_ms, int)
    assert job.finished_at


def test_run_error_result_marks_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """查询函数以 ``error`` 键表达业务失败：状态 failed、error 取该值。"""
    _stub_all_searches(monkeypatch, {"error": "未找到匹配坐骑"})
    job = _make_job()

    _REAL_RUN(job)

    assert job.status == "failed"
    assert job.error == "未找到匹配坐骑"
    assert job.result == {"error": "未找到匹配坐骑"}


def test_run_non_dict_result_wrapped_as_raw(monkeypatch: pytest.MonkeyPatch) -> None:
    """非字典结果包成 ``{"raw": ...}``，保证 to_dict 形状稳定。"""
    _stub_all_searches(monkeypatch, "plain text")
    job = _make_job()

    _REAL_RUN(job)

    assert job.status == "succeeded"
    assert job.result == {"raw": "plain text"}


def test_run_exception_marks_failed_with_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """查询进程抛异常时转为 failed，错误文案带异常信息，结果留空。"""
    _stub_all_searches(monkeypatch, RuntimeError("browser crashed"))
    job = _make_job()

    _REAL_RUN(job)

    assert job.status == "failed"
    assert job.error == "查询异常：browser crashed"
    assert job.result is None
    assert job.elapsed_ms is not None


def test_submit_runs_query_in_background(monkeypatch: pytest.MonkeyPatch) -> None:
    """submit 返回后查询在后台线程完成；get 读到的是同一个最终对象。"""
    _stub_all_searches(monkeypatch, {"name_zh": "无敌"})

    job = jobs.submit("mount", "无敌")
    deadline = time.monotonic() + 5.0
    while job.status in ("pending", "running"):
        assert time.monotonic() < deadline, "后台查询超时未结束"
        time.sleep(0.01)

    assert jobs.get(job.query_id) is job
    assert job.status == "succeeded"
    assert job.result == {"name_zh": "无敌"}
