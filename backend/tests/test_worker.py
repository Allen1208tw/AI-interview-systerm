from unittest.mock import Mock

from app.worker import write_heartbeat


def test_write_heartbeat_sets_expiring_key() -> None:
    client = Mock()
    write_heartbeat(client, "health:worker", ttl_seconds=30)
    client.set.assert_called_once_with("health:worker", "ok", ex=30)
