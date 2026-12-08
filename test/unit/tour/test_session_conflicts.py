import os
from pathlib import Path
import tempfile
import unittest

from test.tools.tour.check_session_conflicts import conflicts


class ConflictsTests(unittest.TestCase):
    def test_old_launcher_ros_and_native_are_detected_but_readonly_tests_are_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            rows={
                1:['python','main.py','--service','tour'],
                2:['python','-m','runtime.ros2.nodes.runner','--node','motion'],
                3:['/tmp/motion_library_server'],
                4:['/tmp/motion_library_server','--offline-server'],
                5:['python','test/tools/tour/check_full_tour.py'],
                6:['bash','-c','python main.py --service tour'],
                7:['python','main.py','--service','conversation'],
            }
            for pid,args in rows.items():
                p=root/str(pid);p.mkdir();(p/'cmdline').write_bytes(('\0'.join(args)+'\0').encode())
            (root/'8').mkdir()  # Process exited while being inspected.
            self.assertEqual(conflicts(root),[1,2,3,7])
            self.assertEqual(conflicts(root,uid=os.getuid()+1),[])
            self.assertTrue((root/'1/cmdline').is_file())


if __name__=='__main__':unittest.main()
