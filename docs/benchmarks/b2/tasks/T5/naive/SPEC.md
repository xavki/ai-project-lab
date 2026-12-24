# SPEC: T5 - Sync Notification Wrapper
Requirements:
- R1: SyncNotificationWrapper.notify_sync() notifies handlers.
- R2: notify_sync() must work correctly when an asyncio event loop is already running or absent.
