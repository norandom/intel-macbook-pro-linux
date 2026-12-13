"""Fan policy tests use a fake sysfs tree; no host writes."""
import importlib.util
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('fan_curve', Path(__file__).resolve().parents[1] / 'files/resource-policy/t2-fan-curve.py')
fc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fc)


class FanCurveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.hw = self.root / 'hwmon'
        self.smc = self.hw / 'hwmon9'
        self.cpu = self.hw / 'hwmon2'
        self.gpu = self.hw / 'hwmon3'
        for p, name in [(self.smc, 'macsmc_hwmon'), (self.cpu, 'coretemp'), (self.gpu, 'amdgpu')]:
            p.mkdir(parents=True)
            (p / 'name').write_text(name)
        for n, maximum in [(1, 5600), (2, 5200)]:
            for suffix, value in [('min', 1800), ('max', maximum), ('target', 2000), ('input', 2000)]:
                (self.smc / f'fan{n}_{suffix}').write_text(str(value))
        (self.cpu / 'temp1_input').write_text('45000')
        (self.gpu / 'temp1_input').write_text('45000')
        (self.gpu / 'temp1_label').write_text('edge')
        self.param = self.root / 'fan_control'
        self.param.write_text('N')
        self.state = self.root / 'runtime'
        self.state.mkdir()
        self.control = fc.Controller(self.hw, self.param, self.state)

    def settle(self, sensor, celsius):
        """Hold a reading for a full averaging window."""
        sensor.write_text(str(celsius * 1000))
        for _ in range(fc.WINDOW):
            self.control.step()

    def test_full_cooling_before_ninety_and_gpu_is_considered(self):
        self.control.start()
        self.settle(self.gpu / 'temp1_input', 85)
        self.assertEqual((self.smc / 'fan1_target').read_text(), '5600\n')
        self.assertEqual((self.smc / 'fan2_target').read_text(), '5200\n')
        self.control.restore()
        self.assertEqual((self.smc / 'fan1_target').read_text(), '0\n')
        self.assertEqual(self.param.read_text(), 'N\n')

    def test_auto_at_cool_temperatures_and_hysteresis(self):
        self.control.start()
        self.control.step()
        self.assertEqual((self.smc / 'fan1_target').read_text(), '2000')
        self.settle(self.cpu / 'temp1_input', 75)
        self.assertEqual((self.smc / 'fan1_target').read_text(), '3080\n')
        self.settle(self.cpu / 'temp1_input', 67)
        self.assertNotEqual((self.smc / 'fan1_target').read_text(), '0\n')
        self.settle(self.cpu / 'temp1_input', 65)
        self.assertEqual((self.smc / 'fan1_target').read_text(), '0\n')

    def test_firmware_quiet_band_and_stepped_ramp_with_hysteresis(self):
        self.control.start()
        for temp in (55, 60, 65, 69):
            (self.cpu / 'temp1_input').write_text(str(temp * 1000))
            self.control.step()
            self.assertFalse(self.control.manual)
            self.assertEqual((self.smc / 'fan1_target').read_text(), '2000')
        for temp, rpm in ((70, 2240), (74, 2240), (75, 3080), (74, 3080),
                          (73, 2240), (85, 5600), (84, 5600), (83, 4200),
                          (76, 3080), (66, 2240), (65, 0)):
            self.settle(self.cpu / 'temp1_input', temp)
            self.assertEqual(int((self.smc / 'fan1_target').read_text()), rpm)

    def test_one_second_spikes_do_not_move_the_fans(self):
        # Seen live 2026-12-08: 57 -> 96 -> 57 C at 10 % load sent the fans from idle to maximum.
        self.control.start()
        self.settle(self.cpu / 'temp1_input', 57)
        for _ in range(5):
            (self.cpu / 'temp1_input').write_text('96000')
            self.control.step()
            self.settle(self.cpu / 'temp1_input', 57)
            self.assertFalse(self.control.manual)
        self.assertEqual((self.smc / 'fan1_target').read_text(), '2000')

    def test_takeover_floor_fades_to_the_curve(self):
        # Seen live: the firmware was at maximum at takeover; the floor then held maximum at 57 C.
        (self.smc / 'fan1_target').write_text('5600')
        self.control.start()
        (self.cpu / 'temp1_input').write_text('72000')
        targets = []
        for _ in range(60):
            self.control.step()
            targets.append(int((self.smc / 'fan1_target').read_text()))
        self.assertEqual(targets[0], 5600)
        self.assertEqual(targets, sorted(targets, reverse=True))
        self.assertTrue(all(a - b <= fc.FLOOR_DECAY for a, b in zip(targets, targets[1:])))
        self.assertEqual(targets[-1], 2240)

    def test_renumbered_sensor_is_found_again(self):
        # 2026-12-08 08:20: hwmon4/temp3_input vanished at suspend and the controller died.
        self.control.start()
        self.settle(self.cpu / 'temp1_input', 80)
        self.cpu.rename(self.hw / 'hwmon7')
        self.control.step()
        self.assertEqual(int((self.smc / 'fan1_target').read_text()), 4200)

    def test_missing_sensor_fails_and_separate_cleanup_restores(self):
        self.control.start()
        self.settle(self.cpu / 'temp1_input', 80)
        (self.cpu / 'temp1_input').unlink()
        with self.assertRaises(RuntimeError):
            self.control.step()
        fc.Controller(self.hw, self.param, self.state).restore()
        self.assertEqual(self.param.read_text(), 'N\n')
        self.assertEqual((self.smc / 'fan2_target').read_text(), '0\n')

    def test_waits_for_the_smc_device_at_boot(self):
        smc_name = self.smc / 'name'
        smc_name.unlink()
        def appear(_seconds):
            smc_name.write_text('macsmc_hwmon')
        with patch.object(fc.time, 'sleep', side_effect=appear):
            self.assertEqual(fc.Controller(self.hw, self.param, self.state, wait=10).smc, self.smc)
        smc_name.unlink()
        with self.assertRaises(RuntimeError):
            fc.Controller(self.hw, self.param, self.state)

    def test_does_not_take_over_an_existing_manual_controller(self):
        self.param.write_text('Y')
        with self.assertRaises(RuntimeError):
            self.control.start()
        self.control.restore()
        self.assertEqual(self.param.read_text(), 'Y')
        self.assertEqual((self.smc / 'fan1_target').read_text(), '2000')

    def test_cooling_never_below_initial_firmware_request(self):
        (self.smc / 'fan1_target').write_text('4800')
        self.control.start()
        (self.cpu / 'temp1_input').write_text('70000')
        self.control.step()
        self.assertEqual((self.smc / 'fan1_target').read_text(), '4800\n')

    def test_curve_is_monotonic_and_clamped(self):
        targets = [fc.fan_target(t, 1800, 5600) for t in range(40, 111)]
        self.assertEqual(targets, sorted(targets))
        self.assertTrue(all(1800 <= t <= 5600 for t in targets))
        self.assertEqual(fc.fan_target(85, 1800, 5600), 5600)

    def test_failed_reset_retains_ownership_and_next_start_recovers(self):
        self.control.start()
        (self.cpu / 'temp1_input').write_text('80000')
        self.control.step()
        real_write = fc.write
        def fail_one(path, value):
            if path.name == 'fan1_target' and value == 0:
                raise OSError('temporary SMC failure')
            real_write(path, value)
        with patch.object(fc, 'write', side_effect=fail_one):
            with self.assertRaises(RuntimeError):
                self.control.restore()
        self.assertTrue(self.control.marker.exists())
        self.assertEqual(self.param.read_text(), 'Y\n')
        self.assertEqual((self.smc / 'fan2_target').read_text(), '0\n')
        recovered = fc.Controller(self.hw, self.param, self.state)
        recovered.start()
        recovered.restore()
        self.assertFalse(self.control.marker.exists())
        self.assertEqual(self.param.read_text(), 'N\n')
