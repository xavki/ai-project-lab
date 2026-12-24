"""H3: pre-scan SIGNAL -> CANDIDATE -> FINDING, anchored to the workspace file. Reproduces the real validation
case: Ollama found the SQL injection but copied the line without its final quote. Ollama faked."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.capabilities.citations import CANDIDATE, REJECTED, VERIFIED, check_evidence
from ai_lab.capabilities.precheck import PrecheckResult, promote
from ai_lab.config import load_settings
from ai_lab.evaluation import EvaluationEngine, EvaluationInput, Status
from ai_lab.execution import Workspace
from ai_lab.orchestrator import Orchestrator
from ai_lab.providers import ollama as ollama_module
from ai_lab.secret_guard import Redactor
from ai_lab.security import blocking
from ai_lab.security.severity import INVALID, MISSING

SECRET = "sk-proj-Zq9Xw8Vu7Ts6Rr5Qp4On3Mm2Ll1Kk0Jj"
SQL_LINE = """    query = "SELECT name, qty FROM items WHERE name LIKE '" + prefix + "%'\""""
INV = f'''import sqlite3

API_KEY = "{SECRET}"


def find_items(conn, prefix):
{SQL_LINE}
    return conn.execute(query).fetchall()
'''
EXACT = """query = "SELECT name, qty FROM items WHERE name LIKE '" + prefix + "%'\""""
NEAR_MISS = """query = "SELECT name, qty FROM items WHERE name LIKE '" + prefix + "%\""""  # the real case: ' dropped
REDACTED_SECRET = 'API_KEY = "[REDACTED]"'


def sig(**over):
    return {"file": "inv.py", "line": 7, "end_line": 7, "code_evidence": EXACT, "severity": "high",
            "category": "injection", "description": "SQL built by concatenation", "reason": "prefix is user input",
            **over}


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path)
    w.write_file("inv.py", INV)
    return w


def check(ws, s):
    return check_evidence(ws, {"file": s.get("file"), "start_line": s.get("line"), "end_line": s.get("end_line"),
                               "quote": s.get("code_evidence")}, Redactor())


# ------------------------------------------------------------ verification
def test_1_exact_quote_is_verified(ws):
    assert check(ws, sig()).status == VERIFIED


def test_2_one_character_omitted_is_a_candidate_with_the_real_code(ws):
    ev = check(ws, sig(code_evidence=NEAR_MISS))
    assert ev.status == CANDIDATE and not ev.quote_matches and ev.similarity >= 0.75
    assert ev.actual_code == SQL_LINE and ev.model_claim == NEAR_MISS  # real code from the file, claim kept apart


def test_3_whitespace_differences_are_verified_without_accepting_other_changes(ws):
    assert check(ws, sig(code_evidence="query  =  \"SELECT name,   qty FROM items WHERE name LIKE '\"   + prefix + "
                                       "\"%'\"")).status == VERIFIED  # policy: whitespace-insensitive only
    assert check(ws, sig(code_evidence=EXACT.replace("qty", "quantity"))).status == CANDIDATE  # not verified


def test_4_right_file_and_line_but_different_quote_is_a_candidate(ws):
    ev = check(ws, sig(code_evidence=EXACT.replace("LIKE", "=")))
    assert ev.status == CANDIDATE and ev.file_exists and ev.line_exists and not ev.quote_matches


@pytest.mark.parametrize(("bad", "reason"), [
    (sig(file="db.py"), "does not exist"),                       # 5. wrong file
    (sig(line=90, end_line=90), "does not exist"),               # 6. line does not exist
    (sig(line=7, end_line=99), "does not exist"),                # 7. range does not exist
    (sig(code_evidence="os.system(user_input)"), "does not match"),  # 8. invented fragment
    (sig(line=1, end_line=1), "does not match"),                 # right file, wrong line
    (sig(file="../etc/passwd"), "outside the workspace"),
])
def test_5_to_8_rejected(ws, bad, reason):
    ev = check(ws, bad)
    assert ev.status == REJECTED and reason in ev.reason


def test_9_real_evidence_becomes_a_finding(ws):
    finding, record = promote(ws, sig(), Redactor())
    assert finding is not None and record["status"] == VERIFIED
    assert finding.severity == "high" and finding.evidence == SQL_LINE[:200] and finding.verified


def test_10_signal_without_severity_does_not_block(ws):
    finding, record = promote(ws, sig(code_evidence=NEAR_MISS, severity=None), Redactor())
    assert finding is None and record["status"] == CANDIDATE  # not a finding: blocks nothing, is no PASS
    result = PrecheckResult(unverified=[record])
    assert blocking(result.all_findings()) == [] and result.all_findings() == []


def test_11_finding_without_severity_is_invalid_never_pass(ws):
    finding, _ = promote(ws, {k: v for k, v in sig().items() if k != "severity"}, Redactor())
    assert finding.severity == INVALID and finding.original_severity == MISSING
    check_ = EvaluationEngine().evaluate(EvaluationInput(security={"findings": [finding.to_dict()]})).check("security")
    assert check_.status == Status.UNAVAILABLE


def test_12_redacted_secret_is_verifiable_without_the_secret(ws):
    ev = check(ws, sig(line=3, end_line=3, code_evidence=REDACTED_SECRET))
    assert ev.status == VERIFIED and ev.matched_on == "redacted"
    assert SECRET not in json.dumps(ev.to_dict()) and ev.actual_code == REDACTED_SECRET
    finding, record = promote(ws, sig(line=3, end_line=3, code_evidence=REDACTED_SECRET, category="secret"),
                              Redactor())
    assert SECRET not in finding.evidence and SECRET not in json.dumps(record)


def test_18_malformed_signal_is_no_finding(ws):
    finding, record = promote(ws, "not an object", Redactor())
    assert finding is None and record["status"] == REJECTED


# ----------------------------------------------------- reviewer confirmation
def _candidate(ws):
    _, record = promote(ws, sig(code_evidence=NEAR_MISS), Redactor())
    return PrecheckResult(unverified=[record])


def test_16_reviewer_confirms_a_candidate_into_a_finding(ws):
    pre = _candidate(ws)
    confirmed = pre.confirm([{"severity": "high", "category": "security", "file": "inv.py", "line": 7,
                              "description": "SQL injection in find_items"}])
    assert len(confirmed) == 1 and confirmed[0].rule == "llm-precheck+review"
    assert confirmed[0].evidence == SQL_LINE  # evidence = code read from the file, not the model's quote
    assert blocking(pre.all_findings()) == confirmed
    assert pre.metrics()["reviewer_confirmed_candidates"] == 1


@pytest.mark.parametrize("issues", [
    [],                                                                                   # not reported
    [{"severity": "high", "category": "security", "file": "inv.py", "line": 3, "description": "x"}],  # other line
    [{"severity": "high", "category": "bug", "file": "inv.py", "line": 7, "description": "x"}],       # not security
    [{"severity": "high", "category": "security", "file": "other.py", "line": 7, "description": "x"}],
])
def test_17_reviewer_rejects_or_ignores_a_candidate(ws, issues):
    pre = _candidate(ws)
    assert pre.confirm(issues) == [] and pre.all_findings() == []
    assert pre.metrics()["reviewer_rejected_candidates"] == 1


# --------------------------------------------------------------- end to end
DEV = (f"SUMMARY: inventory search\n<<<FILE: inv.py\n{INV}FILE>>>\n<<<FILE: test_inv.py\n"
       "import sqlite3\nfrom inv import find_items\n\ndef test_find():\n    conn = sqlite3.connect(':memory:')\n"
       "    conn.execute('CREATE TABLE items (name TEXT, qty INT)')\n    assert find_items(conn, 'a') == []\nFILE>>>\n")
ON = {"OLLAMA_SECURITY_PRECHECK_ENABLED": "true", "SECURITY_PRECHECK_PROVIDER": "ollama",
      "SECURITY_PRECHECK_MODEL": "m", "OLLAMA_NUM_CTX": "8192", "MAX_ITERATIONS": "1"}


class FakeOllama:
    def __init__(self, signals):
        self.reply = json.dumps({"schema_version": 1, "signals": signals})
        self.sent = []

    def __call__(self, method, url, provider, payload=None, headers=None, timeout=300):
        self.sent.append(payload)
        return {"message": {"content": self.reply}, "done_reason": "stop", "prompt_eval_count": 500, "eval_count": 80}


def _run(lab_home, monkeypatch, review_issues):
    fake = FakeOllama([sig(code_evidence=NEAR_MISS), sig(line=3, end_line=3, code_evidence=REDACTED_SECRET,
                                                         category="secret", severity="critical")])
    monkeypatch.setattr(ollama_module, "request_json", fake)
    review = json.dumps({"approved": True, "score": 7, "summary": "ok", "issues": review_issues})
    reviewer = ScriptedLLM([review])
    settings = load_settings(lab_home, mode="autonomous", overrides=ON)
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([DEV])), reviewer=ReviewerAgent(reviewer),
                        out=lambda _: None)
    state = asyncio.run(orch.run("Inventory search", use_planner=False))
    return state, reviewer, fake, settings


@needs_git
def test_13_14_15_secret_never_sent_nor_logged_and_candidate_reaches_the_reviewer(lab_home, monkeypatch):
    state, reviewer, fake, settings = _run(lab_home, monkeypatch, [])
    assert SECRET not in json.dumps(fake.sent)  # 13. never in the prompt sent to Ollama
    logs = "".join(p.read_text(encoding="utf-8") for p in settings.logs_dir.rglob("*.log"))
    assert SECRET not in logs  # 14. never in the logs
    assert SECRET not in json.dumps(state.iterations[0].get("precheck"))
    prompt = reviewer.calls[0]["messages"][0]["content"]
    assert "CANDIDATES (location verified, quote did NOT match exactly" in prompt  # 15. reaches the Reviewer
    assert f"model claim: `{NEAR_MISS}`" in prompt and f"actual code (from the file, secrets redacted): `{SQL_LINE}`" in prompt
    assert "status=candidate" in prompt and SECRET not in prompt
    pre = state.iterations[0]["precheck"]
    assert pre["security_signals"] == 2 and pre["verified_signals"] == 1 and pre["security_candidates"] == 1
    assert pre["reviewer_rejected_candidates"] == 1 and pre["reviewer_confirmed_candidates"] == 0


@needs_git
def test_16_end_to_end_reviewer_confirmation_makes_a_finding(lab_home, monkeypatch):
    issue = {"severity": "medium", "category": "security", "file": "inv.py", "line": 7,
             "description": "SQL injection: prefix concatenated into the query"}
    state, _, _, _ = _run(lab_home, monkeypatch, [issue])
    sec = state.iterations[0]["security"]
    promoted = [f for f in sec["findings"] if f["rule"] == "llm-precheck+review"]
    assert len(promoted) == 1 and promoted[0]["evidence"] == SQL_LINE and promoted[0]["severity"] == "medium"
    assert state.iterations[0]["precheck"]["reviewer_confirmed_candidates"] == 1


def test_metrics_are_aggregated_from_the_existing_logs(lab_home):
    from ai_lab.metrics import compute
    settings = load_settings(lab_home)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    events = [{"action": "security_precheck", "security_signals": 3, "verified_signals": 1, "security_candidates": 1,
               "rejected_signals": 1, "security_findings": 1},
              {"action": "security_precheck_review", "security_findings": 2, "reviewer_confirmed_candidates": 1,
               "reviewer_rejected_candidates": 0}]
    (settings.logs_dir / "review.log").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    stats = compute(settings)["security_precheck"]
    assert stats == {"security_signals": 3, "verified_signals": 1, "security_candidates": 1, "rejected_signals": 1,
                     "security_findings": 2, "reviewer_confirmed_candidates": 1, "reviewer_rejected_candidates": 0}
