import os
import tempfile
import unittest
import zipfile

from alerts.backup import make_backup, send_backup
from alerts.commands import CommandBot


class TestBackup(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.files = []
        for name in ("alert_history.json", "wallet_book.json", ".env"):
            path = os.path.join(self.dir, name)
            with open(path, "w") as f:
                f.write("{}")
            self.files.append(path)
        self.files.append(os.path.join(self.dir, "missing.json"))

    def test_zip_has_data_but_never_env(self):
        path, names = make_backup(self.files, self.dir, now=0)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(sorted(z.namelist()), ["alert_history.json", "wallet_book.json"])
        self.assertEqual(sorted(names), ["alert_history.json", "wallet_book.json"])

    def test_send_and_clean_up(self):
        sent = []
        result = send_backup(lambda path, caption: sent.append((path, caption)) or True, self.files, self.dir)
        self.assertEqual(result, "💾 Backup sent.")
        self.assertEqual(len(sent), 1)
        self.assertFalse(os.path.exists(sent[0][0]))           # local zip removed after sending
        self.assertIn("2 files", sent[0][1])

    def test_failed_send(self):
        self.assertIn("could not", send_backup(lambda p, c: False, self.files, self.dir))

    def test_backup_command(self):
        bot = CommandBot("t", "1", lambda text: None, dict, get_data=lambda: {}, backup=lambda: "done")
        self.assertEqual(bot.answer("/backup"), "done")
        self.assertIn("/backup", bot.answer("/help"))


if __name__ == "__main__":
    unittest.main()
