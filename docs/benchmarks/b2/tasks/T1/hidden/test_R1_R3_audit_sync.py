from session_mgr import SessionStore, AuditLogger

def test_R1_R3_invalidate_clears_audit():
    audit = AuditLogger()
    store = SessionStore(audit)
    store.create_session('token_abc', 'alice')
    cleared = store.invalidate('token_abc')
    assert cleared == 1
    assert 'token_abc' not in audit.records
