"""BTD 700: vendored source layout, access rule, unit and the EasyEffects sink name."""
import unittest
from pathlib import Path

from manage import audio_effects as ae

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "files/btd700"


class Btd700Tests(unittest.TestCase):
    def test_sink_node_from_the_alsa_by_id_name(self):
        names = ["usb-Sennheiser_BTD_700_09B88CA9FA1069AB3C08-02", "usb-Apple_Inc._Audio-00", "usb-Sennheiser_BTD_600_AB-01"]
        self.assertEqual(ae.btd700_sink_nodes(names),
                         [("alsa_output.usb-Sennheiser_BTD_700_09B88CA9FA1069AB3C08-02.analog-stereo", "BTD 700 Analog Stereo")])
        fname, entry = ae.autoload_entry(*ae.btd700_sink_nodes(names)[0], ae.BTD700_ROUTE, ae.PRESET_STAGE)
        self.assertEqual(fname, "alsa_output.usb-Sennheiser_BTD_700_09B88CA9FA1069AB3C08-02.analog-stereo:Analog Output.json")
        self.assertEqual(entry["preset-name"], "QC35 3D Stage")

    def test_access_is_for_the_logged_in_user_only(self):
        rule = (SRC / "70-t2-btd700.rules").read_text()
        self.assertIn('TAG+="uaccess"', rule)
        self.assertNotIn("MODE=", rule)
        self.assertIn('ATTRS{idProduct}=="3001"', rule)

    def test_unit_runs_the_user_build(self):
        self.assertIn("ExecStart=%h/.local/bin/btd700d\n", (SRC / "daemon/btd700d.service").read_text())

    def test_build_script_covers_every_built_tool(self):
        script = (SRC / "build-btd700").read_text()
        cmake = (SRC / "CMakeLists.txt").read_text()
        task = (ROOT / "tasks/btd700.py").read_text()
        for name in ("btd700d", "btd700mon", "btd700mode", "btd700_example"):
            self.assertIn(f"add_executable({name} ", cmake)
            self.assertIn(name, script)
            self.assertIn(f'"{name}"', task)

    def test_task_is_part_of_the_deploy_before_audio_effects(self):
        deploy = (ROOT / "deploy.py").read_text()
        self.assertLess(deploy.index('"btd700"'), deploy.index('"audio_effects"'))


if __name__ == "__main__":
    unittest.main()
