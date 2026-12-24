class AuditLogger:
    def __init__(self):
        self.records = {}
    def add_record(self, token, action):
        self.records.setdefault(token, []).append(action)
    def clear_cache(self, token):
        if token in self.records:
            count = len(self.records[token])
            del self.records[token]
            return count
        return 0

class SessionStore:
    def __init__(self, audit_logger):
        self.sessions = {}
        self.audit = audit_logger
    def create_session(self, token, user):
        self.sessions[token] = {'user': user, 'exp': 100}
        self.audit.add_record(token, 'created')
    def invalidate(self, token):
        if token in self.sessions:
            del self.sessions[token]
            return self.audit.clear_cache(token)
        return 0
