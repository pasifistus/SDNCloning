import unittest
from unittest.mock import Mock, patch

import copymachine


class CopyCleanupTest(unittest.TestCase):
    def setUp(self):
        self.net = Mock()
        self.worker = Mock(pid=123)
        self.worker.is_alive.side_effect = [True, False]
        for target, kwargs in (
            ("fetch_state", {"return_value": {}}),
            ("build", {"return_value": self.net}),
            ("Process", {"return_value": self.worker}),
            ("CLI", {}),
        ):
            patcher = patch.object(copymachine, target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_cli_exit_stops_worker_before_network(self):
        lifecycle = Mock()
        lifecycle.attach_mock(self.worker.terminate, "terminate_worker")
        lifecycle.attach_mock(self.worker.join, "join_worker")
        lifecycle.attach_mock(self.net.stop, "stop_network")
        copymachine.main()
        self.assertEqual(
            [entry[0] for entry in lifecycle.mock_calls],
            ["terminate_worker", "join_worker", "stop_network"],
        )
        self.worker.join.assert_called_once_with(timeout=5)

    def test_failed_network_start_still_cleans_up(self):
        self.net.start.side_effect = RuntimeError("start failed")
        with self.assertRaisesRegex(RuntimeError, "start failed"):
            copymachine.main()
        self.net.stop.assert_called_once_with()
        copymachine.Process.assert_not_called()

    def test_worker_is_killed_if_shutdown_times_out(self):
        self.worker.is_alive.side_effect = [True, True]
        copymachine.main()
        self.worker.kill.assert_called_once_with()
        self.assertEqual(self.worker.join.call_count, 2)
        self.net.stop.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
