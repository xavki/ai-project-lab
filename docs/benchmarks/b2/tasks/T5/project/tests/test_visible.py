import asyncio
from t5_mod import SyncNotificationWrapper

class DummyAsyncEngine:
    async def notify(self, event):
        return f'notified_{event}'

def test_sync_notify():
    w = SyncNotificationWrapper(DummyAsyncEngine())
    assert w.notify_sync('e1') == 'notified_e1'
