#!/usr/bin/env python3
"""실행 중인 Baton 서버를 외부 HTTP 인터페이스로 점검한다."""

import argparse
import asyncio
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx


AGENT_IDS = ("bank-a", "bank-b", "fss-relief", "credit-guard")
REQUIRED_MOUNTS = {"/mydata", *(f"/agents/{agent_id}" for agent_id in AGENT_IDS)}


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


def evaluate_health(response: httpx.Response) -> CheckResult:
    try:
        mounts = set(response.json().get("mounts", []))
    except (ValueError, AttributeError):
        mounts = set()
    missing = sorted(REQUIRED_MOUNTS - mounts)
    passed = response.status_code == 200 and not missing
    detail = "" if passed else f"status={response.status_code}, missing_mounts={missing}"
    return CheckResult("health", passed, detail)


def evaluate_meta(response: httpx.Response) -> CheckResult:
    passed = response.status_code == 200
    return CheckResult("meta", passed, "" if passed else f"status={response.status_code}")


def evaluate_agent_cards(
    responses: dict[str, httpx.Response], api_base: str
) -> CheckResult:
    expected_host = urlparse(api_base).netloc
    failures = []
    for agent_id, response in responses.items():
        try:
            card_url = response.json()["supportedInterfaces"][0]["url"]
            actual_host = urlparse(card_url).netloc
        except (ValueError, KeyError, IndexError, TypeError):
            actual_host = "invalid-card"
        if response.status_code != 200 or actual_host != expected_host:
            failures.append(f"{agent_id}: status={response.status_code}, host={actual_host}")
    detail = "" if not failures else (
        f"BATON_BASE_URL 이 {api_base} 와 일치하는지 확인하라 ({'; '.join(failures)})"
    )
    return CheckResult("agent-cards", not failures, detail)


def evaluate_cors(response: httpx.Response, origin: str, name: str) -> CheckResult:
    allowed = response.headers.get("access-control-allow-origin")
    passed = allowed == origin
    detail = "" if passed else (
        f"BATON_WEB_ORIGINS 에 {origin} 이 포함돼 있는지 확인하라 "
        f"(access-control-allow-origin={allowed!r})"
    )
    return CheckResult(name, passed, detail)


def evaluate_session(response: httpx.Response, origin: str) -> tuple[CheckResult, str | None]:
    cors = evaluate_cors(response, origin, "cors-request")
    try:
        session_id = response.json().get("session_id")
    except (ValueError, AttributeError):
        session_id = None
    passed = response.status_code == 201 and cors.passed and isinstance(session_id, str)
    detail = cors.detail if not cors.passed else (
        "" if passed else f"POST /sessions status={response.status_code}, session_id={session_id!r}"
    )
    return CheckResult("cors-request", passed, detail), session_id


def evaluate_sse(status_code: int, first_chunk: bytes | None, error: str = "") -> CheckResult:
    passed = status_code == 200 and bool(first_chunk)
    detail = "" if passed else (
        "SSE 첫 이벤트 바이트가 타임아웃 안에 도착하는지 프록시 버퍼링을 확인하라"
        + (f" ({error})" if error else "")
    )
    return CheckResult("sse", passed, detail)


async def _first_sse_chunk(
    client: httpx.AsyncClient, session_id: str, timeout: float
) -> tuple[int, bytes | None, str]:
    try:
        async with asyncio.timeout(timeout):
            async with client.stream("GET", f"/sessions/{session_id}/events") as response:
                async for chunk in response.aiter_raw():
                    if chunk:
                        return response.status_code, chunk, ""
                return response.status_code, None, "empty stream"
    except TimeoutError:
        return 0, None, f"timeout={timeout}s"
    except httpx.HTTPError as error:
        return 0, None, str(error)


async def verify(
    client: httpx.AsyncClient,
    api_base: str,
    origin: str,
    *,
    sse_timeout: float = 5.0,
) -> list[CheckResult]:
    health = evaluate_health(await client.get("/health"))
    meta = evaluate_meta(await client.get("/meta"))
    cards = {
        agent_id: await client.get(f"/agents/{agent_id}/.well-known/agent-card.json")
        for agent_id in AGENT_IDS
    }
    agent_cards = evaluate_agent_cards(cards, api_base)
    preflight_response = await client.options(
        "/sessions",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
        },
    )
    cors_preflight = evaluate_cors(preflight_response, origin, "cors-preflight")
    session_response = await client.post("/sessions", headers={"Origin": origin})
    cors_request, session_id = evaluate_session(session_response, origin)
    if session_id is None:
        sse = evaluate_sse(0, None, "POST /sessions 응답에 session_id 없음")
    else:
        status, chunk, error = await _first_sse_chunk(client, session_id, sse_timeout)
        sse = evaluate_sse(status, chunk, error)
    return [health, meta, agent_cards, cors_preflight, cors_request, sse]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("api_base", help="Baton 서버 기준 URL")
    parser.add_argument("--origin", required=True, help="허용할 web 오리진")
    parser.add_argument("--sse-timeout", type=float, default=5.0)
    return parser


async def _main() -> int:
    args = _parser().parse_args()
    api_base = args.api_base.rstrip("/")
    async with httpx.AsyncClient(base_url=api_base, timeout=10.0) as client:
        try:
            results = await verify(
                client, api_base, args.origin.rstrip("/"), sse_timeout=args.sse_timeout
            )
        except httpx.HTTPError as error:
            print(f"FAIL network — 서버 URL과 네트워크 상태를 확인하라 ({error})")
            return 1
    for result in results:
        suffix = f" — {result.detail}" if result.detail else ""
        print(f"{'PASS' if result.passed else 'FAIL'} {result.name}{suffix}")
    return 0 if all(result.passed for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
