"""H1·H2·M1 직접 검증."""
import os, tempfile, json
os.environ["BATON_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "v.db")
from server.orchestrator import db, minimize, mandate, audit
db.init_db()

print("=== H1: minimize 가 리스트 안을 보는가 ===")
scope = {"agents": ["bank-a"], "fields": {"bank-a": sorted(minimize.AGENT_FIELD_SCOPES["bank-a"])}}
payload = {"damage_detail": [{"resident_registration_number": "910417-1234567", "메모": "주민번호 실림"}],
           "victim_name": "홍길동"}
out = minimize.filter_payload(payload, agent_id="bank-a", session_id="s1", consent_scope=scope)
print("  통과 payload:", json.dumps(out, ensure_ascii=False))
print("  주민번호가 은행A로 나갔는가:", "910417-1234567" in json.dumps(out, ensure_ascii=False))
ev = [e for e in audit.list_events(session_id="s1") if e.type == audit.FIELD_BLOCKED]
print("  FIELD_BLOCKED 이벤트 수:", len(ev))
print("  주민번호가 credit-guard 전용 범위인가:",
      "resident_registration_number" in minimize.AGENT_FIELD_SCOPES["credit-guard"],
      "/ bank-a 범위에 있는가:", "resident_registration_number" in minimize.AGENT_FIELD_SCOPES["bank-a"])

print("\n=== H2: 위임장이 세션을 대조하는가 ===")
m = mandate.issue_mandate(session_id="s-피해자A", agent_ids=["bank-a"], actions=["file_relief_claim"])
try:
    mandate.verify_mandate(m.id, agent_id="bank-a", action="file_relief_claim")
    print("  다른 세션 호출자가 이 위임장으로 통과했는가: True (세션 인자가 시그니처에 없음)")
except Exception as e:
    print("  차단됨:", e)
import inspect
print("  verify_mandate 시그니처:", str(inspect.signature(mandate.verify_mandate)))

print("\n=== M1: scope 가 (에이전트,행위) 짝을 지키는가 ===")
m2 = mandate.issue_mandate(session_id="s2", agent_ids=["bank-a", "fss-relief"],
                           actions=["file_relief_claim", "draft_relief_application"])
try:
    mandate.verify_mandate(m2.id, agent_id="fss-relief", action="file_relief_claim")
    print("  금감원에게 '피해구제 신청 접수' 실행이 승인되는가: True  ← 발급한 적 없는 조합")
except Exception as e:
    print("  차단됨:", e)
