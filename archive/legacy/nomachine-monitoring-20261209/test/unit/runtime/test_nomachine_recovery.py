"""Per-caller desktop ownership and a fixed fk-only sudo command."""
import subprocess
import tempfile
from pathlib import Path
import unittest
from test.tools.deployment.nomachine_headless import update_config
from test.tools.deployment.install_nomachine_recovery import sudoers_rule


class RecoveryConfigTests(unittest.TestCase):
    def test_each_authorized_caller_owns_the_created_desktop(self):
        original='#CreateDisplay 0\nDisplayOwner old\nDisplayOwner duplicate\n#DisplayGeometry 640x480\nUnrelatedSetting keep\n'
        for user in ('fk',):
            configured=update_config(original,user)
            for setting in ('CreateDisplay 1','DisplayOwner '+user,'DisplayGeometry 1920x1080','UnrelatedSetting keep'):
                self.assertEqual(configured.count(setting),1)
            self.assertEqual(update_config(configured,user),configured)
        self.assertIn('DisplayOwner old',original)

    def test_unknown_owner_is_rejected(self):
        for user in ('root','kwx','lxy','nobody','fk\nCreateDisplay 0'):
            with self.assertRaises(ValueError):update_config('',user)

    def test_sudoers_grants_only_fixed_isolated_python_apply_command(self):
        rule=sudoers_rule()
        self.assertEqual(rule,'fk ALL=(root) NOPASSWD: /usr/bin/python3 -I /usr/local/libexec/guidebot/nomachine_headless.py --apply\n')
        self.assertNotIn('*',rule)
