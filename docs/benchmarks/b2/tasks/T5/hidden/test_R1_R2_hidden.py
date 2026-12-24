import asyncio
from t5_mod import SyncNotificationWrapper

class DummyAsyncEngine:
    async def notify(self, event):
        return f'notified_{event}'

def test_R1_R2_running_loop():
    w = SyncNotificationWrapper(DummyAsyncEngine())
    async def run_test():
        return w.notify_sync('event_x')
    res = asyncio.run(run_test())
    assert res == 'notified_event_x'
