"""위반 #1 최소 재현 — 응답에 기산일이 없으면 무슨 일이 벌어지는가."""
import asyncio, os, tempfile
os.environ["BATON_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")

from server.orchestrator import db, dispatch
from server.orchestrator.a2a_client import AgentReply
db.init_db()

# 은행A 가 접수는 했지만 written_submission·received_at 을 주지 않은 응답
reply = AgentReply(agent_id="bank-a", skill_id="file_relief_claim", status="ok",
                   data={"accepted": True, "receipt_number": "BANKA-1"}, elapsed_ms=5)
try:
    dispatch._create_deadline_work(session_id="s1", reply=reply)
    print("A. 기산일 없음 → 예외 없이 통과")
except Exception as e:
    print(f"A. 기산일 없음 → {type(e).__name__}: {e}")

# 형식이 다른 기산일 (ISO 가 아닌 흔한 표기)
reply2 = AgentReply(agent_id="bank-a", skill_id="file_relief_claim", status="ok",
                    data={"accepted": True, "receipt_number": "BANKA-2",
                          "written_submission": {"basis_date": "2026/08/22"}}, elapsed_ms=5)
try:
    dispatch._create_deadline_work(session_id="s1", reply=reply2)
    print("B. 2026/08/22 → 예외 없이 통과")
except Exception as e:
    print(f"B. 2026/08/22 → {type(e).__name__}: {e}")

# gather 가 예외를 전파하는가 (dispatch_all:140 과 같은 형태)
async def ok(): await asyncio.sleep(0.01); return "정상 위임"
async def boom(): raise ValueError("기산일 파싱 실패")
async def main():
    try:
        await asyncio.gather(ok(), boom())   # dispatch_all 과 동일: return_exceptions 미지정
        print("C. gather → 예외 삼킴")
    except ValueError as e:
        print(f"C. gather → 전체 중단: {e}  (동시에 돌던 '정상 위임' 결과도 함께 유실)")
asyncio.run(main())
