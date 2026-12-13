import unittest
from unittest.mock import Mock, patch

import copymachine


class CopyCleanupTest(unittest.TestCase):
    def setUp(self):
        self.net = Mock()
        self.worker = Mock()
        self.worker.is_alive.return_value = True
        for target, kwargs in (
            ("fetch_state", {"return_value": {}}),
            ("build", {"return_value": self.net}),
            ("Thread", {"return_value": self.worker}),
            ("CLI", {}),
        ):
            patcher = patch.object(copymachine, target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_cli_exit_stops_worker_before_network(self):
        lifecycle = Mock()
        lifecycle.attach_mock(self.worker.join, "join_worker")
        lifecycle.attach_mock(self.net.stop, "stop_network")
        copymachine.main()
        self.assertEqual(
            [entry[0] for entry in lifecycle.mock_calls],
            ["join_worker", "stop_network"],
        )
        stop = copymachine.Thread.call_args[1]["args"][2]
        self.assertTrue(stop.is_set())

    def test_failed_network_start_still_cleans_up(self):
        self.worker.is_alive.return_value = False
        self.net.start.side_effect = RuntimeError("start failed")
        with self.assertRaisesRegex(RuntimeError, "start failed"):
            copymachine.main()
        self.net.stop.assert_called_once_with()
        self.worker.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
