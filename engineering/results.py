"""Engineering result protocol v1: machine-readable check outcomes.

Every harness check can emit one JSON object:
{schema: xc-engineering-result-v1, check, status: PASS|FAIL|NOT_RUN,
 items: [{id, status, detail}], summary: {pass, fail, not_run}}
No stems/answers/user records ever enter a result.
"""
import json
SCHEMA="xc-engineering-result-v1"
STATUSES=("PASS","FAIL","NOT_RUN")
def make_result(check, items):
    norm=[]
    for it in items:
        status=it["status"]
        if status not in STATUSES: raise ValueError(status)
        norm.append({"id":str(it["id"]),"status":status,"detail":str(it.get("detail",""))})
    summary={s.lower():sum(1 for i in norm if i["status"]==s) for s in STATUSES}
    overall="FAIL" if summary["fail"] else ("NOT_RUN" if summary["not_run"] and not summary["pass"] else "PASS")
    return {"schema":SCHEMA,"check":check,"status":overall,"items":norm,"summary":summary}
def dump(result): return json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)
def validate_result(obj):
    assert obj.get("schema")==SCHEMA
    assert obj.get("status") in STATUSES
    for it in obj["items"]: assert it["status"] in STATUSES and it["id"]
    return True
