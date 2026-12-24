import asyncio

class SyncNotificationWrapper:
    def __init__(self, async_engine):
        self.engine = async_engine
    def notify_sync(self, event):
        # BUG: crashes if event loop is running
        return asyncio.run(self.engine.notify(event))
