import asyncio

from quotatray.demo import DemoFetcher, MemoryKeyring


def test_demo_credentials_only_live_in_memory():
    store = MemoryKeyring()
    store.set_password('demo', 'site', 'synthetic')
    assert store.get_password('demo', 'site') == 'synthetic'
    assert MemoryKeyring().get_password('demo', 'site') is None
    store.delete_password('demo', 'site')
    assert store.get_password('demo', 'site') is None


def test_demo_resets_use_future_timestamps():
    from datetime import datetime, timezone
    result = asyncio.run(DemoFetcher(delay=0).fetch_all())
    for item in result['quotas']:
        for window in item['windows']:
            if window.get('reset_at'):
                assert datetime.fromisoformat(window['reset_at']) > datetime.now(timezone.utc)
