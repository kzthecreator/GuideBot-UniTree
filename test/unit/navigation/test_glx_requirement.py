"""The measured XQuartz string must not be mistaken for OpenGL 2.1."""
import unittest
from test.tools.navigation.probe_glx import rviz_version_supported


class GLXRequirementTests(unittest.TestCase):
    def test_measured_xquartz_protocol_version_is_insufficient(self):
        self.assertFalse(rviz_version_supported('1.4 (2.1 Metal - 90.5)'))

    def test_minimum_and_newer_versions(self):
        for version in ('1.5','2.1 Mesa 21','4.5 (Compatibility Profile) Mesa'):
            self.assertTrue(rviz_version_supported(version))
        for version in (None,'','not available','1.3'):
            self.assertFalse(rviz_version_supported(version))
