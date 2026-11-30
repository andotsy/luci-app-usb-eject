# SPDX-License-Identifier: MIT
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / "luci-app-usb-eject/root/usr/libexec/rpcd/usb-eject"
loader = importlib.machinery.SourceFileLoader("usb_eject", str(script))
spec = importlib.util.spec_from_loader(loader.name, loader)
app = importlib.util.module_from_spec(spec)
loader.exec_module(app)


def sample_device(name, kind, transport, number, *, label=None, uuid=None, children=()):
    device = {
        "name": name, "type": kind, "tran": transport, "maj:min": number,
        "fstype": "ext4" if uuid else None, "uuid": uuid, "model": None, "label": label,
        "size": 10**12, "partuuid": None, "ptuuid": None, "serial": None, "wwn": None,
    }
    if children:
        device["children"] = list(children)
    return device


def mount(number, target, source):
    return {"number": number, "root": "/", "target": target, "source": source}


class UsbEjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.sysfs = self.work / "sys"
        for name, sequence in [("sda", "11"), ("sdb", "12"), ("nvme0n1", "13")]:
            disk = self.sysfs / name
            (disk / "device").mkdir(parents=True)
            (disk / "device/delete").touch()
            (disk / "diskseq").write_text(sequence)
        self.devices = [
            sample_device("sda", "disk", "usb", "8:0", children=[
                sample_device("sda1", "part", None, "8:1", label="DATA", uuid="sample-one"),
                sample_device("sda2", "part", None, "8:2", label="MEDIA", uuid="sample-two"),
            ]),
            sample_device("sdb", "disk", "usb", "8:16", uuid="sample-three"),
            sample_device("nvme0n1", "disk", "nvme", "259:0", uuid="sample-internal"),
        ]
        self.mounts = [
            mount("8:1", "/media/example files", "/dev/sda1"),
            mount("8:2", "/media/example files/nested", "/dev/sda2"),
            mount("8:16", "/srv/backup", "/dev/sdb"),
            mount("259:0", "/mnt/internal", "/dev/nvme0n1"),
        ]
        self.patching = patch.multiple(
            app, SYS_BLOCK=self.sysfs, STATE=self.work / "session.json",
            DOCKER=str(self.work / "unused-docker"), run=self.run_command,
            mounts=self.current_mounts,
        )
        self.patching.start()
        self.addCleanup(self.patching.stop)

    def current_mounts(self, pid="self"):
        return iter(self.mounts)

    def run_command(self, *args, **kwargs):
        if args[0] == "/usr/bin/lsblk":
            return CompletedProcess(args, 0, json.dumps({"blockdevices": self.devices}), "")
        raise AssertionError(args)

    def test_discovers_only_usb_and_assigns_mounts(self):
        first, second = app.discover()
        self.assertEqual([first["name"], second["name"]], ["sda", "sdb"])
        self.assertEqual(first["key"], "sda:11")
        self.assertEqual([m["target"] for m in first["mounts"]],
                         ["/media/example files", "/media/example files/nested"])
        self.assertEqual([m["target"] for m in second["mounts"]], ["/srv/backup"])
        self.assertFalse(first["blocked"])
        self.assertFalse(second["blocked"])

    def test_blocks_system_mount_and_nested_unrelated_filesystem(self):
        self.mounts[3]["target"] = "/media/example files/internal"
        self.assertIn("Another filesystem", app.discover()[0]["blocked"])
        self.mounts[2]["target"] = "/overlay"
        self.assertIn("system mount", app.discover()[1]["blocked"])

    def test_uses_live_container_mount_not_name_or_host_path(self):
        target, other = app.discover()
        self.mounts = [mount("8:2", "/library", "/dev/sda2")]
        container = {"State": {"Pid": 123}, "HostConfig": {}, "Mounts": []}
        self.assertTrue(app.uses_disk(container, target))
        self.assertFalse(app.uses_disk(container, other))

    def test_restore_checks_filesystem_identity_and_original_mount_paths(self):
        disk = app.discover()[0]
        state = {"fingerprint": disk["fingerprint"], "mounts": [app.mount_id(m) for m in disk["mounts"]]}
        self.mounts[0]["number"] = "8:17"
        self.mounts[0]["source"] = "/dev/sdb1"
        self.mounts[1]["number"] = "8:18"
        self.mounts[1]["source"] = "/dev/sdb2"
        del self.devices[1]
        self.devices[0].update(name="sdb", **{"maj:min": "8:16"})
        for index, part in enumerate(self.devices[0]["children"], 1):
            part.update(name=f"sdb{index}", **{"maj:min": f"8:{16 + index}"})
        self.mounts.pop(2)
        reconnected = app.discover()[0]
        self.assertTrue(app.restore_ready(reconnected, state))
        with self.assertRaisesRegex(app.EjectError, "disconnected or changed"):
            app.select_disk("sda:11", state, "restore")
        self.mounts[0]["target"] = "/media/different"
        self.assertFalse(app.restore_ready(app.discover()[0], state))

    def test_reports_busy_process_without_unmounting(self):
        disk = app.discover()[0]
        with patch.object(app, "docker_inventory", return_value=[]), \
             patch.object(app, "samba_paths", return_value=[]), \
             patch.object(app, "check_references", side_effect=app.EjectError("Drive still in use by rsync.")), \
             patch.object(os, "sync") as sync:
            with self.assertRaisesRegex(app.EjectError, "rsync"):
                app.eject(disk, None)
        sync.assert_not_called()
        self.assertEqual(len(self.mounts), 4)
        self.assertNotEqual(app.read_json(app.STATE)["phase"], "ejected")

    def test_unmounts_selected_disk_only_and_detaches_after_checks(self):
        disk = app.discover()[0]
        calls = []
        delete = self.sysfs / "sda/device/delete"
        real_write = Path.write_text

        def run(*args, **kwargs):
            if args[0] == "/bin/umount":
                calls.append(args[2])
                self.mounts[:] = [m for m in self.mounts if m["target"] != args[2]]
                return CompletedProcess(args, 0, "", "")
            return self.run_command(*args, **kwargs)

        def detach(path, contents, *args, **kwargs):
            if path == delete:
                self.assertEqual(contents, "1\n")
                self.assertEqual([m["target"] for m in self.mounts], ["/srv/backup", "/mnt/internal"])
                self.sysfs.joinpath("sda").rename(self.sysfs / "detached")
                return len(contents)
            return real_write(path, contents, *args, **kwargs)

        with patch.multiple(app, run=run, docker_inventory=lambda **kwargs: [], samba_paths=lambda: []), \
             patch.object(app, "check_references") as check, patch.object(os, "sync"), \
             patch.object(Path, "write_text", detach):
            app.eject(disk, None)
        self.assertEqual(calls, ["/media/example files/nested", "/media/example files"])
        self.assertEqual(check.call_count, 2)
        self.assertEqual(check.call_args.args[1], [])
        self.assertEqual(app.read_json(app.STATE)["phase"], "ejected")

    def test_decodes_escaped_paths(self):
        self.assertEqual(app.unescape_path(r"/media/two\040words"), "/media/two words")


if __name__ == "__main__":
    unittest.main()
