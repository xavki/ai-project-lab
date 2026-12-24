from session_mgr import SessionStore, AuditLogger

def test_session_creation():
    audit = AuditLogger()
    store = SessionStore(audit)
    store.create_session('t1', 'user1')
    assert 't1' in store.sessions
