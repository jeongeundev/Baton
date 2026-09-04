"""web 이 믿는 계약을 서버 응답 스냅샷으로 고정한다.

web 픽스처를 손으로 쓰면 서버 응답이 바뀌어도 프론트 테스트는 초록불이고 화면만 죽는다 —
task 6 이 정확히 그렇게 끝났다. 그래서 여기서 심사자 여정을 한 번 돌며 실제 응답 본문을
`web/src/fixtures/` 에 남기고, 이후 실행에서는 그 파일과 **구조**(키·타입)만 대조한다.
값은 UUID·타임스탬프·소요시간처럼 실행마다 달라지므로 비교 대상이 아니다.

갱신: BATON_WRITE_WEB_FIXTURES=1 .venv/bin/python -m pytest server/tests/test_web_contract.py -q -s
"""

import asyncio
import json
import os
from dataclasses import asdict
from pathlib import Path

import pytest

from server.orchestrator import audit

# 여정과 fake LLM 주입은 test_journey 의 것을 그대로 쓴다 — 캡처가 실제 여정과 갈라지면
# 스냅샷은 계약이 아니라 이 파일만의 픽션이 된다.
from server.tests.test_journey import BASE_URL, FRAUD_TYPE, client  # noqa: F401

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "web" / "src" / "fixtures"
WRITE_ENV = "BATON_WRITE_WEB_FIXTURES"


def shape(value):
    """값을 지우고 키·타입 골격만 남긴다.

    리스트는 원소 shape 의 중복 제거·정렬된 리스트가 된다. 첫 원소만 보면 inbox 처럼 항목
    타입마다 키가 다른 응답에서 계약의 대부분을 놓치고, 정렬해 두면 병렬 디스패치로 works
    순서가 흔들려도 실패하지 않는다.
    """
    if isinstance(value, dict):
        return {key: shape(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        unique: list = []
        for item in (shape(item) for item in value):
            if item not in unique:
                unique.append(item)
        return sorted(unique, key=_sort_key)
    if value is None:
        return "null"
    return type(value).__name__


def check(name: str, payload) -> None:
    """픽스처와 shape 를 대조한다. 갱신 모드에서는 shape 가 달라진 파일만 덮어쓴다."""
    path = FIXTURE_DIR / name
    actual = shape(payload)
    stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    if not os.environ.get(WRITE_ENV):
        assert path.exists(), f"픽스처가 없다: {name} — {WRITE_ENV}=1 로 생성하라"
        assert shape(stored) == actual, (
            f"{name} 의 응답 구조가 픽스처와 다르다.\n"
            f"달라진 경로: {_changed_paths(shape(stored), actual)}"
        )
        return

    if stored is not None and shape(stored) == actual:
        # 값만 달라진 파일까지 다시 쓰면 "무엇이 바뀌었는지"가 노이즈에 묻힌다
        return
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if stored is None:
        print(f"[fixture] {name} 신규")
        return
    print(f"[fixture] {name} 갱신 — {', '.join(_changed_paths(shape(stored), actual))}")


def _sort_key(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _flatten(value, prefix: str = "") -> dict[str, str]:
    """shape 를 '경로 → 타입' 으로 편다 — 달라진 곳을 이름으로 말하기 위해서다."""
    if isinstance(value, dict):
        if not value:
            return {prefix or ".": "{}"}
        flat: dict[str, str] = {}
        for key, item in value.items():
            flat.update(_flatten(item, f"{prefix}.{key}" if prefix else key))
        return flat
    if isinstance(value, list):
        if not value:
            return {prefix or ".": "[]"}
        flat = {}
        for index, item in enumerate(value):
            flat.update(_flatten(item, f"{prefix}[{index}]"))
        return flat
    return {prefix or ".": value}


def _changed_paths(before, after) -> list[str]:
    old, new = _flatten(before), _flatten(after)
    return sorted(
        f"{path}: {old.get(path, '없음')} → {new.get(path, '없음')}"
        for path in set(old) | set(new)
        if old.get(path) != new.get(path)
    )


async def _poll(client, session_id: str, done):
    for _ in range(300):
        works = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
        if done([item for item in works if item["kind"] == "delegation"]):
            return works
        await asyncio.sleep(0.01)
    pytest.fail("위임 실행이 끝나지 않았다")


async def test_web_fixtures_match_server_responses(client):
    # 네트워크 개요는 세션보다 먼저다 — 심사자가 세션 없이 보는 첫 화면이기 때문이다
    check("network.json", (await client.get("/network")).json())

    started = await client.post("/sessions")
    assert started.status_code == 201
    session_id = started.json()["session_id"]
    check("started-session.json", started.json())
    check("session.json", (await client.get(f"/sessions/{session_id}")).json())

    assert (await client.post(f"/sessions/{session_id}/diagnosis")).status_code == 200
    check("diagnosis.json", (await client.get(f"/sessions/{session_id}/diagnosis")).json())

    before = await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")
    assert {item["step_id"]: item["code"] for item in before.json()["skipped"]}[
        "identity_block"
    ] == "not_found"
    check("consent-card-before-registration.json", before.json())

    rejected = await client.post(
        f"/sessions/{session_id}/registry", json={"card_url": "https://untrusted.example/agent"}
    )
    assert rejected.status_code == 422
    check("registration-rejected.json", rejected.json())

    registered = await client.post(
        f"/sessions/{session_id}/registry", json={"card_url": f"{BASE_URL}/agents/credit-guard"}
    )
    assert registered.status_code == 201
    check(
        "network-after-registration.json",
        (await client.get(f"/network?session_id={session_id}")).json(),
    )
    check("registry.json", (await client.get(f"/sessions/{session_id}/registry")).json())

    consent_card = await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")
    assert len(consent_card.json()["steps"]) == 4
    check("consent-card.json", consent_card.json())

    check("inbox-consent.json", (await client.get(f"/sessions/{session_id}/inbox")).json())
    granted = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency", json={"choice": FRAUD_TYPE}
    )
    assert granted.status_code == 201
    check("granted-consent.json", granted.json())

    check("inbox-mandate.json", (await client.get(f"/sessions/{session_id}/inbox")).json())
    issued = await client.post(f"/sessions/{session_id}/mandate")
    assert issued.status_code == 201
    check("issued-mandate.json", issued.json())

    dispatched = await client.post(f"/sessions/{session_id}/dispatch")
    assert dispatched.status_code == 202
    check("dispatch-started.json", dispatched.json())

    works = await _poll(
        client,
        session_id,
        lambda items: len(items) == 4 and all(item["status"] != "in_progress" for item in items),
    )
    waiting = next(item for item in works if item["status"] == "awaiting_input")
    check("works-awaiting-input.json", {"items": works})
    inbox = (await client.get(f"/sessions/{session_id}/inbox")).json()
    assert any(item["type"] == "input_required" for item in inbox["items"])
    check("inbox-input-required.json", inbox)

    resumed = await client.post(
        f"/sessions/{session_id}/works/{waiting['id']}/resume", json={"approve": True}
    )
    assert resumed.status_code == 202
    works = await _poll(
        client,
        session_id,
        lambda items: len(items) == 4 and all(item["status"] == "filed" for item in items),
    )
    check("works-completed.json", {"items": works})
    check("inbox-completed.json", (await client.get(f"/sessions/{session_id}/inbox")).json())

    requests = (await client.get(f"/sessions/{session_id}/requests/bank-a")).json()
    assert requests["items"]
    check("requests.json", requests)
    check("stats.json", (await client.get(f"/sessions/{session_id}/stats/bank-a")).json())

    # GET /events 는 끝나지 않는 SSE 스트림이라 테스트가 통째로 읽을 수 없다. main.py 의
    # stream_user_events 가 각 data: 줄에 싣는 것이 정확히 asdict(AuditEvent) 이므로,
    # 같은 목록을 같은 방식으로 직렬화하면 SSE 페이로드의 계약이 그대로 고정된다.
    events = audit.list_events(session_id=session_id, since_id=0, limit=1000)
    check("events.json", [asdict(event) for event in events])

    check("meta.json", (await client.get("/meta")).json())


async def test_web_fixtures_match_account_transfer_journey(client):
    """두 번째 workflow(계좌이동)도 같은 화면 계약 위에서 도는지 캡처해 고정한다.

    사기 여정과 세션을 나누는 이유는 한 세션이 workflow 를 하나만 실행하기 때문이다
    (test_second_workflow 가 그 한계를 못박아 두었다). 진단 응답만은 두 카드가 함께 든
    같은 파일이라 여기서도 같은 이름으로 대조한다.
    """
    started = await client.post("/sessions")
    assert started.status_code == 201
    session_id = started.json()["session_id"]

    diagnosed = await client.post(f"/sessions/{session_id}/diagnosis")
    assert diagnosed.status_code == 200
    # 화면이 고르는 목록이 이것이다 — 한 프로필에서 두 workflow 가 함께 성립한다
    assert [item["card"]["workflow_id"] for item in diagnosed.json()["cards"]] == [
        "account_transfer",
        "fraud_emergency",
    ]
    check("diagnosis.json", diagnosed.json())

    consent_card = await client.get(
        f"/sessions/{session_id}/consent-card?workflow_id=account_transfer"
    )
    assert consent_card.status_code == 200
    # 선택지를 선언하지 않은 workflow — 화면에 라디오가 없어야 한다
    assert consent_card.json()["choice"] is None
    assert {item["step_id"] for item in consent_card.json()["steps"]} == {
        "terminate",
        "register",
    }
    check("transfer-consent-card.json", consent_card.json())

    granted = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=account_transfer", json={}
    )
    assert granted.status_code == 201
    check("transfer-granted-consent.json", granted.json())

    issued = await client.post(f"/sessions/{session_id}/mandate")
    assert issued.status_code == 201
    check("transfer-issued-mandate.json", issued.json())

    dispatched = await client.post(f"/sessions/{session_id}/dispatch")
    assert dispatched.status_code == 202
    check("transfer-dispatch-started.json", dispatched.json())

    works = await _poll(
        client,
        session_id,
        lambda items: len(items) == 2 and all(item["status"] == "filed" for item in items),
    )
    check("transfer-works-completed.json", {"items": works})

    # 활동 패널이 그리는 것도 SSE 로 오는 이 목록이다 (위 사기 여정 캡처와 같은 방식)
    events = audit.list_events(session_id=session_id, since_id=0, limit=1000)
    check("transfer-events.json", [asdict(event) for event in events])
