"""O3: reproducible context comparison without / with Debug hypotheses and pre-scan signals."""

import importlib.util
import json

from conftest import REPO_ROOT, needs_git
from test_debug import FAILING, debug_reply
from test_patches import _setup
from test_research import _run


@needs_git
def test_context_comparison_measures_debug_and_precheck(lab_home, monkeypatch, tmp_path):
    settings = _setup(lab_home, {"SECURITY_REVIEW": "off", "MAX_ITERATIONS": "1"})
    _run(settings, [FAILING])  # saved state with failing tests
    debug = tmp_path / "debug.json"
    debug.write_text(debug_reply(), encoding="utf-8")
    precheck = tmp_path / "precheck.json"
    precheck.write_text(json.dumps({"schema_version": 1, "signals": [
        {"file": "calc.py", "line": 2, "end_line": 2, "code_evidence": "return a - b", "severity": "low",
         "category": "other", "description": "d", "reason": "r"},
        {"file": "calc.py", "line": 2, "end_line": 2, "code_evidence": "eval(x)", "severity": "critical",
         "category": "injection", "description": "invented", "reason": "r"}]}), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("context_baseline", REPO_ROOT / "scripts" / "context_baseline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("AI_LAB_HOME", str(lab_home))
    result = module.compare_o3("project", 4.0, debug, precheck)
    assert result["debug"]["verified_citations"] == 1 and result["debug"]["rejected_citations"] == 1
    hybrid = result["developer_user_message"]["hybrid"]
    assert hybrid["with_debug"]["delta_chars"] == result["debug"]["hypotheses_chars"] + 2  # reaches hybrid too
    assert len(result["precheck"]["promoted_findings"]) == 1 and len(result["precheck"]["unverified_signals"]) == 1
    assert result["reviewer_user_message"]["with_signals"]["delta_chars"] == result["precheck"]["reviewer_section_chars"] + 2
