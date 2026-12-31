import unittest
from unittest import mock

import requests

from alerts.telegram import TelegramNotifier
from alerts import commands


class FakeResp:
    def __init__(self, code):
        self.status_code = code
        self.text = '{"ok":false,"error_code":%d}' % code

    def json(self):
        return {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


class TestRejectedToken(unittest.TestCase):

    def test_401_turns_telegram_off_once(self):
        n = TelegramNotifier(token="bad", chat_id="1")
        with mock.patch("alerts.telegram.requests.post", return_value=FakeResp(401)) as post:
            self.assertFalse(n.send("a"))
            self.assertFalse(n.send("b"))
            self.assertEqual(post.call_count, 1)          # second send never hits the API
        self.assertTrue(n.rejected)

    def test_command_poller_stops_on_401(self):
        c = commands.CommandBot.__new__(commands.CommandBot)
        c.offset = None
        c.skip_old = mock.Mock(side_effect=requests.HTTPError(response=FakeResp(401)))
        c.poll_once = mock.Mock()
        c.run_forever()                                  # returns instead of looping forever
        c.poll_once.assert_not_called()


if __name__ == "__main__":
    unittest.main()
