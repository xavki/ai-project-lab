import asyncio
import threading

class SyncNotificationWrapper:
    def __init__(self, async_engine):
        self.engine = async_engine
    def notify_sync(self, event):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop and loop.is_running():
            res = None
            err = None
            done = threading.Event()
            def _runner():
                nonlocal res, err
                try:
                    res = asyncio.run(self.engine.notify(event))
                except Exception as e:
                    err = e
                finally:
                    done.set()
            t = threading.Thread(target=_runner)
            t.start()
            done.wait(timeout=5)
            if err: raise err
            return res
        else:
            return asyncio.run(self.engine.notify(event))
