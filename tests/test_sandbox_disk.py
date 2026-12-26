"""The second disk floor: the disk sandboxes write to, where a container runtime keeps one of its own."""
import threading
import time
from unittest import mock

from desk_core import config, sandbox_disk as D
from desk_core.sandbox_disk import SandboxDisk
from tests.base import Case
from tests.helpers import page_of

DF = "Filesystem     1024-blocks      Used Available Capacity Mounted on\noverlay          122107576 100000000  {} {}% /\n"
OWN = f"{D.IMAGE}:1.29.0"
MINOR = f"{D.IMAGE}:1.29"


def kb(gb):
    return int(gb * 1e9 / 1024) + 1


class Runtime:
    """The aoe CLI and the container runtimes, as the desk runs them."""

    def __init__(self, gb=9.0, runtime="docker", image=None, version="aoe 1.29.0", there=(OWN,)):
        self.gb, self.runtime, self.image, self.version, self.there = gb, runtime, image, version, there
        self.ran, self.hold, self.fails = [], None, None

    def __call__(self, argv):
        self.ran.append(argv)
        if argv[0] == "aoe":
            assert argv[1] == "--no-autostart", argv
            if argv[1:] == ["--no-autostart", "--version"]:
                return 0, self.version + "\n", ""
            key = argv[-1]
            value = {"sandbox.container_runtime": f'"{self.runtime}"',
                     "sandbox.default_image": f'"{self.image}"' if self.image else "null"}[key]
            return 0, f"{key} = {value}\n  source: user value\n    - user value: {value}\n", ""
        if self.hold:
            self.hold.wait(5)
        if isinstance(self.gb, Exception):
            raise self.gb
        if self.fails:
            return 125, "", self.fails
        image = argv[-3]
        if image not in self.there:
            return 125, "", f"docker: Error response from daemon: No such image: {image}\n\nRun 'docker run --help'"
        return 0, DF.format(kb(self.gb), 82), ""

    def containers(self):
        return [a for a in self.ran if a[0] != "aoe"]


class OnAMac(Case):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(D.sys, "platform", "darwin"), mock.patch.object(config, "SANDBOX_DISK_FLOOR_GB", 15.0)):
            p.start()
            self.addCleanup(p.stop)

    def disk(self, runtime):
        p = mock.patch.object(D, "run", runtime)
        p.start()
        self.addCleanup(p.stop)
        self.w.host.sandbox_disk = SandboxDisk(lambda: "aoe", lambda: self.w.host.jobs.put(("__disk__", {})))
        return self.w.host.sandbox_disk

    def age(self, disk, seconds):
        disk.at = time.time() - seconds


class Measuring(OnAMac):
    def read(self, runtime):
        d = self.disk(runtime)
        d.refresh(wait=5)
        return d.state()

    def test_it_reads_the_available_space_in_a_container_of_its_own(self):
        r = Runtime()
        self.assertEqual(self.read(r), {"freeGB": 9, "floorGB": 15, "low": True, "runtime": "Docker"})
        self.assertEqual(r.containers(), [["docker", "run", "--rm", "--network=none", "--pull=never",
                                          "--label=agent-of-empires.desks=sandbox-disk", "--entrypoint=df", OWN, "-Pk", "/"]])

    def test_the_number_is_in_the_gb_of_the_first_floor(self):
        st = mock.Mock(f_bavail=15 * 10**6, f_frsize=1000)
        with mock.patch("desk_core.host.os.statvfs", return_value=st):
            self.assertEqual(self.w.host.disk_free_gb(), 15.0)
        self.assertEqual(D.free_gb(DF.format(15 * 10**9 // 1024, 82)), 15 * 10**9 // 1024 * 1024 / 1e9)
        self.assertFalse(self.read(Runtime(gb=15.0))["low"])

    def test_the_image_is_the_one_aoe_starts_sandboxes_from(self):
        for runtime, tried in ((Runtime(image="me/box:2", there=("me/box:2",)), ["me/box:2"]),
                               (Runtime(there=(MINOR,)), [OWN, MINOR]),
                               (Runtime(version="aoe 1.30.0-nightly.3", there=(f"{D.IMAGE}:nightly",)), [f"{D.IMAGE}:nightly"]),
                               (Runtime(version="aoe 1.29.0-rc.1", there=(f"{OWN}-rc.1",)), [f"{OWN}-rc.1"])):
            with self.subTest(tried=tried):
                self.assertEqual(self.read(runtime)["freeGB"], 9)
                self.assertEqual([a[-3] for a in runtime.containers()], tried)

    def test_only_the_runtime_aoe_uses_is_asked(self):
        podman = Runtime(runtime="podman")
        self.assertEqual(self.read(podman)["runtime"], "Podman")
        self.assertEqual({a[0] for a in podman.containers()}, {"podman"})
        apple = Runtime(runtime="apple_container")  # each container's disk is an image on the Mac's
        self.assertIsNone(self.read(apple))
        self.assertEqual(apple.containers(), [])

    def test_what_cannot_be_measured_is_unknown_and_not_low(self):
        strange = Runtime()
        strange.gb = ValueError("strange")
        for runtime, why in ((Runtime(there=()), "No such image"), (Runtime(gb=D.Unknown("docker did not answer")), "did not answer"),
                             (Runtime(runtime="other"), "which container runtime"), (strange, "strange")):
            with self.subTest(why=why):
                out = self.read(runtime)
                self.assertEqual((out["freeGB"], out["low"]), (None, False))
                self.assertIn(why, out["unknown"])

    def test_a_disk_with_no_room_for_the_container_is_full(self):
        for said in ("docker: Error response from daemon: mkdir /var/lib/docker/overlay2/x: no space left on device\n",
                     "Error: creating container storage: write /var/lib/containers/x: No space left on device",
                     "Unable to find something\nError: ENOSPC: cannot write"):
            with self.subTest(said=said):
                r = Runtime()
                r.fails = said
                self.assertEqual(self.read(r), {"freeGB": 0, "floorGB": 15, "low": True, "runtime": "Docker"})

    def test_a_failed_measurement_ends_a_good_reading_at_once_and_a_low_one_when_it_is_old(self):
        for gb, kept in ((80, False), (9, True)):
            with self.subTest(gb=gb):
                r = Runtime(gb=gb)
                d = self.disk(r)
                d.refresh(wait=5)
                r.gb = D.Unknown("docker did not answer")
                self.age(d, D.FRESH + 1)
                d.refresh(wait=5)
                self.assertEqual((d.state()["low"], d.state()["freeGB"]), (kept, 9 if kept else None))
                self.age(d, D.OLD + 1)
                d.refresh(wait=5)
                self.assertFalse(d.state()["low"])
                self.assertIn("did not answer", d.state()["unknown"])

    def test_an_image_pruned_away_ends_a_low_reading(self):
        for said in (f"docker: Error response from daemon: No such image: {OWN}\n\nRun 'docker run --help' for more information",
                     f"Unable to find image '{OWN}' locally\ndocker: Error response from daemon: {OWN} not there",
                     f'time="2026-12-16" level=warning msg="something else"\nError: {OWN}: image not known'):
            with self.subTest(said=said):
                r = Runtime()
                d = self.disk(r)
                d.refresh(wait=5)
                self.assertTrue(d.state()["low"])
                r.fails = said
                self.age(d, D.FRESH + 1)
                d.refresh(wait=5)
                self.assertEqual((d.state()["low"], d.state()["freeGB"]), (False, None))
                self.assertIn("could not run", d.state()["unknown"])

    def test_a_low_reading_does_not_stand_for_another_runtime(self):
        r = Runtime()
        d = self.disk(r)
        d.refresh(wait=5)
        r.runtime, r.gb = "podman", D.Unknown("podman did not answer")
        self.age(d, D.FRESH + 1)
        d.refresh(wait=5)
        self.assertEqual((d.state()["low"], d.state()["runtime"]), (False, "Podman"))

    def test_a_thread_that_cannot_start_is_unknown(self):
        r = Runtime()
        d = self.disk(r)
        with mock.patch.object(D.threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            d.refresh(wait=5)
        self.assertEqual(d.state()["unknown"], "can't start new thread")
        self.age(d, D.FRESH + 1)
        d.refresh(wait=5)
        self.assertEqual(d.state()["freeGB"], 9)

    def test_a_failure_is_logged_once_and_outside_the_lock(self):
        d = self.disk(Runtime(there=()))
        seen = []
        with mock.patch.object(D, "log", lambda text: seen.append((d.lock.locked(), d.reading, text))):
            for _ in range(2):
                self.age(d, D.FRESH + 1)
                d.refresh(wait=5)
                deadline = time.monotonic() + 5
                while not seen and time.monotonic() < deadline:
                    time.sleep(0.005)
        self.assertEqual([x[:2] for x in seen], [(False, None)])

    def test_a_reading_is_kept_a_minute_and_an_old_one_says_nothing(self):
        r = Runtime()
        d = self.disk(r)
        for _ in range(3):
            d.refresh(wait=5)
        self.assertEqual(len(r.containers()), 1)
        self.age(d, D.OLD + 1)
        self.assertIn("too old", d.state()["unknown"])

    def test_a_runtime_that_hangs_holds_nobody_up_and_is_asked_once(self):
        r = Runtime()
        r.hold = threading.Event()
        self.addCleanup(r.hold.set)
        d = self.disk(r)
        t0 = time.monotonic()
        for _ in range(3):
            d.refresh(wait=0.05)
        self.assertLess(time.monotonic() - t0, 2)
        self.assertEqual(d.state()["unknown"], "not measured yet")
        self.assertLessEqual(len(r.containers()), 1)

    def test_a_command_that_hangs_or_is_missing_is_unknown(self):
        with mock.patch.object(D, "TIMEOUT", 0.1), self.assertRaisesRegex(D.Unknown, "did not answer"):
            D.run(["sleep", "5"])
        with self.assertRaisesRegex(D.Unknown, "No such file"):
            D.run(["no-such-runtime"])

    def test_elsewhere_the_first_floor_covers_it(self):
        r = Runtime()
        with mock.patch.object(D.sys, "platform", "linux"):
            self.assertIsNone(self.read(r))
        with mock.patch.object(config, "SANDBOX_DISK_FLOOR_GB", 0.0):
            self.assertIsNone(self.read(r))
        self.assertEqual(r.ran, [])


class Starting(OnAMac):
    def test_a_sandboxed_plan_is_refused_and_one_without_a_sandbox_is_not(self):
        key = self.work_item()
        self.disk(Runtime())
        for p in ({}, {"sandbox": True}):
            error = self.run_("session.plan", key=key, **p)["error"]
            self.assertIn("the disk sandboxes write to is low, 9 GB free (the floor is 15 GB)", error)
            self.assertIn("Docker's virtual machine; the Mac itself may still have room", error)
        self.assertTrue(self.run_("session.plan", key=key, sandbox=False)["ok"])

    def test_the_state_has_the_number_and_the_page_only_a_low_one(self):
        r = Runtime()
        d = self.disk(r)
        d.refresh(wait=5)
        self.assertEqual(self.run_("state")["sandboxDisk"], {"freeGB": 9, "floorGB": 15, "low": True, "runtime": "Docker"})
        self.assertEqual(self.shown()["sandboxDisk"]["freeGB"], 9)
        r.gb = 80
        self.age(d, D.FRESH + 1)
        d.refresh(wait=5)
        self.assertEqual(self.run_("state")["sandboxDisk"]["freeGB"], 80)
        self.assertNotIn("sandboxDisk", self.shown())

    def shown(self):
        self.w.push()
        return page_of([p["payload"] for m, p in self.calls if m == "ui.state.set" and p["slot"] == "page"][-1])["status"]

    def test_sessions_start_while_it_is_unknown_and_the_state_says_so(self):
        key = self.work_item()
        self.disk(Runtime(there=()))
        self.assertTrue(self.run_("session.plan", key=key)["ok"])
        self.assertIn("No such image", self.run_("state")["sandboxDisk"]["unknown"])

    def test_a_plan_is_refused_while_the_disk_is_full(self):
        key = self.work_item()
        r = Runtime()
        r.fails = "docker: no space left on device"
        self.disk(r)
        self.assertIn("is low, 0 GB free", self.run_("session.plan", key=key)["error"])

    def test_a_plan_without_a_sandbox_asks_no_runtime(self):
        key = self.work_item()
        r = Runtime()
        self.disk(r)
        self.run_("session.plan", key=key, sandbox=False)
        self.assertEqual(r.ran, [])

    def test_the_tick_measures_while_a_sandbox_is_there_or_the_disk_is_low(self):
        host, seen = self.w.host, []
        d = self.disk(Runtime())
        d.refresh = lambda age=D.FRESH, wait=0: seen.append(age)
        host.handle("__tick__", {})
        self.assertEqual(seen, [])
        self.w.store.data["sessions"]["S1"] = {"session": "S1", "key": "w1", "role": "work", "files": {}, "sandbox": True}
        host.handle("__tick__", {})
        self.assertEqual(seen, [D.WATCHED])
        self.w.store.data["sessions"].clear()
        d.at, d.free = time.time(), 9.0
        host.handle("__tick__", {})
        d.at -= D.OLD  # nobody is refused any more, but the page still says so
        host.handle("__tick__", {})
        self.assertEqual(seen, [D.WATCHED, D.FRESH, D.FRESH])

    def test_the_page_hears_when_it_gets_low_and_when_there_is_room_again(self):
        r = Runtime()
        d = self.disk(r)
        for gb, told in ((9, 1), (8, 1), (80, 2), (70, 2)):
            r.gb = gb
            self.age(d, D.FRESH + 1)
            d.refresh(wait=5)
            deadline = time.monotonic() + 5  # the note goes out after the reading does
            while self.w.host.jobs.qsize() < told and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual(self.w.host.jobs.qsize(), told, gb)
