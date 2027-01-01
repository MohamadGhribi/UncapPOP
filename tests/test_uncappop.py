"""All tests use an artificial sysfs tree and fake power profiles."""
import json
import io
from pathlib import Path
from types import SimpleNamespace
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
u = SimpleNamespace(**runpy.run_path(str(ROOT / "uncappop")))
CPU = "sys/devices/system/cpu"
HWMON = "sys/class/hwmon/hwmon15"
AC = "sys/class/power_supply/ACAD"
BAT = "sys/class/power_supply/BAT1"
I = CPU + "/intel_pstate"
P = CPU + "/cpufreq/policy"


class FakePower:
    def __init__(self, fixture):
        self.fixture = fixture
        self.profile = "Performance"
        self.calls = []
        self.on_call = None

    def current(self):
        return self.profile

    def call(self, profile):
        self.calls.append(profile)
        self.profile = profile
        if self.on_call:
            self.on_call(profile)
        else:
            self.fixture.cap(3900000)


class SystemTest(unittest.TestCase):
    def put(self, name, value):
        f = self.root / name
        if value is None:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(str(value) + "\n", encoding="utf8")

    def cap(self, value):
        for i in (0, 1):
            self.put(f"{P}{i}/scaling_max_freq", value)

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.power = FakePower(self)
        for k, v in {
            "etc/os-release": 'ID=pop\nPRETTY_NAME="Pop!_OS Test"',
            "proc/cpuinfo": "model name : Intel test CPU @ 1.30GHz",
            AC+"/type": "Mains", AC+"/online": 1,
            BAT+"/type": "Battery", BAT+"/status": "Not charging",
            CPU+"/online": "0-1", I+"/no_turbo": 0, I+"/max_perf_pct": 100,
            I+"/status": "active", HWMON+"/name": "coretemp",
            HWMON+"/temp3_label": "Package id 0", HWMON+"/temp3_input": 55000,
            HWMON+"/temp3_crit": 100000
        }.items():
            self.put(k, v)
        for i in (0, 1):
            self.put(f"{CPU}/cpu{i}/topology/physical_package_id", 0)
            for k, v in {"scaling_driver": "intel_pstate", "affected_cpus": i,
                         "base_frequency": 1300000, "cpuinfo_max_freq": 3900000,
                         "scaling_cur_freq": 400000}.items():
                self.put(f"{P}{i}/{k}", v)
        self.cap(1300000)

    def sample(self):
        return u.inspect(self.power, self.root)

    def run_repair(self):
        return u.repair(self.sample(), self.sample, self.power, pause=lambda _: None)

    def test_default_report_is_read_only(self):
        data = self.sample().report()
        self.assertEqual((data["state"], data["limit_khz"]), ("candidate", 1300000))
        self.assertEqual(data["temperature_c"], 55)
        self.assertEqual(data["policy_count"], 2)
        self.assertEqual(self.power.calls, [])
        self.assertEqual(u.exit_code(data), 1)
        self.assertEqual(data, json.loads(json.dumps(data)))

    def test_idle_is_not_a_cap(self):
        self.cap(3900000)
        data = self.sample().report()
        self.assertEqual(data["state"], "ok")
        self.assertEqual(u.exit_code(data), 0)
        self.assertEqual(self.run_repair()["action"], "refused")
        self.assertFalse(self.power.calls)

    def test_success_requires_verified_ceiling(self):
        result = self.run_repair()
        self.assertEqual(self.power.calls, ["Balanced", "Performance"])
        self.assertEqual(result["limit_khz"], 3900000)
        self.assertEqual(result["action"], "restored")
        self.assertEqual(u.exit_code(result), 0)
        self.assertEqual(self.run_repair()["action"], "refused")
        self.assertEqual(len(self.power.calls), 2)

    def test_not_hardcoded_to_a_single_model(self):
        for i in (0, 1):
            self.put(f"{P}{i}/base_frequency", 2150000)
            self.put(f"{P}{i}/cpuinfo_max_freq", 4300000)
        self.cap(2150000)
        self.power.on_call = lambda _: self.cap(4300000)
        self.assertEqual(self.run_repair()["action"], "restored")

    def test_unsupported_or_unsafe_inputs_fail_closed(self):
        cases = [
            ("etc/os-release", "ID=ubuntu"), ("etc/os-release", None),
            (CPU+"/online", "0-2"), (CPU+"/online", ""),
            (P+"1/affected_cpus", "0"), (P+"0/affected_cpus", None),
            (P+"0/scaling_driver", "amd-pstate-epp"), (I+"/status", "passive"),
            (I+"/no_turbo", 1), (I+"/no_turbo", None), (I+"/max_perf_pct", 99),
            (P+"1/bios_limit", 2200000), (P+"1/bios_limit", "unknown"),
            (P+"1/cpuinfo_max_freq", 4000000), (P+"1/cpuinfo_max_freq", None),
            (P+"0/base_frequency", None), (P+"0/base_frequency", 1350000),
            (P+"0/scaling_max_freq", 3900000), (P+"1/scaling_max_freq", 0),
            (P+"1/scaling_max_freq", "NA"), (P+"1/scaling_max_freq", 4000001),
            (AC+"/online", 0), (AC+"/type", "USB"), (AC+"/scope", "Device"),
            (AC+"/online", None), (BAT+"/status", "Discharging"),
            (HWMON+"/temp3_input", 80000), (HWMON+"/temp3_input", 99000),
            (HWMON+"/temp3_input", "bad"), (HWMON+"/temp3_input", None),
            (HWMON+"/temp3_input", 0), (HWMON+"/temp3_max", 64000),
            (CPU+"/cpu1/topology/physical_package_id", 1),
        ]
        for name, value in cases:
            with self.subTest(name=name, value=value):
                original = u.read(self.root / name)
                self.put(name, value)
                self.assertEqual(self.run_repair()["action"], "refused")
                self.assertFalse(self.power.calls)
                self.put(name, original)

    def test_alternate_profile_or_unknown(self):
        for p in ("Balanced", "Battery", None):
            self.power.profile = p
            self.assertEqual(self.run_repair()["action"], "refused")
        self.assertFalse(self.power.calls)

    def test_manual_lower_cap_is_untouched(self):
        self.cap(1900000)
        self.assertEqual(self.run_repair()["action"], "refused")
        self.assertFalse(self.power.calls)

    def test_dry_run_and_noninteractive_consent(self):
        first = self.sample()
        for args in (dict(dry_run=True), dict(machine=True), dict()):
            with patch("sys.stdin.isatty", return_value=False):
                out = u.request(first, self.sample, self.power, **args)
                self.assertIn(out["action"], ("unchanged", "refused"))
        self.assertFalse(self.power.calls)

    def test_abort_when_candidate_disappears(self):
        first = self.sample()
        for value in (3900000, 1650000):
            self.cap(value)
            result = u.repair(first, self.sample, self.power, pause=lambda _: None)
            self.assertEqual(result["action"], "refused")
        self.assertFalse(self.power.calls)

    def test_hot_unplug_or_profile_change_between_steps(self):
        for name, value in ((AC+"/online", 0), (HWMON+"/temp3_input", 83000),
                            (P+"0/base_frequency", 1400000), (I+"/no_turbo", 1)):
            with self.subTest(key=name):
                original = u.read(self.root/name)
                self.power = FakePower(self)
                self.power.on_call = lambda _: self.put(name, value)
                result = self.run_repair()
                self.assertEqual(self.power.calls, ["Balanced"])
                self.assertEqual(result["action"], "failed")
                self.assertEqual(result["profile"], "Balanced")
                self.put(name, original)
        self.power = FakePower(self)
        self.power.on_call = lambda _: setattr(self.power, "profile", "Battery")
        self.assertEqual(self.run_repair()["profile"], "Battery")
        self.assertEqual(self.power.calls, ["Balanced"])

    def test_daemon_error_before_reply_does_not_trigger_retry(self):
        def failure(name):
            raise u.PowerError("Timed out")
        self.power.on_call = failure
        result = self.run_repair()
        self.assertEqual(self.power.calls, ["Balanced"])
        self.assertEqual(result["profile"], "Balanced")
        self.assertEqual(u.exit_code(result), 3)

    def test_no_false_success_if_cap_persists(self):
        self.power.on_call = lambda _: None
        result = self.run_repair()
        self.assertEqual(result["action"], "failed")
        self.assertEqual(self.power.calls, ["Balanced", "Performance"])

    def test_second_profile_request_failure_reported(self):
        def fail(name):
            if name == "Performance":
                self.power.profile = "Balanced"
                raise u.PowerError("Denied")
        self.power.on_call = fail
        result = self.run_repair()
        self.assertIn("Denied", result["detail"])
        self.assertEqual(result["profile"], "Balanced")
        self.assertEqual(result["action"], "failed")

    def test_no_coverage_from_absent_policies(self):
        for i in (0,1):
            (self.root/f"{P}{i}").rename(self.root/f"inactive{i}")
        self.assertEqual(self.run_repair()["state"], "unknown")
        self.assertFalse(self.power.calls)

    def test_multipackage_uses_hottest(self):
        self.put(CPU+"/cpu1/topology/physical_package_id", 1)
        self.put(HWMON+"/temp4_label", "Package id 1")
        self.put(HWMON+"/temp4_input", 84500)
        self.assertEqual(self.run_repair()["temperature_c"], 84.5)
        self.assertFalse(self.power.calls)

    def test_cli_confirmed_one_time_action_with_fake_hardware(self):
        # Do not route through the host's system bus, even on a Pop!_OS test runner.
        original_inspect = u.inspect
        def sample(power):
            return original_inspect(power, self.root)
        with patch.dict(u.main.__globals__, {
            "Power": lambda: self.power, "inspect": sample
        }), patch("sys.stdout", new_callable=io.StringIO) as out, \
                patch("socket.socket"), patch.dict(u.request.__globals__, {"SETTLE": 0}):
            self.assertEqual(u.main(["repair","--yes","--json"]), 0)
            self.assertEqual(json.loads(out.getvalue())["action"], "restored")
            self.assertEqual(self.power.calls, ["Balanced","Performance"])

    def test_interactive_cancellation(self):
        with patch("sys.stdin.isatty", return_value=True), patch("sys.stdout", new=io.StringIO()), \
                patch("builtins.input", return_value="no"):
            out = u.request(self.sample(), self.sample, self.power)
        self.assertEqual(out["action"], "refused")
        self.assertFalse(self.power.calls)

    def test_no_overlap(self):
        with patch("socket.socket") as mock:
            mock.return_value.__enter__.return_value.bind.side_effect = OSError()
            out = u.request(self.sample(), self.sample, self.power, yes=True)
        self.assertEqual(out["action"], "refused")
        self.assertFalse(self.power.calls)


class InterfaceTest(unittest.TestCase):
    def test_daemon_query(self):
        with patch("subprocess.run") as execute:
            execute.return_value.stdout = '{"type":"s","data":["Balanced"]}'
            self.assertEqual(u.Power().current(), "Balanced")
            args = execute.call_args.args[0]
            self.assertEqual(args[-1], "GetProfile")
            self.assertIn("--auto-start=no", args)
            self.assertIn("--allow-interactive-authorization=no", args)
            for result in ("{}", "garbage", "null", '{"type":"s","data":[]}'):
                execute.return_value.stdout = result
                self.assertIsNone(u.Power().current())

    def test_no_dbus(self):
        with patch("subprocess.run", side_effect=FileNotFoundError()):
            self.assertIsNone(u.Power().current())
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("busctl", 8)):
            self.assertRaises(u.PowerError, u.Power().call, "Balanced")
        self.assertRaises(ValueError, u.Power().call, "Other")

    def test_version_help_and_invalid_options(self):
        for flags, expected in ((["--version"], 0), (["--help"], 0), (["check","--yes"], 2),
                                (["repair","--dry-run","--yes"],2), (["gui","--json"],2)):
            # Web uploads and some ZIP extractors drop the executable bit.
            p = subprocess.run([sys.executable, "-I", str(ROOT / "uncappop"), *flags],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, expected)

    def test_cpu_id_parser(self):
        self.assertEqual(u.cpu_set("0-3,8,10-11"), {0,1,2,3,8,10,11})
        self.assertEqual(u.cpu_set("0 1 2"), {0,1,2})
        for bad in ("3-1", "0-99999999", "", "0-2,x", None):
            self.assertFalse(u.cpu_set(bad))


if __name__ == "__main__":
    unittest.main()
