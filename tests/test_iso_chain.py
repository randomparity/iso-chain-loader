import contextlib
import dataclasses
import fnmatch
import ftplib
import functools
import hashlib
import io
import json
import os
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts import iso_chain

FIRST_ID = "11111111-1111-4111-8111-111111111111"
SECOND_ID = "22222222-2222-4222-8222-222222222222"
KEY = "ssh-ed25519 AAAA test-key"
LAUNCHER_FAILURE_RECORDS = [
    f"{stage}: failed"
    for stage in (
        "configuration",
        "adapter-match",
        "network",
        "memory",
        "disk",
        "launcher",
        "installer-command-line",
        "kexec-load",
        "kexec-unload",
        "memory-read",
        "profile-memory",
        "available-memory",
        "run-space",
        "run-space-check",
        "disk-settle",
        "disk-blank",
        "media",
        "media-unmount",
        "media-label",
        "meta-data",
    )
]
LAUNCHER_FAILURE_RECORDS.extend(
    f"{artifact}-{operation}: failed"
    for artifact in (
        "kernel",
        "initramfs",
        "treeinfo",
        "repomd",
        "kickstart",
        "user-data",
    )
    for operation in ("file", "size", "digest-read", "digest", "publish")
)
LAUNCHER_FAILURE_RECORDS.extend(
    f"{artifact}-http: failed"
    for artifact in (
        "kernel",
        "initramfs",
        "treeinfo",
        "repomd",
    )
)
LAUNCHER_FAILURE_RECORDS.extend(
    (
        "kickstart-media: failed",
        "user-data-media: failed",
        "disk-controller: failed unbound=1",
        "disk-count: failed count=0",
        "disk-count: failed count=2",
        "kexec-exec: returned",
        "kexec-exec: failed",
        "ISO_CHAIN: failed stage=disk",
        "disk-blank: failed\ndisk: failed",
    )
)
LAUNCHER_FAILURE_RECORDS = tuple(LAUNCHER_FAILURE_RECORDS)
REPOSITORY = Path(__file__).resolve().parents[1]
PLAIN_HTTP_ACCEPTED = (
    "http://127.0.0.1:8000",
    "http://10.0.2.2",
    "http://172.16.0.1",
    "http://172.31.255.254/a",
    "http://192.168.1.10",
    "https://mirror.example",
    "https://192.0.2.2",
    "https://mirror.example/fedora/44",
    "https://mirror.example/a.b/c~d_e-f",
    "https://mirror.example/...",
    "https://mirror.example/a..b/.c",
)
SOURCE_BASE_PATH_REFUSED = (
    "https://mirror.example/a+b",
    "https://mirror.example/a^b",
    "https://mirror.example/./a",
    "https://mirror.example/a/./b",
    "https://mirror.example/a/../b",
    "https://mirror.example/a/..",
    "https://mirror.example/..",
)
URL_PATH_ACCEPTED = (
    "/fedora/44/os",
    "/a.b/c~d_e-f",
    "/...",
    "/a..b/.c",
)
URL_PATH_REFUSED = (
    "/a+b",
    "/a^b",
    "/Packages/g/gcc-c++-15.fc44.ppc64le.rpm",
    "/./a",
    "/a/../b",
    "/a/..",
    "/",
    "/a/",
    "//a",
    "a",
    "/a%2fb",
)
PLAIN_HTTP_REFUSED = (
    "http://172.15.0.1",
    "http://172.32.0.1",
    "http://192.0.2.2",
    "http://11.0.0.1",
    "http://192.169.0.1",
    "http://010.0.2.2",
    "http://mirror.example",
    "http://localhost",
)
FTP_USERINFO = "fake-user:fake-pass"


def ftp_source(userinfo=FTP_USERINFO, location="mirror.example"):
    return f"ftp://{userinfo}@{location}"


DEFAULT_SOURCE = "http://10.0.2.2:8000"
FTP_EVIDENCE_SOURCE = ftp_source(location="10.0.2.2:2121/pub")
FTP_ACCEPTED = (
    ftp_source(),
    ftp_source(location="192.0.2.2:2121/pub/fedora"),
    ftp_source(location="10.0.2.2"),
    ftp_source("a.b_c~d-e:F.G_h~i-j"),
    ftp_source("fake-user:p%80%FF%25%20%3A%40"),
    ftp_source("u:" + "p" * 126),
)
FTP_REFUSED = (
    ("ftps" + ftp_source()[3:], "scheme"),
    ("FTP" + ftp_source()[3:], "scheme"),
    ("ftp://mirror.example", "needs"),
    (ftp_source("fake-user"), "needs"),
    (ftp_source("fake-user:"), "needs"),
    (ftp_source(":fake-pass"), "needs"),
    (ftp_source("fake-user:fake:pass"), "needs"),
    (ftp_source("fake-user:fake+pass"), "needs"),
    (ftp_source("fake-user:%ff"), "needs"),
    (ftp_source("fake-user:%4"), "needs"),
    (ftp_source("fake-user:%G1"), "needs"),
    ("ftp://mirror.example/a@b", "needs"),
    (ftp_source("u:" + "p" * 127), "128 bytes"),
    (ftp_source("fake-user:%41"), "control or unreserved"),
    (ftp_source("fake-user:%7E"), "control or unreserved"),
    (ftp_source("fake-user:%2D"), "control or unreserved"),
    (ftp_source("fake-user:%00"), "control or unreserved"),
    (ftp_source("fake-user:%1F"), "control or unreserved"),
    (ftp_source("fake-user:%7F"), "control or unreserved"),
    (ftp_source(location="fake@mirror.example"), "https:// source grammar"),
    (ftp_source(location="mirror.example:021"), "https:// source grammar"),
    (ftp_source(location="mirror.example/./a"), "https:// source grammar"),
    (ftp_source(location="mirror.example/a?b"), "https:// source grammar"),
    (ftp_source(location=""), "https:// source grammar"),
    (f"http://{FTP_USERINFO}@10.0.2.2", "credential-free"),
    (f"https://{FTP_USERINFO}@mirror.example", "credential-free"),
)
INTERRUPTIBLE_CLI = (
    "import signal, sys; from scripts import iso_chain; "
    "iso_chain.MAX_INSTALL_CAPTURE_BYTES = 1; "
    "signal.signal(signal.SIGHUP, signal.SIG_DFL); "
    "signal.signal(signal.SIGTERM, signal.SIG_DFL); "
    "raise SystemExit(iso_chain.main())"
)
FAKE_INSTALL_TOOL = """#!{python}
import os, pathlib, sys, time
name = pathlib.Path(sys.argv[0]).name
if name == "qemu-img" and os.environ["FAKE_HANG"] != name:
    pathlib.Path(sys.argv[4]).write_bytes(b"fresh")
    sys.exit(0)
for value in sys.argv:
    if value.startswith("filter-dump,"):
        capture = open(value.rsplit("file=", 1)[1], "wb")
pid = pathlib.Path(os.environ["FAKE_PIDS"], name + ".tmp")
pid.write_text(str(os.getpid()))
pid.replace(pid.with_suffix(""))
time.sleep(60)
"""


def manifest_data(**changes):
    profile = {
        "distribution": "fedora",
        "release": "44",
        "kernel": {"path": "/repository/ppc/ppc64/vmlinuz", "size": 6, "sha256": "1" * 64},
        "initramfs": {
            "path": "/repository/ppc/ppc64/initrd.img",
            "size": 9,
            "sha256": "2" * 64,
        },
        "repository": {
            "path": "/repository",
            "treeinfo": {"size": 10, "sha256": "3" * 64},
            "repomd": {"size": 11, "sha256": "4" * 64},
        },
        "kickstart": {
            "path": "/profiles/fedora-44/ks.cfg",
            "size": 12,
            "sha256": "5" * 64,
        },
        "minimum_memory_mib": 4096,
    }
    data = {
        "version": 4,
        "lpar": "sys-r1",
        "network": {
            "mac": "52:54:00:12:34:56",
            "address": "10.0.2.15/24",
            "routes": [{"destination": "0.0.0.0/0", "gateway": "10.0.2.2"}],
            "dns": ["10.0.2.3"],
        },
        "source": DEFAULT_SOURCE,
        "profiles": {"fedora": profile, "rescue": profile},
        "selected_profile": "fedora",
    }
    data.update(changes)
    return data


def fedora_profile():
    profile = dict(manifest_data()["profiles"]["fedora"])
    del profile["kickstart"]
    return profile


def ubuntu_profile():
    return {
        "distribution": "ubuntu",
        "release": "26.04.1",
        "kernel": {"path": "/ubuntu/netboot/ppc64el/linux", "size": 6, "sha256": "6" * 64},
        "initramfs": {
            "path": "/ubuntu/netboot/ppc64el/initrd",
            "size": 9,
            "sha256": "7" * 64,
        },
        "live_iso": {
            "path": "/ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso",
            "size": 13,
            "sha256": "8" * 64,
        },
        "minimum_memory_mib": 4096,
    }


def ubuntu_manifest_data(**changes):
    return manifest_data(
        **{"profiles": {"ubuntu": ubuntu_profile()}, "selected_profile": "ubuntu", **changes}
    )


def rocky_profile():
    base = "/pub/rocky/9.8/BaseOS/ppc64le/os"
    return {
        "distribution": "rocky",
        "release": "9.8",
        "kernel": {"path": f"{base}/ppc/ppc64/vmlinuz", "size": 6, "sha256": "a" * 64},
        "initramfs": {"path": f"{base}/ppc/ppc64/initrd.img", "size": 9, "sha256": "b" * 64},
        "repository": {
            "path": base,
            "treeinfo": {"size": 10, "sha256": "c" * 64},
            "repomd": {"size": 11, "sha256": "d" * 64},
        },
        "minimum_memory_mib": 4096,
    }


def rocky_manifest_data(**changes):
    return manifest_data(
        **{"profiles": {"rocky": rocky_profile()}, "selected_profile": "rocky", **changes}
    )


def rhel_profile(release="9.8"):
    profile = rocky_profile()
    base = "/pub/rhel/9.8/BaseOS/ppc64le/os"
    profile["kernel"]["path"] = f"{base}/ppc/ppc64/vmlinuz"
    profile["initramfs"]["path"] = f"{base}/ppc/ppc64/initrd.img"
    profile["repository"]["path"] = base
    return {**profile, "distribution": "rhel", "release": release}


def rhel_manifest_data(**changes):
    return manifest_data(
        **{"profiles": {"rhel": rhel_profile()}, "selected_profile": "rhel", **changes}
    )


def opensuse_profile():
    base = "/distribution/leap/15.6/repo/oss"
    return {
        "distribution": "opensuse",
        "release": "15.6",
        "kernel": {"path": f"{base}/boot/ppc64le/linux", "size": 6, "sha256": "e" * 64},
        "initramfs": {"path": f"{base}/boot/ppc64le/initrd", "size": 9, "sha256": "f" * 64},
        "repository": {"path": base},
        "minimum_memory_mib": 4096,
    }


def opensuse_manifest_data(**changes):
    return manifest_data(
        **{"profiles": {"opensuse": opensuse_profile()}, "selected_profile": "opensuse", **changes}
    )


def target_request(**changes):
    network = dict(manifest_data()["network"])
    del network["mac"]
    data = {
        "format": "iso-chain-target-v1",
        "profile": "rocky-9.8",
        "lpar": "sys-r1",
        "mac": "52:54:00:12:34:56",
        "network": network,
        "operation_binding": "0" * 32,
    }
    data.update(changes)
    return data


def base_manifest(**changes):
    data = {
        "version": 4,
        "source": "http://10.0.2.2:8000",
        "profiles": {"rocky": rocky_profile(), "ubuntu": ubuntu_profile()},
    }
    data.update(changes)
    return data


# ADR 0033's fixed in-target settings script, pinned independently of the module constant.
EXPECTED_UBUNTU_SETTINGS_SCRIPT = (
    "set -eu\n"
    '[ -f "/usr/share/zoneinfo/$1" ]\n'
    'ln -sf "/usr/share/zoneinfo/$1" /etc/localtime\n'
    "printf '%s\\n' \"$1\" >/etc/timezone\n"
    'locale-gen "$2"\n'
    'update-locale "LANG=$2"\n'
)


def ubuntu_settings_step(timezone, locale):
    return [
        "curtin",
        "in-target",
        "--target=/target",
        "--",
        "sh",
        "-c",
        EXPECTED_UBUNTU_SETTINGS_SCRIPT,
        "sh",
        timezone,
        locale,
    ]


def install_data(distribution="rocky", **changes):
    return {
        "preset": {
            "id": "rocky-9.8-minimal" if distribution == "rocky" else "ubuntu-26.04.1-server",
            "revision": 1,
        },
        "timezone": "UTC" if distribution == "rocky" else "Etc/UTC",
        "locale": "en_US.UTF-8",
        "keyboard": "us",
        "packages": [],
        **changes,
    }


class TargetRequestTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = self.root / "target.json"
        self.base = self.root / "base.json"
        self.base.write_text(json.dumps(base_manifest()))

    def compose(self, request):
        self.target.write_text(json.dumps(request))
        return iso_chain.load_manifest_bytes(
            iso_chain.compose_target_manifest(self.target, self.base)
        )

    def test_composes_one_profile_manifest(self):
        manifest, _, _ = self.compose(target_request())
        self.assertEqual([name for name, _ in manifest.profiles], ["rocky"])
        self.assertEqual(manifest.selected_profile, "rocky")
        self.assertEqual(manifest.network.mac, "52:54:00:12:34:56")
        self.assertEqual(manifest.operation_binding, "0" * 32)
        unbound = target_request()
        del unbound["operation_binding"]
        self.assertIsNone(self.compose(unbound)[0].operation_binding)

    def test_rejects_bad_requests_without_echo(self):
        opaque = "opaque-request-value"
        network = target_request()["network"]
        cases = [
            target_request(format="iso-chain-target-v2"),
            target_request(profile="fedora-44"),
            target_request(profile=[opaque]),
            target_request(ssh_authorized_keys=[opaque]),
            target_request(ssh_authorized_keys=[opaque + "\n"], login_user="core"),
            target_request(ssh_authorized_keys=[KEY], login_user=opaque.upper()),
            target_request(network=dict(network, address=opaque)),
            target_request(network=dict(network, mac=opaque)),
            target_request(mac=opaque),
            target_request(lpar=opaque.upper()),
            target_request(profile="ubuntu-26.04.1", network=dict(network, dns=["10.0.2.3"] * 3)),
        ]
        for request in cases:
            with (
                self.subTest(request=request),
                self.assertRaises(iso_chain.ValidationError) as caught,
            ):
                self.compose(request)
            self.assertNotIn(opaque, str(caught.exception))
        bases = [
            (base_manifest(profiles={"rocky": rocky_profile(), "rocky2": rocky_profile()}), "one"),
            (base_manifest(lpar="sys-r1"), "base"),
            (base_manifest(profiles=[rocky_profile()]), "base.profiles"),
            (base_manifest(profiles={}), "base.profiles"),
        ]
        for base, message in bases:
            self.base.write_text(json.dumps(base))
            with (
                self.subTest(base=base),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.compose(target_request())
        self.base.write_text(json.dumps(base_manifest()))
        self.target.write_text("[" * (iso_chain.MAX_MANIFEST_BYTES + 1))
        with self.assertRaisesRegex(iso_chain.ValidationError, "target file: exceeds 2 MiB"):
            iso_chain.compose_target_manifest(self.target, self.base)
        self.target.write_text("[" * iso_chain.MAX_MANIFEST_BYTES)
        with self.assertRaisesRegex(iso_chain.ValidationError, "target JSON: invalid"):
            iso_chain.compose_target_manifest(self.target, self.base)
        with self.assertRaisesRegex(iso_chain.ValidationError, "manifest JSON: invalid"):
            iso_chain.load_manifest_bytes(b"[" * (64 * 1024))
        self.target.write_text('{"format": "iso-chain-target-v1", "format": "x"}')
        with self.assertRaisesRegex(iso_chain.ValidationError, "duplicate key"):
            iso_chain.compose_target_manifest(self.target, self.base)

    def test_composes_hostname_for_v1_and_v2(self):
        name = "node.example.test"
        manifest, canonical, digest = self.compose(target_request(hostname=name))
        self.assertEqual((manifest.hostname, manifest.lpar), (name, "sys-r1"))
        self.assertIn(b'"hostname":"node.example.test"', canonical)
        self.assertNotEqual(digest, self.compose(target_request())[2])
        self.assertIsNone(self.compose(target_request())[0].hostname)
        manifest, _, _ = self.compose_v2(self.v2(hostname=name))
        self.assertEqual((manifest.hostname, manifest.lpar), (name, "sys-r1"))
        self.assertIsNone(self.compose_v2(self.v2())[0].hostname)
        opaque = "opaque-request-host"
        too_long = "a" * 32 + "." + "b" * 32
        for request, compose in (
            (target_request(hostname=too_long), self.compose),
            (self.v2(hostname=too_long), self.compose_v2),
            (target_request(hostname=opaque.upper()), self.compose),
            (self.v2(hostname=opaque + "_"), self.compose_v2),
        ):
            with (
                self.subTest(request=request),
                self.assertRaises(iso_chain.ValidationError) as caught,
            ):
                compose(request)
            self.assertNotIn(opaque, str(caught.exception))

    def test_composes_login_admin_for_v1_and_v2(self):
        login = {"ssh_authorized_keys": [KEY], "login_user": "core"}
        plain, plain_canonical, plain_digest = self.compose(target_request(**login))
        self.assertFalse(plain.login_admin)
        self.assertNotIn(b"login_admin", plain_canonical)
        manifest, canonical, digest = self.compose(target_request(login_admin=True, **login))
        self.assertTrue(manifest.login_admin)
        self.assertIn(b'"login_admin":true', canonical)
        self.assertNotEqual(digest, plain_digest)
        self.assertTrue(self.compose_v2(self.v2(login_admin=True))[0].login_admin)
        self.assertFalse(self.compose_v2(self.v2())[0].login_admin)
        opaque = "opaque-request-admin"
        for request, compose in (
            (target_request(login_admin=False, **login), self.compose),
            (target_request(login_admin=opaque, **login), self.compose),
            (target_request(login_admin=True), self.compose),
            (self.v2(login_admin=1), self.compose_v2),
            (self.v2(login_admin="true"), self.compose_v2),
        ):
            with (
                self.subTest(request=request),
                self.assertRaisesRegex(iso_chain.ValidationError, "login_admin") as caught,
            ):
                compose(request)
            self.assertNotIn(opaque, str(caught.exception))
        shared = {"format": "iso-chain-block-v1", "login_admin": True}
        with self.assertRaisesRegex(iso_chain.ValidationError, "block"):
            self.compose_v2(self.v2(), shared)

    def test_composes_failure_poweroff_for_v1_and_v2(self):
        plain, plain_canonical, plain_digest = self.compose(target_request())
        self.assertFalse(plain.failure_poweroff)
        self.assertNotIn(b"failure_poweroff", plain_canonical)
        manifest, canonical, digest = self.compose(target_request(failure_poweroff=True))
        self.assertTrue(manifest.failure_poweroff)
        self.assertIn(b'"failure_poweroff":true', canonical)
        self.assertNotEqual(digest, plain_digest)
        self.assertTrue(self.compose_v2(self.v2(failure_poweroff=True))[0].failure_poweroff)
        self.assertFalse(self.compose_v2(self.v2())[0].failure_poweroff)
        opaque = "opaque-request-poweroff"
        for request, compose in (
            (target_request(failure_poweroff=False), self.compose),
            (target_request(failure_poweroff=opaque), self.compose),
            (self.v2(failure_poweroff=1), self.compose_v2),
            (self.v2(failure_poweroff="true"), self.compose_v2),
        ):
            with (
                self.subTest(request=request),
                self.assertRaisesRegex(iso_chain.ValidationError, "failure_poweroff") as caught,
            ):
                compose(request)
            self.assertNotIn(opaque, str(caught.exception))
        shared = {"format": "iso-chain-block-v1", "failure_poweroff": True}
        with self.assertRaisesRegex(iso_chain.ValidationError, "block"):
            self.compose_v2(self.v2(), shared)

    def test_composes_overwrite_disk_for_v1_and_v2(self):
        plain, plain_canonical, plain_digest = self.compose(target_request())
        self.assertFalse(plain.overwrite_disk)
        self.assertNotIn(b"overwrite_disk", plain_canonical)
        manifest, canonical, digest = self.compose(target_request(overwrite_disk=True))
        self.assertTrue(manifest.overwrite_disk)
        self.assertIn(b'"overwrite_disk":true', canonical)
        self.assertNotEqual(digest, plain_digest)
        self.assertTrue(self.compose_v2(self.v2(overwrite_disk=True))[0].overwrite_disk)
        self.assertFalse(self.compose_v2(self.v2())[0].overwrite_disk)
        opaque = "opaque-request-overwrite"
        for request, compose in (
            (target_request(overwrite_disk=False), self.compose),
            (target_request(overwrite_disk=opaque), self.compose),
            (self.v2(overwrite_disk=1), self.compose_v2),
            (self.v2(overwrite_disk="true"), self.compose_v2),
        ):
            with (
                self.subTest(request=request),
                self.assertRaisesRegex(iso_chain.ValidationError, "overwrite_disk") as caught,
            ):
                compose(request)
            self.assertNotIn(opaque, str(caught.exception))
        shared = {"format": "iso-chain-block-v1", "overwrite_disk": True}
        with self.assertRaisesRegex(iso_chain.ValidationError, "block"):
            self.compose_v2(self.v2(), shared)

    def test_composes_login_values(self):
        manifest, canonical, _ = self.compose(
            target_request(ssh_authorized_keys=[KEY], login_user="core")
        )
        self.assertEqual(manifest.ssh_authorized_keys, (KEY,))
        self.assertEqual(manifest.login_user, "core")
        self.assertIn(b'"login_user":"core"', canonical)
        self.assertIn(b'"ssh_authorized_keys":["' + KEY.encode() + b'"]', canonical)

    def test_composes_ftp_base_source(self):
        self.base.write_text(json.dumps(base_manifest(source=ftp_source(location="192.0.2.2"))))
        manifest, _, _ = self.compose(target_request())
        self.assertEqual(manifest.source, ftp_source(location="192.0.2.2"))

    def test_reserved_accounts(self):
        login = {"login_user": "www-data", "ssh_authorized_keys": [KEY]}
        with self.assertRaisesRegex(iso_chain.ValidationError, "login_user: must not"):
            self.compose(target_request(**login))
        with self.assertRaisesRegex(iso_chain.ValidationError, "login_user: must not"):
            self.compose_v2(self.v2(**login))
        with self.assertRaisesRegex(iso_chain.ValidationError, "login_user: must not"):
            self.compose_v2(self.v2(), {"format": "iso-chain-block-v1", **login})
        manifest, _, _ = self.compose_v2(self.v2(login_user="www-data2"))
        self.assertEqual(manifest.login_user, "www-data2")

    def test_refuses_root_as_the_login_user(self):
        canary = "ssh-ed25519 AAAA private-canary"
        for profile in ("rocky-9.8", "ubuntu-26.04.1"):
            request = target_request(
                profile=profile, ssh_authorized_keys=[canary], login_user="root"
            )
            with (
                self.subTest(profile=profile),
                self.assertRaisesRegex(iso_chain.ValidationError, "login_user") as caught,
            ):
                self.compose(request)
            self.assertNotIn("private-canary", str(caught.exception))
        for preset in ("rocky-9.8-minimal", "ubuntu-26.04.1-server"):
            requests = (
                (self.v2(preset={"id": preset, "revision": 1}, login_user="root"), None),
                (
                    self.v2(preset={"id": preset, "revision": 1}),
                    {"format": "iso-chain-block-v1", "login_user": "root"},
                ),
            )
            for request, block in requests:
                with (
                    self.subTest(preset=preset, block=block),
                    self.assertRaisesRegex(iso_chain.ValidationError, "login_user") as caught,
                ):
                    self.compose_v2(request, block)
                self.assertNotIn("private-canary", str(caught.exception))

    def test_accepts_maximal_escaped_request(self):
        keys = ["\U0001f600" * iso_chain.MAX_KEY_LENGTH] * iso_chain.MAX_KEYS
        manifest, _, _ = self.compose(target_request(ssh_authorized_keys=keys, login_user="core"))
        self.assertEqual(manifest.ssh_authorized_keys, tuple(keys))

    def v2(self, **changes):
        request = target_request()
        request.pop("profile")
        request.update(
            format="iso-chain-target-v2",
            preset={"id": "rocky-9.8-minimal", "revision": 1},
            login_user="example_user",
            ssh_authorized_keys=[KEY],
        )
        request.update(changes)
        return request

    def compose_v2(self, request, block=None):
        self.target.write_text(json.dumps(request))
        path = None
        if block is not None:
            path = self.root / "block.json"
            path.write_text(json.dumps(block))
        return iso_chain.load_manifest_bytes(
            iso_chain.compose_target_manifest(self.target, self.base, path)
        )

    def test_v2_layers(self):
        block = {
            "format": "iso-chain-block-v1",
            "network": self.v2()["network"],
            "install": {"timezone": "Europe/London", "packages": ["tmux", "vim"]},
            "login_user": "block_user",
            "ssh_authorized_keys": ["block-key"],
        }
        del block["network"]["address"]
        request = self.v2(network={"address": "10.0.2.20/24", "dns": []}, install={"packages": []})
        manifest, canonical, _ = self.compose_v2(request, block)
        self.assertEqual(manifest.install.packages, ())
        self.assertEqual(manifest.install.timezone, "Europe/London")
        self.assertEqual(manifest.network.dns, ())
        self.assertEqual(manifest.login_user, "example_user")
        self.assertEqual(manifest.ssh_authorized_keys, (KEY,))
        del request["install"]
        del request["login_user"]
        del request["ssh_authorized_keys"]
        inherited = self.compose_v2(request, block)[0]
        self.assertEqual(inherited.install.packages, ("tmux", "vim"))
        self.assertEqual(inherited.login_user, "block_user")
        self.assertEqual(inherited.network.address, manifest.network.address)
        self.assertEqual(canonical, iso_chain._canonical_bytes(iso_chain._manifest_data(manifest)))

    def test_v2_overridden_invalid(self):
        invalid = [
            {"install": {"timezone": "secret-value"}},
            {"install": {"packages": ["--bad"]}},
            {"install": None},
            {"network": None},
            {"network": {"routes": []}},
            {"network": {"routes": [{"destination": "0.0.0.0/0", "gateway": "192.0.2.1"}]}},
            {"network": {"dns": ["secret-value"]}},
            {"login_user": "block_user"},
            {"login_user": "block_user", "ssh_authorized_keys": ["-secret-value"]},
        ]
        for change in invalid:
            with (
                self.subTest(change=change),
                self.assertRaises(iso_chain.ValidationError) as caught,
            ):
                self.compose_v2(
                    self.v2(install={"packages": []}), {"format": "iso-chain-block-v1", **change}
                )
            self.assertNotIn("secret-value", str(caught.exception))
        request = self.v2(preset={"id": "ubuntu-26.04.1-server", "revision": 1})
        for change in (
            {"install": {"packages": ["tmux"]}},
            {"login_user": "root", "ssh_authorized_keys": [KEY]},
            {"network": {"dns": ["10.0.2.1"] * 3}},
            {
                "network": {
                    "routes": request["network"]["routes"]
                    + [{"destination": "192.0.2.0/24", "gateway": "10.0.2.1"}]
                }
            },
        ):
            with self.subTest(change=change), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(request, {"format": "iso-chain-block-v1", **change})

    def test_v2_shapes(self):
        for field in ("lpar", "mac", "network", "preset"):
            request = self.v2()
            del request[field]
            with self.subTest(field=field), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(request)
        for field, value in (
            ("preset", None),
            ("preset", {"id": "rocky-9.8-minimal", "revision": True}),
            ("preset", {"id": "rocky-9.8-minimal", "revision": 2}),
            ("preset", {"id": "unknown", "revision": 1}),
            ("install", {"unknown": "secret-value"}),
            ("install", []),
            ("install", {"locale": None}),
            ("network", {"dns": []}),
        ):
            with (
                self.subTest(field=field, value=value),
                self.assertRaises(iso_chain.ValidationError),
            ):
                self.compose_v2(self.v2(**{field: value}))
        for block in (
            {},
            {"format": "bad"},
            {"format": "iso-chain-block-v1", "lpar": "example"},
            {"format": "iso-chain-block-v1", "network": {"address": "10.0.2.20/24"}},
        ):
            with self.subTest(block=block), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(self.v2(), block)
        self.compose_v2(self.v2(install={}), {"format": "iso-chain-block-v1", "network": {}})

        invalid = [None, False, 1, "", [], {"unknown": "private-sentinel"}]
        for field in ("install", "preset", "network"):
            for value in invalid:
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(iso_chain.ValidationError),
                ):
                    self.compose_v2(self.v2(**{field: value}))
        for value in (None, False, "1", 0, 2):
            with self.subTest(revision=value), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(self.v2(preset={"id": "rocky-9.8-minimal", "revision": value}))
        for value in (
            ["tmux", "tmux"],
            ["@group"],
            ["-excluded"],
            ["a b"],
            ["x;id"],
            ["x*"],
            ["x=1"],
            ["https://example.invalid"],
            [True],
            None,
        ):
            with self.subTest(packages=value), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(self.v2(install={"packages": value}))
        for value in (None, False, "", [], {"id": "rocky-9.8-minimal", "revision": 1, "secret": 1}):
            with self.subTest(preset=value), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(self.v2(preset=value))
        request = self.v2()
        del request["ssh_authorized_keys"]
        with self.assertRaises(iso_chain.ValidationError):
            self.compose_v2(request)
        del request["login_user"]
        with self.assertRaises(iso_chain.ValidationError):
            self.compose_v2(request)

    def test_v2_bounds(self):
        request = self.v2(install={"packages": ["a" * 128 + str(i) for i in range(64)]})
        with self.assertRaises(iso_chain.ValidationError):
            self.compose_v2(request)
        request["install"]["packages"] = ["p" + str(i) for i in range(64)]
        self.compose_v2(request)
        request["install"]["packages"].append("extra")
        with self.assertRaises(iso_chain.ValidationError):
            self.compose_v2(request)
        self.target.write_text(json.dumps(self.v2()))
        block = self.root / "block.json"
        for encoded in (
            b" " * (iso_chain.MAX_MANIFEST_BYTES + 1),
            b"\xff",
            b'{"format":1,"format":2}',
        ):
            block.write_bytes(encoded)
            with (
                self.subTest(encoded_length=len(encoded)),
                self.assertRaises(iso_chain.ValidationError),
            ):
                iso_chain.compose_target_manifest(self.target, self.base, block)
        self.base.write_text(json.dumps(base_manifest(profiles={"rocky": rocky_profile()})))
        canonical = self.compose_v2(self.v2())[1]
        with mock.patch.object(iso_chain, "MAX_MANIFEST_BYTES", len(canonical)):
            self.compose_v2(self.v2())
        with (
            mock.patch.object(iso_chain, "MAX_MANIFEST_BYTES", len(canonical) - 1),
            self.assertRaises(iso_chain.ValidationError),
        ):
            self.compose_v2(self.v2())

        for count in (1, 16):
            self.compose_v2(self.v2(ssh_authorized_keys=["k" * 8192] * count))
        for keys in ([], ["k"] * 17, ["k" * 8193]):
            with self.subTest(keys_length=len(keys)), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(self.v2(ssh_authorized_keys=keys))
        routes = [{"destination": "0.0.0.0/0", "gateway": "10.0.2.1"}]
        routes += [
            {"destination": f"192.0.{index}.0/24", "gateway": "10.0.2.1"} for index in range(15)
        ]
        self.compose_v2(
            self.v2(network={"address": "10.0.2.20/24", "routes": routes, "dns": ["10.0.2.1"] * 3})
        )
        for network in (
            {
                "address": "10.0.2.20/24",
                "routes": routes + [{"destination": "198.51.100.0/24", "gateway": "10.0.2.1"}],
            },
            {"address": "10.0.2.20/24", "routes": routes, "dns": ["10.0.2.1"] * 4},
        ):
            with self.subTest(network=network), self.assertRaises(iso_chain.ValidationError):
                self.compose_v2(self.v2(network=network))
        self.compose_v2(self.v2(install={"packages": ["p" * 128]}))

    def test_v1_bytes(self):
        request = target_request()
        self.target.write_text(json.dumps(request))
        expected = {
            "version": 4,
            "lpar": request["lpar"],
            "network": {"mac": request["mac"], **request["network"]},
            "source": base_manifest()["source"],
            "profiles": {"rocky": rocky_profile()},
            "selected_profile": "rocky",
            "operation_binding": request["operation_binding"],
        }
        self.assertEqual(
            iso_chain.compose_target_manifest(self.target, self.base), json.dumps(expected).encode()
        )


class ManifestV4Tests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)

    def load(self, data, name="manifest.json"):
        path = self.root / name
        path.write_text(json.dumps(data))
        return iso_chain.load_manifest(path)

    def test_duplicate_json_keys_keep_their_diagnostic(self):
        with self.assertRaisesRegex(iso_chain.ValidationError, "^manifest JSON: duplicate key$"):
            iso_chain.load_manifest_bytes(b'{"PRIVATE_KEY_CANARY":1,"PRIVATE_KEY_CANARY":2}')

    def test_operation_binding_is_optional_and_exact(self):
        manifest, _, digest = self.load(manifest_data())
        self.assertIsNone(manifest.operation_binding)
        bound, bound_canonical, bound_digest = self.load(manifest_data(operation_binding="0" * 32))
        self.assertEqual(bound.operation_binding, "0" * 32)
        self.assertIn(b'"operation_binding":"' + b"0" * 32 + b'"', bound_canonical)
        self.assertNotEqual(digest, bound_digest)
        rebuilt = json.dumps(
            iso_chain._manifest_data(bound),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        self.assertEqual(rebuilt.encode() + b"\n", bound_canonical)
        for value in ("A" * 32, "0" * 31, 7, None, "opaque-binding-value"):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(iso_chain.ValidationError, "operation_binding") as caught,
            ):
                self.load(manifest_data(operation_binding=value))
            self.assertNotIn("opaque-binding-value", str(caught.exception))

    def test_hostname_is_optional_digest_bound_and_exact(self):
        plain, plain_canonical, plain_digest = self.load(manifest_data())
        self.assertIsNone(plain.hostname)
        self.assertEqual(plain.host_name, "sys-r1")
        self.assertNotIn(b"hostname", plain_canonical)
        longest = "a" * 31 + "." + "b" * 32
        self.assertEqual(len(longest), iso_chain.MAX_HOSTNAME_LENGTH)
        for value in ("node", "node.example.test", "0.1-a.b", "a" * 63, longest):
            with self.subTest(value=value):
                manifest, canonical, digest = self.load(manifest_data(hostname=value))
                self.assertEqual((manifest.hostname, manifest.host_name), (value, value))
                self.assertIn(b'"hostname":"' + value.encode() + b'"', canonical)
                self.assertNotEqual(digest, plain_digest)
                rebuilt = iso_chain._canonical_bytes(iso_chain._manifest_data(manifest))
                self.assertEqual(rebuilt, canonical)
        opaque = "opaque-host"
        invalid = [
            "",
            7,
            None,
            [opaque],
            "A" + opaque,
            opaque + "_x",
            opaque + ".",
            "." + opaque,
            opaque + "..x",
            opaque + ".-x",
            opaque + "-.x",
            "-" + opaque,
            opaque + "-",
            opaque + ".\u043a",
            opaque + " x",
            "a" * 64,
            "a" * 32 + "." + "b" * 32,
            "a" * 31 + "." + "b" * 33,
            "a" * 63 + "." + "b" * 64,
            ".".join(["a" * 63] * 4),
        ]
        for value in invalid:
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(iso_chain.ValidationError, "hostname") as caught,
            ):
                self.load(manifest_data(hostname=value))
            self.assertNotIn(opaque, str(caught.exception))

    def test_login_admin_is_optional_digest_bound_and_exact(self):
        login = {"ssh_authorized_keys": [KEY], "login_user": "core"}
        plain, plain_canonical, plain_digest = self.load(manifest_data(**login))
        self.assertFalse(plain.login_admin)
        self.assertNotIn(b"login_admin", plain_canonical)
        manifest, canonical, digest = self.load(manifest_data(login_admin=True, **login))
        self.assertTrue(manifest.login_admin)
        self.assertIn(b'"login_admin":true', canonical)
        self.assertNotEqual(digest, plain_digest)
        self.assertEqual(iso_chain._canonical_bytes(iso_chain._manifest_data(manifest)), canonical)
        self.assertEqual(
            iso_chain._kernel_arguments(manifest, "0" * 64, "fedora"),
            iso_chain._kernel_arguments(plain, "0" * 64, "fedora"),
        )
        opaque = "opaque-admin"
        for value in (False, 0, 1, None, "true", opaque, [True]):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(iso_chain.ValidationError, "login_admin") as caught,
            ):
                self.load(manifest_data(login_admin=value, **login))
            self.assertNotIn(opaque, str(caught.exception))
        with self.assertRaisesRegex(iso_chain.ValidationError, "login_admin: requires login_user"):
            self.load(manifest_data(login_admin=True))

    def test_failure_poweroff_is_optional_digest_bound_and_exact(self):
        plain, plain_canonical, plain_digest = self.load(manifest_data())
        self.assertFalse(plain.failure_poweroff)
        self.assertNotIn(b"failure_poweroff", plain_canonical)
        manifest, canonical, digest = self.load(manifest_data(failure_poweroff=True))
        self.assertTrue(manifest.failure_poweroff)
        self.assertIn(b'"failure_poweroff":true', canonical)
        self.assertNotEqual(digest, plain_digest)
        self.assertEqual(iso_chain._canonical_bytes(iso_chain._manifest_data(manifest)), canonical)
        opaque = "opaque-poweroff"
        for value in (False, 0, 1, None, "true", opaque, [True]):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(iso_chain.ValidationError, "failure_poweroff") as caught,
            ):
                self.load(manifest_data(failure_poweroff=value))
            self.assertNotIn(opaque, str(caught.exception))
        with self.assertRaisesRegex(iso_chain.ValidationError, "duplicate"):
            iso_chain.load_manifest_bytes(
                json.dumps(manifest_data()).encode()[:-1] + b',"failure_poweroff":true,'
                b'"failure_poweroff":true}'
            )

    def test_overwrite_disk_is_optional_digest_bound_and_exact(self):
        plain, plain_canonical, plain_digest = self.load(manifest_data())
        self.assertFalse(plain.overwrite_disk)
        self.assertNotIn(b"overwrite_disk", plain_canonical)
        manifest, canonical, digest = self.load(manifest_data(overwrite_disk=True))
        self.assertTrue(manifest.overwrite_disk)
        self.assertIn(b'"overwrite_disk":true', canonical)
        self.assertNotEqual(digest, plain_digest)
        self.assertEqual(iso_chain._canonical_bytes(iso_chain._manifest_data(manifest)), canonical)
        opaque = "opaque-overwrite"
        for value in (False, 0, 1, None, "true", opaque, [True]):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(iso_chain.ValidationError, "overwrite_disk") as caught,
            ):
                self.load(manifest_data(overwrite_disk=value))
            self.assertNotIn(opaque, str(caught.exception))

    def test_login_values_are_optional_bounded_and_not_echoed(self):
        keyless, plain, plain_digest = self.load(manifest_data())
        self.assertNotIn(b"login_user", plain)
        self.assertNotIn(b"ssh_authorized_keys", plain)
        self.assertEqual((keyless.ssh_authorized_keys, keyless.login_user), ((), None))
        keys = [KEY, "ssh-ed25519 AAAA \u043a\u043b\u044e\u0447"]
        manifest, canonical, digest = self.load(
            manifest_data(ssh_authorized_keys=keys, login_user="core")
        )
        self.assertEqual(manifest.ssh_authorized_keys, tuple(keys))
        self.assertEqual(manifest.login_user, "core")
        self.assertNotEqual(digest, plain_digest)
        self.assertEqual(iso_chain._canonical_bytes(iso_chain._manifest_data(manifest)), canonical)
        self.assertEqual(iso_chain._canonical_bytes(iso_chain._manifest_data(keyless)), plain)
        opaque = "opaque-login"
        cases = [
            ({"ssh_authorized_keys": [opaque]}, "must appear together"),
            ({"login_user": opaque}, "must appear together"),
            ({"ssh_authorized_keys": [], "login_user": "core"}, "1 to 16 keys"),
            ({"ssh_authorized_keys": [KEY] * 17, "login_user": "core"}, "1 to 16 keys"),
            ({"ssh_authorized_keys": opaque, "login_user": "core"}, "1 to 16 keys"),
            ({"ssh_authorized_keys": [7], "login_user": "core"}, r"\[0\]"),
            ({"ssh_authorized_keys": [""], "login_user": "core"}, r"\[0\]"),
            ({"ssh_authorized_keys": [KEY, "a" * 8193], "login_user": "core"}, r"\[1\]"),
            ({"ssh_authorized_keys": [opaque + "\nb"], "login_user": "core"}, r"\[0\]"),
            ({"ssh_authorized_keys": [opaque + "\u2028"], "login_user": "core"}, r"\[0\]"),
            ({"ssh_authorized_keys": [KEY], "login_user": "Opaque-login"}, "login_user"),
            ({"ssh_authorized_keys": [KEY], "login_user": "0" + opaque}, "login_user"),
            ({"ssh_authorized_keys": [KEY], "login_user": "a" * 33}, "login_user"),
            ({"ssh_authorized_keys": [KEY], "login_user": 7}, "login_user"),
            ({"ssh_authorized_keys": [KEY], "login_user": opaque + "\n"}, "login_user"),
        ]
        for changes, message in cases:
            with (
                self.subTest(changes=changes),
                self.assertRaisesRegex(iso_chain.ValidationError, message) as caught,
            ):
                self.load(manifest_data(**changes))
            self.assertNotIn(opaque, str(caught.exception))
        self.load(manifest_data(ssh_authorized_keys=["a" * 8192] * 16, login_user="_" + "a" * 31))

    def test_ubuntu_profile_parses_exact_fields(self):
        manifest, _, _ = self.load(ubuntu_manifest_data())
        profile = manifest.profile("ubuntu")
        self.assertEqual(profile.live_iso.path, "/ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso")
        self.assertEqual(profile.live_iso.size, 13)
        self.assertIsNone(profile.repository)
        self.assertIsNone(profile.kickstart)

    def test_ubuntu_profile_rejects_shape_and_release_without_echoing_input(self):
        fedora = manifest_data()["profiles"]["fedora"]
        cases = []
        cases.append(dict(ubuntu_profile(), kickstart=fedora["kickstart"]))
        missing = ubuntu_profile()
        del missing["live_iso"]
        cases.append(missing)
        img = ubuntu_profile()
        img["live_iso"] = dict(img["live_iso"], path="/ubuntu/secret-live.img")
        cases.append(img)
        big = ubuntu_profile()
        big["live_iso"] = dict(big["live_iso"], size=4 * 1024**3 + 1)
        cases.append(big)
        cases.append(dict(ubuntu_profile(), release="26.04"))
        cases.append(dict(fedora, distribution="debian"))
        for profile in cases:
            data = ubuntu_manifest_data(profiles={"ubuntu": profile})
            with self.subTest(profile=profile), self.assertRaises(iso_chain.ValidationError) as e:
                self.load(data)
            for leaked in ("secret-live", '26.04"', "debian", str(4 * 1024**3 + 1)):
                self.assertNotIn(leaked, str(e.exception))
        with self.assertRaisesRegex(
            iso_chain.ValidationError,
            "must be fedora/44, opensuse/15.6, rhel/9.0 to 9.8 or 10.0 to 10.3, rocky/9.8, or ubuntu/26.04.1",
        ):
            self.load(ubuntu_manifest_data(profiles={"ubuntu": cases[4]}))

    def test_ubuntu_profile_requires_the_handoff_network_subset(self):
        message = (
            "profiles.<profile>: ubuntu handoff supports only the default route and at most "
            "two DNS servers"
        )
        extra_route = manifest_data()["network"]
        extra_route["routes"].append({"destination": "192.0.2.0/24", "gateway": "10.0.2.2"})
        three_dns = dict(manifest_data()["network"], dns=["10.0.2.3", "10.0.2.4", "10.0.2.5"])
        mixed = manifest_data(network=extra_route)
        mixed["profiles"]["ubuntu"] = ubuntu_profile()
        for data in (
            ubuntu_manifest_data(network=extra_route),
            ubuntu_manifest_data(network=three_dns),
            mixed,
        ):
            with (
                self.subTest(data=data),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.load(data)
        self.load(manifest_data(network=extra_route))
        two_dns = dict(manifest_data()["network"], dns=["10.0.2.3", "10.0.2.4"])
        self.load(ubuntu_manifest_data(network=two_dns))

    def test_ubuntu_kernel_arguments_name_the_live_iso(self):
        manifest, _, digest = self.load(ubuntu_manifest_data())
        arguments = iso_chain._kernel_arguments(manifest, digest, "ubuntu")
        self.assertIn(
            "iso_chain.profile_live_iso_path=/ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso",
            arguments,
        )
        self.assertIn("iso_chain.profile_distribution=ubuntu", arguments)
        self.assertIn("iso_chain.profile_release=26.04.1", arguments)
        for prefix in (
            "iso_chain.profile_repository_path=",
            "iso_chain.profile_treeinfo",
            "iso_chain.profile_repomd",
            "iso_chain.profile_kickstart",
        ):
            self.assertFalse(any(argument.startswith(prefix) for argument in arguments))
        fedora, _, fedora_digest = self.load(manifest_data(), "fedora.json")
        self.assertFalse(
            any(
                argument.startswith("iso_chain.profile_live_iso_path=")
                for argument in iso_chain._kernel_arguments(fedora, fedora_digest, "fedora")
            )
        )

    def test_hostname_reaches_the_kernel_arguments_and_handoffs_only_when_present(self):
        plain, _, plain_digest = self.load(ubuntu_manifest_data())
        named, _, named_digest = self.load(ubuntu_manifest_data(hostname="node.example.test"))
        arguments = iso_chain._kernel_arguments(named, named_digest, "ubuntu")
        self.assertEqual(arguments.index("iso_chain.hostname=node.example.test"), 1)
        self.assertEqual(arguments[0], "iso_chain.lpar=sys-r1")
        plain_arguments = iso_chain._kernel_arguments(plain, plain_digest, "ubuntu")
        self.assertFalse(
            any(argument.startswith("iso_chain.hostname=") for argument in plain_arguments)
        )
        self.assertIn(
            "ip=10.0.2.15::10.0.2.2:255.255.255.0:node.example.test::off:10.0.2.3",
            iso_chain._ubuntu_handoff(named, named.profile("ubuntu"), None),
        )
        suse, _, _ = self.load(opensuse_manifest_data(hostname="node.example.test"), "suse.json")
        self.assertIn(
            "hostname=node.example.test",
            iso_chain._opensuse_handoff(suse, suse.profile("opensuse")),
        )
        entries = lambda config: [line for line in config.splitlines() if "menuentry" in line]
        self.assertEqual(
            entries(iso_chain._grub_config(named, named_digest)),
            entries(iso_chain._grub_config(plain, plain_digest)),
        )

    def test_overwrite_disk_argument_is_added_only_when_set_and_bounded(self):
        token = "iso_chain.overwrite_disk=1"
        plain, _, plain_digest = self.load(manifest_data())
        opted, _, opted_digest = self.load(
            manifest_data(failure_poweroff=True, overwrite_disk=True), "opted.json"
        )
        armed, _, armed_digest = self.load(manifest_data(failure_poweroff=True), "armed.json")
        before = iso_chain._kernel_arguments(armed, armed_digest, "fedora")
        after = iso_chain._kernel_arguments(opted, opted_digest, "fedora")
        self.assertNotIn(token, iso_chain._kernel_arguments(plain, plain_digest, "fedora"))
        self.assertNotIn(token, before)
        self.assertEqual(after.index(token), after.index("iso_chain.failure_poweroff=1") + 1)
        self.assertEqual(
            [argument for argument in after if argument != token],
            [argument.replace(armed_digest, opted_digest) for argument in before],
        )
        prefix = "http://10.0.2.2:8000/p"
        base, _, digest = self.load(manifest_data(source=prefix, overwrite_disk=True), "base.json")
        room = iso_chain.MAX_COMMAND_LINE_BYTES - (
            len(" ".join(iso_chain._kernel_arguments(base, digest, "fedora")).encode()) + 1
        )
        fits, _, digest = self.load(
            manifest_data(source=prefix + "p" * room, overwrite_disk=True), "fit.json"
        )
        iso_chain._kernel_arguments(fits, digest, "fedora")
        over, _, digest = self.load(
            manifest_data(source=prefix + "p" * (room + 1), overwrite_disk=True), "over.json"
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "kernel command line exceeds"):
            iso_chain._kernel_arguments(over, digest, "fedora")

    def test_failure_poweroff_argument_is_added_only_when_set_and_bounded(self):
        plain, _, plain_digest = self.load(manifest_data())
        armed, _, armed_digest = self.load(manifest_data(failure_poweroff=True), "armed.json")
        before = iso_chain._kernel_arguments(plain, plain_digest, "fedora")
        after = iso_chain._kernel_arguments(armed, armed_digest, "fedora")
        self.assertNotIn("iso_chain.failure_poweroff=1", before)
        self.assertEqual(after.index("iso_chain.failure_poweroff=1"), 1)
        self.assertEqual(
            [argument for argument in after if argument != "iso_chain.failure_poweroff=1"],
            [argument.replace(plain_digest, armed_digest) for argument in before],
        )
        prefix = "http://10.0.2.2:8000/p"
        base, _, digest = self.load(
            manifest_data(source=prefix, failure_poweroff=True), "base.json"
        )
        room = iso_chain.MAX_COMMAND_LINE_BYTES - (
            len(" ".join(iso_chain._kernel_arguments(base, digest, "fedora")).encode()) + 1
        )
        fits, _, digest = self.load(
            manifest_data(source=prefix + "p" * room, failure_poweroff=True), "fit.json"
        )
        iso_chain._kernel_arguments(fits, digest, "fedora")
        over, _, digest = self.load(
            manifest_data(source=prefix + "p" * (room + 1), failure_poweroff=True), "over.json"
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "kernel command line exceeds"):
            iso_chain._kernel_arguments(over, digest, "fedora")
        entries = lambda config: [line for line in config.splitlines() if "menuentry" in line]
        self.assertEqual(
            entries(iso_chain._grub_config(armed, armed_digest)),
            entries(iso_chain._grub_config(plain, plain_digest)),
        )

    def test_a_long_hostname_overflows_the_kernel_argument_bound(self):
        name = "a" * 31 + "." + "b" * 32
        self.assertEqual(len(name), iso_chain.MAX_HOSTNAME_LENGTH)
        manifest, _, digest = self.load(manifest_data())
        used = len(" ".join(iso_chain._kernel_arguments(manifest, digest, "fedora")).encode()) + 1
        source = "http://10.0.2.2:8000/" + "p" * (iso_chain.MAX_COMMAND_LINE_BYTES - used - 50)
        manifest, _, digest = self.load(manifest_data(source=source), "fits.json")
        iso_chain._kernel_arguments(manifest, digest, "fedora")
        manifest, _, digest = self.load(manifest_data(source=source, hostname=name), "long.json")
        with self.assertRaisesRegex(iso_chain.ValidationError, "kernel command line exceeds"):
            iso_chain._kernel_arguments(manifest, digest, "fedora")

    def test_ubuntu_handoff_matches_the_static_network(self):
        manifest, _, _ = self.load(ubuntu_manifest_data())
        self.assertEqual(
            iso_chain._ubuntu_handoff(manifest, manifest.profile("ubuntu"), None),
            [
                "ip=10.0.2.15::10.0.2.2:255.255.255.0:sys-r1::off:10.0.2.3",
                "BOOTIF=01-52-54-00-12-34-56",
                "iso-url=http://10.0.2.2:8000/ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso",
                "console=hvc0",
                "ipv6.disable=1",
            ],
        )
        no_dns = dict(manifest_data()["network"], dns=[])
        manifest, _, _ = self.load(ubuntu_manifest_data(network=no_dns), "no-dns.json")
        self.assertEqual(
            iso_chain._ubuntu_handoff(manifest, manifest.profile("ubuntu"), None)[0],
            "ip=10.0.2.15::10.0.2.2:255.255.255.0:sys-r1::off",
        )

    def test_rocky_profile_parses_without_kickstart(self):
        manifest, _, _ = self.load(rocky_manifest_data())
        profile = manifest.profile("rocky")
        self.assertEqual(profile.repository.path, "/pub/rocky/9.8/BaseOS/ppc64le/os")
        self.assertIsNone(profile.kickstart)
        self.assertIsNone(profile.live_iso)

    def test_rocky_profile_rejects_shape_suffix_and_release(self):
        fedora = manifest_data()["profiles"]["fedora"]
        suffix = rocky_profile()
        suffix["repository"] = dict(suffix["repository"], path="/secret/repository")
        cases = (
            (
                dict(rocky_profile(), kickstart=fedora["kickstart"]),
                "profiles.<profile>: unknown field",
            ),
            (suffix, "profiles.<profile>.repository.path: must end in /BaseOS/ppc64le/os"),
            (
                dict(rocky_profile(), release="9"),
                "must be fedora/44, opensuse/15.6, rhel/9.0 to 9.8",
            ),
        )
        for profile, message in cases:
            data = rocky_manifest_data(profiles={"rocky": profile})
            with self.subTest(message=message), self.assertRaises(iso_chain.ValidationError) as e:
                self.load(data)
            self.assertIn(message, str(e.exception))
            self.assertNotIn("secret", str(e.exception))

    def test_rocky_profile_allows_every_network_shape(self):
        network = manifest_data()["network"]
        network["routes"].append({"destination": "192.0.2.0/24", "gateway": "10.0.2.2"})
        network["dns"] = ["10.0.2.3", "10.0.2.4", "10.0.2.5"]
        self.load(rocky_manifest_data(network=network))

    def test_rhel_profile_parses_every_listed_release_without_kickstart(self):
        for release in iso_chain.RHEL_RELEASES:
            with self.subTest(release=release):
                data = rhel_manifest_data(profiles={"rhel": rhel_profile(release)})
                manifest, _, _ = self.load(data)
                profile = manifest.profile("rhel")
                self.assertEqual((profile.distribution, profile.release), ("rhel", release))
                self.assertEqual(profile.repository.path, "/pub/rhel/9.8/BaseOS/ppc64le/os")
                self.assertIsNone(profile.kickstart)
                self.assertIsNone(profile.live_iso)
        self.assertEqual(len(iso_chain.RHEL_RELEASES), 13)

    def test_rhel_profile_rejects_unlisted_releases_shape_and_suffix(self):
        fedora = manifest_data()["profiles"]["fedora"]
        suffix = rhel_profile()
        suffix["repository"] = dict(suffix["repository"], path="/secret/repository")
        release = "must be fedora/44, opensuse/15.6, rhel/9.0 to 9.8 or 10.0 to 10.3"
        cases = [
            (
                dict(rhel_profile(), kickstart=fedora["kickstart"]),
                "profiles.<profile>: unknown field",
            ),
            (suffix, "profiles.<profile>.repository.path: must end in /BaseOS/ppc64le/os"),
        ]
        cases += [
            (rhel_profile(value), release)
            for value in ("9", "10", "9.9", "10.4", "9.80", "09.8", "10.10", " 9.8", "9.8 ")
        ]
        for profile, message in cases:
            data = rhel_manifest_data(profiles={"rhel": profile})
            with self.subTest(message=message), self.assertRaises(iso_chain.ValidationError) as e:
                self.load(data)
            self.assertIn(message, str(e.exception))
            self.assertNotIn("secret", str(e.exception))

    def test_rhel_kernel_arguments_carry_the_repository_and_no_kickstart(self):
        manifest, _, digest = self.load(rhel_manifest_data())
        arguments = iso_chain._kernel_arguments(manifest, digest, "rhel")
        self.assertIn("iso_chain.profile_distribution=rhel", arguments)
        self.assertIn(
            "iso_chain.profile_repository_path=/pub/rhel/9.8/BaseOS/ppc64le/os", arguments
        )
        self.assertIn("iso_chain.profile_treeinfo_size=10", arguments)
        self.assertIn("iso_chain.profile_repomd_sha256=" + "d" * 64, arguments)
        for prefix in ("iso_chain.profile_kickstart", "iso_chain.profile_live_iso_path"):
            self.assertFalse(any(argument.startswith(prefix) for argument in arguments))

    def test_rocky_kernel_arguments_carry_the_repository_and_no_kickstart(self):
        manifest, _, digest = self.load(rocky_manifest_data())
        arguments = iso_chain._kernel_arguments(manifest, digest, "rocky")
        self.assertIn(
            "iso_chain.profile_repository_path=/pub/rocky/9.8/BaseOS/ppc64le/os", arguments
        )
        self.assertIn("iso_chain.profile_treeinfo_size=10", arguments)
        self.assertIn("iso_chain.profile_repomd_sha256=" + "d" * 64, arguments)
        for prefix in ("iso_chain.profile_kickstart", "iso_chain.profile_live_iso_path"):
            self.assertFalse(any(argument.startswith(prefix) for argument in arguments))

    def test_rocky_manifest_data_round_trips_to_the_canonical_digest(self):
        manifest, canonical, digest = self.load(rocky_manifest_data())
        rebuilt = (
            json.dumps(iso_chain._manifest_data(manifest), sort_keys=True, separators=(",", ":"))
            + "\n"
        ).encode()
        self.assertEqual(rebuilt, canonical)
        self.assertEqual(hashlib.sha256(rebuilt).hexdigest(), digest)

    def test_opensuse_profile_parses_with_a_path_only_repository(self):
        manifest, _, _ = self.load(opensuse_manifest_data())
        profile = manifest.profile("opensuse")
        self.assertEqual(profile.repository.path, "/distribution/leap/15.6/repo/oss")
        self.assertIsNone(profile.repository.treeinfo)
        self.assertIsNone(profile.repository.repomd)
        self.assertIsNone(profile.kickstart)
        self.assertIsNone(profile.live_iso)

    def test_opensuse_profile_rejects_shape_and_release_without_echoing_input(self):
        with_treeinfo = opensuse_profile()
        with_treeinfo["repository"] = dict(
            with_treeinfo["repository"], treeinfo={"size": 10, "sha256": "c" * 64}
        )
        secret_path = opensuse_profile()
        secret_path["repository"] = {"path": "/secret?token=1"}
        cases = (
            (with_treeinfo, "profiles.<profile>.repository: unknown field"),
            (dict(opensuse_profile(), release="15.5"), "must be fedora/44, opensuse/15.6, rhel"),
            (secret_path, "profiles.<profile>.repository.path"),
        )
        for profile, message in cases:
            data = opensuse_manifest_data(profiles={"opensuse": profile})
            with self.subTest(message=message), self.assertRaises(iso_chain.ValidationError) as e:
                self.load(data)
            self.assertIn(message, str(e.exception))
            self.assertNotIn("secret", str(e.exception))

    def test_opensuse_profile_requires_the_handoff_network_subset(self):
        message = (
            "profiles.<profile>: opensuse handoff supports only the default route and at most "
            "one DNS server"
        )
        extra_route = manifest_data()["network"]
        extra_route["routes"].append({"destination": "192.0.2.0/24", "gateway": "10.0.2.2"})
        two_dns = dict(manifest_data()["network"], dns=["10.0.2.3", "10.0.2.4"])
        for network in (extra_route, two_dns):
            with (
                self.subTest(network=network),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.load(opensuse_manifest_data(network=network))
        self.load(manifest_data(network=extra_route))

    def test_opensuse_kernel_arguments(self):
        manifest, _, digest = self.load(opensuse_manifest_data())
        arguments = iso_chain._kernel_arguments(manifest, digest, "opensuse")
        self.assertIn(
            "iso_chain.profile_repository_path=/distribution/leap/15.6/repo/oss", arguments
        )
        for prefix in (
            "iso_chain.profile_treeinfo",
            "iso_chain.profile_repomd",
            "iso_chain.profile_kickstart",
            "iso_chain.profile_live_iso",
        ):
            self.assertFalse(any(argument.startswith(prefix) for argument in arguments))

    def test_opensuse_manifest_round_trips(self):
        manifest, canonical, digest = self.load(opensuse_manifest_data())
        rebuilt = (
            json.dumps(iso_chain._manifest_data(manifest), sort_keys=True, separators=(",", ":"))
            + "\n"
        ).encode()
        self.assertEqual(rebuilt, canonical)
        self.assertEqual(hashlib.sha256(rebuilt).hexdigest(), digest)

    def test_rejects_version_3(self):
        with self.assertRaisesRegex(
            iso_chain.ValidationError, "manifest version: 3 is no longer supported"
        ):
            self.load(manifest_data(version=3))

    def test_rejects_non_media_kickstart_paths(self):
        for path in (
            "/ks.cfg",
            "/profiles/ks.cfg",
            "/profiles/a/b/ks.cfg",
            "/boot/ks.cfg",
        ):
            data = manifest_data()
            data["profiles"]["fedora"] = dict(
                data["profiles"]["fedora"],
                kickstart={"path": path, "size": 12, "sha256": "5" * 64},
            )
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(iso_chain.ValidationError, "media path"),
            ):
                self.load(data)

    def test_rejects_conflicting_shared_media_path(self):
        data = manifest_data()
        rescue = dict(data["profiles"]["rescue"])
        rescue["kickstart"] = dict(rescue["kickstart"], sha256="9" * 64)
        data["profiles"]["rescue"] = rescue
        with self.assertRaisesRegex(iso_chain.ValidationError, "reuses a media path"):
            self.load(data)

    def test_kernel_arguments_carry_the_media_kickstart(self):
        manifest, _, digest = self.load(manifest_data())
        arguments = iso_chain._kernel_arguments(manifest, digest, "fedora")
        for argument in (
            "iso_chain.profile_kickstart_path=/profiles/fedora-44/ks.cfg",
            "iso_chain.profile_kickstart_size=12",
            f"iso_chain.profile_kickstart_sha256={'5' * 64}",
        ):
            self.assertIn(argument, arguments)

    def test_valid_manifest_is_immutable_and_canonical(self):
        manifest, canonical, digest = self.load(manifest_data())
        self.assertEqual(manifest.lpar, "sys-r1")
        self.assertEqual(manifest.network.routes, (("0.0.0.0/0", "10.0.2.2"),))
        self.assertEqual(
            canonical,
            json.dumps(manifest_data(), sort_keys=True, separators=(",", ":")).encode() + b"\n",
        )
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        with self.assertRaises(AttributeError):
            manifest.lpar = "other"

    def test_equivalent_input_has_the_same_canonical_bytes_and_digest(self):
        first, bytes_one, digest_one = self.load(manifest_data())
        second, bytes_two, digest_two = self.load(
            json.loads(json.dumps(manifest_data(), indent=4)), "spaced.json"
        )
        self.assertEqual(first, second)
        self.assertEqual(bytes_one, bytes_two)
        self.assertEqual(digest_one, digest_two)

    def test_rejects_schema_types_bounds_and_unknown_fields_without_echoing_input(self):
        opaque_value = "untrusted-input"
        cases = (
            (None, "object"),
            (manifest_data(version=2), "version"),
            (manifest_data(lpar="Sys"), "lpar"),
            (manifest_data(network="bad"), "network"),
            (manifest_data(profiles={}), "profiles"),
            (manifest_data(profiles=[]), "profiles"),
            (manifest_data(selected_profile="other"), "selected_profile"),
            (manifest_data(extra=opaque_value), "unknown"),
        )
        for data, field in cases:
            with (
                self.subTest(data=data),
                self.assertRaisesRegex(iso_chain.ValidationError, field) as caught,
            ):
                self.load(data)
            self.assertNotIn(opaque_value, str(caught.exception))

    def test_rejects_network_source_and_route_failures_without_echoing_input(self):
        opaque_value = "http://untrusted.example/value"
        cases = (
            (
                manifest_data(network={**manifest_data()["network"], "mac": "53:54:00:12:34:56"}),
                "mac",
            ),
            (
                manifest_data(network={**manifest_data()["network"], "address": "2001:db8::1/64"}),
                "address",
            ),
            (manifest_data(network={**manifest_data()["network"], "dns": ["10.0.2.3"] * 4}), "dns"),
            (manifest_data(network={**manifest_data()["network"], "routes": []}), "routes"),
            (
                manifest_data(
                    network={
                        **manifest_data()["network"],
                        "routes": [{"destination": "0.0.0.0/0", "gateway": "192.0.2.1"}],
                    }
                ),
                "gateway",
            ),
            (manifest_data(source=f"http://10.0.2.2?{opaque_value}"), "source"),
            (manifest_data(source="HTTP://10.0.2.2"), "source"),
            (manifest_data(source="http://10.0.2.2:080"), "source"),
            (
                manifest_data(
                    network={
                        **manifest_data()["network"],
                        "routes": [{"destination": "192.0.2.0/24", "gateway": "10.0.2.2"}],
                    }
                ),
                "routes",
            ),
        )
        for data, field in cases:
            with (
                self.subTest(data=data),
                self.assertRaisesRegex(iso_chain.ValidationError, field) as caught,
            ):
                self.load(data)
            self.assertNotIn(opaque_value, str(caught.exception))

    def test_source_rule_matches_launcher(self):
        launcher = (REPOSITORY / "assets/dracut/iso-chain-launch.sh").read_text()
        functions = self.root / "launcher-functions.sh"
        functions.write_text(launcher.rpartition('main "$@"')[0])
        script = '. "$1"; source=$2; if valid_source; then exit 0; fi; exit 1'
        refused = tuple(source for source, _ in FTP_REFUSED)
        cases = PLAIN_HTTP_ACCEPTED + PLAIN_HTTP_REFUSED + SOURCE_BASE_PATH_REFUSED
        for source in cases + FTP_ACCEPTED + refused:
            expected = source in PLAIN_HTTP_ACCEPTED + FTP_ACCEPTED
            with self.subTest(source=source):
                try:
                    iso_chain._validate_source(source)
                    python = True
                except iso_chain.ValidationError:
                    python = False
                shell = (
                    subprocess.run(
                        ["sh", "-c", script, "sh", str(functions), source],
                        env={**os.environ, "ISO_CHAIN_CMDLINE": "unused"},
                        check=False,
                    ).returncode
                    == 0
                )
                self.assertEqual((python, shell), (expected, expected))

    def test_url_path_rule_matches_launcher(self):
        launcher = (REPOSITORY / "assets/dracut/iso-chain-launch.sh").read_text()
        functions = self.root / "launcher-functions.sh"
        functions.write_text(launcher.rpartition('main "$@"')[0])
        script = '. "$1"; if valid_path "$2"; then exit 0; fi; exit 1'
        for path in URL_PATH_ACCEPTED + URL_PATH_REFUSED:
            expected = path in URL_PATH_ACCEPTED
            with self.subTest(path=path):
                try:
                    iso_chain._url_path(path, "path")
                    python = True
                except iso_chain.ValidationError:
                    python = False
                shell = (
                    subprocess.run(
                        ["sh", "-c", script, "sh", str(functions), path],
                        env={**os.environ, "ISO_CHAIN_CMDLINE": "unused"},
                        check=False,
                    ).returncode
                    == 0
                )
                self.assertEqual((python, shell), (expected, expected))

    def test_rejects_launcher_refused_artifact_path_without_echoing_it(self):
        for path in ("/images/a+b/vmlinuz", "/images/a^b/vmlinuz"):
            data = manifest_data()
            profile = data["profiles"]["fedora"]
            profile["kernel"] = {**profile["kernel"], "path": path}
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(
                    iso_chain.ValidationError,
                    "^manifest profiles.<profile>.kernel.path: must be a canonical absolute URL path$",
                ) as caught,
            ):
                self.load(data)
            self.assertNotIn("a+b" if "+" in path else "a^b", str(caught.exception))

    def test_rejects_plain_http_public_source_without_echoing_host(self):
        for source in PLAIN_HTTP_REFUSED:
            with (
                self.subTest(source=source),
                self.assertRaisesRegex(
                    iso_chain.ValidationError, "manifest source: plain http://"
                ) as caught,
            ):
                self.load(manifest_data(source=source))
            self.assertNotIn(source.removeprefix("http://"), str(caught.exception))

    def test_rejects_noncanonical_source_base_path_without_echoing_it(self):
        for source in SOURCE_BASE_PATH_REFUSED:
            with (
                self.subTest(source=source),
                self.assertRaisesRegex(
                    iso_chain.ValidationError,
                    "^manifest source: must be a canonical HTTP\\(S\\) origin or base path$",
                ) as caught,
            ):
                self.load(manifest_data(source=source))
            self.assertNotIn(source.removeprefix("https://mirror.example"), str(caught.exception))

    def test_rejects_ftp_source_without_echoing_it(self):
        for source, rule in FTP_REFUSED:
            with (
                self.subTest(source=source),
                self.assertRaisesRegex(
                    iso_chain.ValidationError, f"^manifest source: .*{rule}"
                ) as caught,
            ):
                self.load(manifest_data(source=source))
            for fragment in ("fake", "ppppp", "mirror.example", "10.0.2.2"):
                self.assertNotIn(fragment, str(caught.exception))

    def test_accepts_https_source(self):
        manifest, _, _ = self.load(manifest_data(source="https://mirror.example"))
        self.assertEqual(manifest.source, "https://mirror.example")

    def test_accepts_https_source_with_canonical_base_path(self):
        manifest, _, _ = self.load(manifest_data(source="https://mirror.example/fedora/44"))
        self.assertEqual(manifest.source, "https://mirror.example/fedora/44")

    def test_rejects_invalid_interface_prefixes_without_echoing_them(self):
        for prefix in ("99", "opaque-prefix"):
            with self.subTest(prefix=prefix):
                data = manifest_data(
                    network={
                        **manifest_data()["network"],
                        "address": f"10.0.2.15/{prefix}",
                    }
                )
                with self.assertRaisesRegex(iso_chain.ValidationError, "network.address") as caught:
                    self.load(data)
                self.assertNotIn(prefix, str(caught.exception))

    def test_requires_route_gateways_to_be_directly_connected_including_default(self):
        directly_connected = manifest_data()
        self.assertEqual(
            self.load(directly_connected)[0].network.routes,
            (("0.0.0.0/0", "10.0.2.2"),),
        )
        indirectly_reachable = manifest_data(
            network={
                **manifest_data()["network"],
                "routes": [
                    {"destination": "192.0.2.0/24", "gateway": "10.0.2.2"},
                    {"destination": "0.0.0.0/0", "gateway": "192.0.2.1"},
                ],
            }
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "gateway"):
            self.load(indirectly_reachable)

    def test_rejects_manifest_larger_than_2_mib(self):
        path = self.root / "large.json"
        path.write_bytes(b" " * (iso_chain.MAX_MANIFEST_BYTES + 1))
        with self.assertRaisesRegex(iso_chain.ValidationError, "exceeds 2 MiB"):
            iso_chain.load_manifest(path)

    def test_profile_contract_and_derived_repository_paths(self):
        manifest, _, _ = self.load(manifest_data())
        profile = manifest.profile("fedora")
        self.assertEqual(profile.distribution, "fedora")
        self.assertEqual(profile.release, "44")
        self.assertEqual(profile.repository.treeinfo.path, "/repository/.treeinfo")
        self.assertEqual(profile.repository.repomd.path, "/repository/repodata/repomd.xml")
        self.assertEqual(profile.kickstart.path, "/profiles/fedora-44/ks.cfg")
        self.assertEqual(profile.minimum_memory_mib, 4096)

    def test_kernel_arguments_bind_the_selected_profile(self):
        manifest, _, digest = self.load(manifest_data())
        arguments = iso_chain._kernel_arguments(manifest, digest, "fedora")
        self.assertIn("iso_chain.lpar=sys-r1", arguments)
        self.assertIn("iso_chain.profile_distribution=fedora", arguments)
        self.assertIn("iso_chain.profile_release=44", arguments)
        self.assertIn("iso_chain.profile_kernel_path=/repository/ppc/ppc64/vmlinuz", arguments)
        self.assertIn("iso_chain.profile_kernel_size=6", arguments)
        self.assertIn("iso_chain.profile_kernel_sha256=" + "1" * 64, arguments)
        self.assertIn("iso_chain.profile_repository_path=/repository", arguments)
        self.assertIn("iso_chain.profile_treeinfo_sha256=" + "3" * 64, arguments)
        self.assertIn("iso_chain.profile_repomd_sha256=" + "4" * 64, arguments)
        self.assertIn("iso_chain.profile_minimum_memory_mib=4096", arguments)

    def test_rejects_profile_fields_bounds_and_noncanonical_paths(self):
        base = manifest_data()
        profile = base["profiles"]["fedora"]
        cases = (
            ({**profile, "distribution": "debian"}, "distribution"),
            ({**profile, "release": "45"}, "release"),
            ({**profile, "minimum_memory_mib": 0}, "memory"),
            ({**profile, "extra": "value"}, "unknown"),
            ({**profile, "kernel": {**profile["kernel"], "size": 0}}, "size"),
            ({**profile, "kernel": {**profile["kernel"], "sha256": "A" * 64}}, "sha256"),
            ({**profile, "kernel": {**profile["kernel"], "path": "/a/../b"}}, "path"),
            ({key: value for key, value in profile.items() if key != "kickstart"}, "missing"),
            ({**profile, "kickstart": {**profile["kickstart"], "size": 0}}, "size"),
            (
                {**profile, "kickstart": {**profile["kickstart"], "size": 1024 * 1024 + 1}},
                "size",
            ),
            ({**profile, "kickstart": {**profile["kickstart"], "sha256": "A" * 64}}, "sha256"),
            ({**profile, "kickstart": {**profile["kickstart"], "path": "/a/../b"}}, "path"),
            (
                {
                    **profile,
                    "repository": {**profile["repository"], "path": "/repository%2fother"},
                },
                "path",
            ),
        )
        for changed, field in cases:
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(iso_chain.ValidationError, field),
            ):
                self.load({**base, "profiles": {"fedora": changed}})

    def test_access_log_accepts_fedora_package_filename_characters(self):
        for path in (
            "/repository/Packages/c/compsize-1.5^git20250123.d79eacf-15.fc44.ppc64le.rpm",
            "/repository/Packages/g/gcc-c++-15.fc44.ppc64le.rpm",
        ):
            record = {"bytes": 1, "index": 1, "method": "GET", "path": path, "status": 200}
            line = json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            with self.subTest(path=path):
                self.assertEqual(iso_chain._access_records(line), [record])

    def test_install_roundtrip(self):
        data = rocky_manifest_data(
            login_user="example_user", ssh_authorized_keys=[KEY], install=install_data()
        )
        manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.assertEqual(iso_chain._manifest_data(manifest), data)
        reordered = dict(reversed(list(data.items())))
        self.assertEqual(
            iso_chain.load_manifest_bytes(json.dumps(reordered).encode())[1:], (canonical, digest)
        )
        for change in (
            {"timezone": "Europe/London"},
            {"locale": "en_GB.UTF-8"},
            {"keyboard": "gb"},
            {"packages": ["tmux", "vim"]},
        ):
            data["install"] = install_data(**change)
            self.assertNotEqual(iso_chain.load_manifest_bytes(json.dumps(data).encode())[2], digest)
        before = iso_chain.load_manifest_bytes(json.dumps(data).encode())[2]
        data["install"]["packages"].reverse()
        self.assertNotEqual(iso_chain.load_manifest_bytes(json.dumps(data).encode())[2], before)
        for change in (
            {"install": {}},
            {"install": None},
            {"login_user": None},
            {"profiles": base_manifest()["profiles"]},
            {"install": install_data("ubuntu")},
            {"install": install_data(preset={"id": "rocky-9.8-minimal", "revision": 2})},
        ):
            with self.subTest(change=change), self.assertRaises(iso_chain.ValidationError):
                iso_chain.load_manifest_bytes(json.dumps({**data, **change}).encode())

    def test_install_legacy_bytes(self):
        for data in (manifest_data(), rocky_manifest_data(), ubuntu_manifest_data()):
            manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
            self.assertIsNone(manifest.install)
            self.assertEqual(canonical, iso_chain._canonical_bytes(data))
            self.assertEqual(digest, hashlib.sha256(canonical).hexdigest())
            self.assertEqual(iso_chain._manifest_data(manifest), data)
        with self.assertRaises(iso_chain.ValidationError):
            iso_chain._manifest_object(
                {"install": install_data()}, set(), "root", iso_chain.OPTIONAL_ROOT_FIELDS
            )

        for field in ("install", "preset"):
            request = target_request(**{field: {}})
            with self.assertRaises(iso_chain.ValidationError):
                iso_chain._manifest_object(
                    request,
                    {"format", "profile", "lpar", "mac", "network"},
                    "target",
                    iso_chain.OPTIONAL_ROOT_FIELDS,
                )

    def test_operator_text_grammar_refuses_without_echoing_the_text(self):
        canary = "PRIVATE_OPERATOR_CANARY"
        for name, factory, profile_name, field in (
            ("rocky", rocky_manifest_data, "rocky", "operator_kickstart"),
            ("ubuntu", ubuntu_manifest_data, "ubuntu", "operator_user_data"),
        ):
            profile = rocky_profile() if name == "rocky" else ubuntu_profile()
            for text in (f"# {canary}\tok\n", "é\U0001f511\n", "x" * (1024 * 1024 - 1) + "\n"):
                manifest, canonical, _ = self.load(
                    factory(profiles={profile_name: {**profile, field: text}})
                )
                self.assertEqual(manifest.profile(profile_name).operator_text, text)
                self.assertEqual(
                    iso_chain._canonical_bytes(iso_chain._manifest_data(manifest)), canonical
                )
            refused = [
                (7, "must be a string"),
                ("", "1 to 1,048,576 UTF-8 bytes"),
                ("x" * (1024 * 1024) + "\n", "1 to 1,048,576 UTF-8 bytes"),
                (f"{canary}\ud800\n", "valid UTF-8"),
                (f"{canary}\n{canary}", "must end in LF"),
            ]
            refused += [
                (f"{canary}{character}\n", "no control or separator character")
                for character in (
                    "\x00", "\x08", "\x0b", "\x0c", "\r", "\x1f", "\x7f", "\x85", "\x9f",
                    " ", " ", "￾", "￿",
                )
            ]  # fmt: skip
            for value, reason in refused:
                with (
                    self.subTest(distribution=name, reason=reason, value=repr(value)[:24]),
                    self.assertRaisesRegex(
                        iso_chain.ValidationError,
                        f"^manifest profiles.<profile>.{field}: .*{reason}",
                    ) as caught,
                ):
                    self.load(factory(profiles={profile_name: {**profile, field: value}}))
                self.assertNotIn(canary, str(caught.exception))

    def test_operator_text_bound_counts_utf8_bytes(self):
        field = "profiles.rocky.operator_kickstart"
        self.assertEqual(iso_chain._operator_text("é" * (512 * 1024 - 1) + "x\n", field)[-1], "\n")
        with self.assertRaisesRegex(iso_chain.ValidationError, "1 to 1,048,576 UTF-8 bytes"):
            iso_chain._operator_text("é" * (512 * 1024 - 1) + "xx\n", field)

    def operator_data(self, text, **changes):
        return rocky_manifest_data(
            profiles={"rocky": dict(rocky_profile(), operator_kickstart=text)}, **changes
        )

    def test_failure_poweroff_refuses_an_operator_kickstart_that_declares_its_own_hook(self):
        canary = "PRIVATE_OPERATOR_CANARY"
        declared = (
            "%onerror\n",
            " \t%onerror --interpreter=/bin/sh\n",
            "%onerror\tx\n",
            '"%onerror"\n',
            "'%onerror' --log=/tmp/x\n",
            "\\\n%onerror\n",
            "reboot\n%pre\ncat <<EOF\n%onerror\nEOF\n%end\n",
            "%'onerror'\n",
            '%on"err"or\n',
            "\\%onerror\n",
            "%onerror#comment\n",
            "# comment \\\n%onerror\n",
            "reboot \\\n%onerror\n",
        )
        near_miss = (
            "# %onerror\n",
            "echo %onerror\n",
            "reboot # %onerror\n",
            "%pre\n  # %onerror\n%end\n",
        )
        for text in declared:
            with self.subTest(text=text):
                with self.assertRaisesRegex(
                    iso_chain.ValidationError, "must not declare %onerror when failure_poweroff"
                ) as caught:
                    self.load(self.operator_data(text + f"# {canary}\n", failure_poweroff=True))
                self.assertNotIn(canary, str(caught.exception))
                self.assertEqual(
                    self.load(self.operator_data(text))[0].profile("rocky").operator_text,
                    text,
                )
        for text in near_miss:
            with self.subTest(text=text):
                manifest = self.load(self.operator_data(text, failure_poweroff=True))[0]
                self.assertEqual(manifest.profile("rocky").operator_text, text)

    def test_failure_poweroff_refuses_kickstart_inclusion_it_cannot_inspect(self):
        for text in (
            "%include /tmp/x.ks\n",
            "  %ksappend http://x/y\n",
            '"%include" /tmp/x\n',
            '%inc"lude" /tmp/x\n',
            "%include#comment /tmp/x\n",
            "%ksappendX http://x/y\n",
            "reboot \\\n%include /tmp/x\n",
        ):
            with self.subTest(text=text):
                with self.assertRaisesRegex(
                    iso_chain.ValidationError, "must not use %include or %ksappend"
                ):
                    self.load(self.operator_data(text, failure_poweroff=True))
                self.load(self.operator_data(text))
        self.load(self.operator_data("# %include x\n", failure_poweroff=True))

    def test_failure_poweroff_refuses_traceback_and_unreadable_section_lines(self):
        canary = "PRIVATE_OPERATOR_CANARY"
        cases = {
            "must not declare %traceback when failure_poweroff": (
                "%traceback\n%end\n",
                " \t%traceback --erroronfail\n",
                '"%traceback"\n',
                "%trace'back'\n",
                "reboot\n%pre\ncat <<EOF\n%traceback\nEOF\n%end\n",
            ),
            "must not contain a % line that cannot be read": (
                '%"onerror\n',
                "%onerror 'x\n",
                '%traceback "x\n',
                '  %post "x\n',
                "%pre\ncat <<EOF\n%it's\nEOF\n%end\n",
            ),
        }
        for message, texts in cases.items():
            for text in texts:
                with self.subTest(text=text):
                    with self.assertRaisesRegex(iso_chain.ValidationError, message) as caught:
                        self.load(self.operator_data(text + f"# {canary}\n", failure_poweroff=True))
                    self.assertNotIn(canary, str(caught.exception))
                    self.load(self.operator_data(text))
        near_miss = (
            "# %traceback\n",
            "echo %traceback\n",
            "reboot # %traceback\n",
            '# %"unbalanced\n',
            "reboot # it's\n",
        )
        for text in near_miss:
            with self.subTest(text=text):
                manifest = self.load(self.operator_data(text, failure_poweroff=True))[0]
                self.assertEqual(manifest.profile("rocky").operator_text, text)

    def test_failure_poweroff_checks_operator_kickstart_sections_and_command_quotes(self):
        for profile in (fedora_profile(), rocky_profile(), rhel_profile()):
            for text, rule in (
                ("%includes\n", "unknown"),
                ("%onerrors\n", "unknown"),
                ("%onerror-x\n", "unknown"),
                ("%OnError\n", "unknown"),
                ("%on error\n", "unknown"),
                ("%tracebacks\n", "unknown"),
                ("%traceback-x\n", "unknown"),
                ("%TraceBack\n", "unknown"),
                ("echo it's\n", "quoting"),
                ("%post\n", "%end"),
                ("%post\xa0\n%end\n", "unknown"),
                ("%pre\n%end\xa0#done\n", "%end"),
                ("%pre\n\xa0'%onerror'\n%end\n", "must not declare %onerror"),
                ("%pre\n%end # it's done\n", "quoting"),
                ("%pre\n%post\n%end\n", "%end"),
                ("%packages\n%end#comment\n", "%end"),
                ("%pre\n'%end'\n", "%end"),
                ("%end\n", "unknown"),
                ('"%unknown"\n%end\n', "unknown"),
                ("lang 'PRIVATE_CANARY\n", "quoting"),
                ('%pre\n%end\nlang "PRIVATE_CANARY\n', "quoting"),
            ):
                with self.subTest(distribution=profile["distribution"], text=text):
                    data = manifest_data(
                        profiles={"operator": dict(profile, operator_kickstart=text)},
                        selected_profile="operator",
                    )
                    self.assertEqual(self.load(data)[0].profile("operator").operator_text, text)
                    with self.assertRaisesRegex(iso_chain.ValidationError, rule) as caught:
                        self.load(dict(data, failure_poweroff=True))
                    self.assertNotIn("PRIVATE_CANARY", str(caught.exception))

    def test_failure_poweroff_preserves_operator_section_bodies(self):
        text = (
            "lang 'en_US' # it's valid\n"
            '"%pre"\necho "first\nsecond"\n%literal\n  %end # done\n'
            "%pre-install\n%end\n%post\n%end\n%packages\n%end\n"
            "%addon example\n%end\n%anaconda\n%end\n%certificate\n%end\n"
        )
        manifest = self.load(self.operator_data(text, failure_poweroff=True))[0]
        self.assertEqual(manifest.profile("rocky").operator_text, text)

    def test_failure_poweroff_refusal_runs_before_any_external_command(self):
        path = self.root / "manifest.json"
        build = [
            "--kernel=kernel",
            "--initramfs=initramfs",
            "--grub-modules=modules",
            "--profiles=profiles",
            f"--output={self.root / 'out.iso'}",
        ]
        for text, rule in (
            ("%onerror\n%end\n", "must not declare %onerror"),
            ("%pre\nPRIVATE_CANARY\n", "%end"),
            ("%PRIVATE_CANARY\n", "unknown"),
            ("lang 'PRIVATE_CANARY\n", "quoting"),
        ):
            path.write_text(json.dumps(self.operator_data(text, failure_poweroff=True)))
            for command, args in (("validate-config", []), ("build", build)):
                argv = ["iso_chain", command, "--config", str(path), *args]
                with (
                    self.subTest(command=command, rule=rule),
                    mock.patch("scripts.iso_chain.subprocess.run") as run,
                    mock.patch("scripts.iso_chain.subprocess.Popen") as popen,
                    mock.patch.object(sys, "argv", argv),
                    contextlib.redirect_stderr(io.StringIO()) as stderr,
                ):
                    self.assertEqual(iso_chain.main(), 2)
                    run.assert_not_called()
                    popen.assert_not_called()
                    self.assertIn(
                        "error: manifest profiles.<profile>.operator_kickstart", stderr.getvalue()
                    )
                    self.assertIn(rule, stderr.getvalue())
                    self.assertNotIn("PRIVATE_CANARY", stderr.getvalue())

    def ubuntu_operator_data(self, autoinstall, **changes):
        text = "#cloud-config\n" + json.dumps({"autoinstall": autoinstall}) + "\n"
        profile = dict(ubuntu_profile(), operator_user_data=text)
        return ubuntu_manifest_data(profiles={"ubuntu": profile}, **changes)

    def test_failure_poweroff_refuses_operator_user_data_that_declares_error_commands(self):
        canary = "PRIVATE_OPERATOR_CANARY"
        for value in ([["echo", canary]], [], None, canary):
            autoinstall = {"version": 1, "error-commands": value}
            with self.subTest(value=repr(value)):
                with self.assertRaisesRegex(
                    iso_chain.ValidationError,
                    "^manifest profiles.<profile>.operator_user_data: must not declare "
                    "error-commands when failure_poweroff is set \\(ADR 0040\\)$",
                ) as caught:
                    self.load(self.ubuntu_operator_data(autoinstall, failure_poweroff=True))
                self.assertNotIn(canary, str(caught.exception))
                self.load(self.ubuntu_operator_data(autoinstall))
        for autoinstall in (
            {"early-commands": [["echo", "error-commands"]]},
            {"user-data": {"error-commands": []}},
            {"error_commands": []},
            {"Error-Commands": []},
        ):
            with self.subTest(autoinstall=autoinstall):
                self.load(self.ubuntu_operator_data(autoinstall, failure_poweroff=True))

    def test_failure_poweroff_keeps_the_operator_user_data_grammar_reason_at_load(self):
        profile = dict(ubuntu_profile(), operator_user_data="#cloud-config\n[]\n")
        data = ubuntu_manifest_data(profiles={"ubuntu": profile}, failure_poweroff=True)
        with self.assertRaisesRegex(
            iso_chain.ValidationError, "must be #cloud-config and one JSON"
        ):
            self.load(data)

    def test_failure_poweroff_user_data_refusal_runs_before_any_external_command(self):
        path = self.root / "manifest.json"
        data = self.ubuntu_operator_data({"error-commands": []}, failure_poweroff=True)
        path.write_text(json.dumps(data))
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            mock.patch("scripts.iso_chain.subprocess.Popen") as popen,
            mock.patch.object(sys, "argv", ["iso_chain", "validate-config", "--config", str(path)]),
            contextlib.redirect_stderr(io.StringIO()) as stderr,
        ):
            self.assertEqual(iso_chain.main(), 2)
        run.assert_not_called()
        popen.assert_not_called()
        self.assertIn("must not declare error-commands", stderr.getvalue())

    def test_operator_fields_belong_to_their_distributions(self):
        fedora = manifest_data()["profiles"]["fedora"]
        text = "text\n"
        without_kickstart = {key: value for key, value in fedora.items() if key != "kickstart"}
        manifest, canonical, _ = self.load(
            manifest_data(profiles={"fedora": {**without_kickstart, "operator_kickstart": text}})
        )
        self.assertIsNone(manifest.profile("fedora").kickstart)
        self.assertEqual(manifest.profile("fedora").operator_text, text)
        self.assertNotIn(b'"kickstart"', canonical)
        self.assertEqual(iso_chain._canonical_bytes(iso_chain._manifest_data(manifest)), canonical)
        self.assertIsNone(self.load(manifest_data())[0].profile("fedora").operator_text)
        cases = [
            ({**fedora, "operator_kickstart": text}, "exactly one of kickstart and operator"),
            (without_kickstart, "missing required field"),
            ({**fedora, "operator_user_data": text}, "unknown field"),
            ({**opensuse_profile(), "operator_kickstart": text}, "unknown field"),
            ({**opensuse_profile(), "operator_user_data": text}, "unknown field"),
            ({**rocky_profile(), "operator_user_data": text}, "unknown field"),
            ({**rhel_profile(), "operator_user_data": text}, "unknown field"),
            ({**ubuntu_profile(), "operator_kickstart": text}, "unknown field"),
        ]
        for profile, reason in cases:
            data = manifest_data(profiles={"only": profile}, selected_profile="only")
            with (
                self.subTest(distribution=profile["distribution"], reason=reason),
                self.assertRaisesRegex(iso_chain.ValidationError, reason),
            ):
                self.load(data)

    def test_operator_mode_rules(self):
        text = "text\n"
        rocky = {**rocky_profile(), "operator_kickstart": text}
        rhel = {**rhel_profile(), "operator_kickstart": text}
        ubuntu = {**ubuntu_profile(), "operator_user_data": text}
        manifest = self.load(rocky_manifest_data(profiles={"rocky": rocky, "rhel": rhel}))[0]
        self.assertTrue(iso_chain._operator_mode(manifest))
        self.assertFalse(iso_chain._operator_mode(self.load(rocky_manifest_data())[0]))
        cases = [
            (
                rocky_manifest_data(profiles={"rocky": rocky, "plain": rocky_profile()}),
                "^manifest profiles: every profile must carry operator configuration",
            ),
            (
                ubuntu_manifest_data(profiles={"ubuntu": ubuntu, "second": ubuntu}),
                "^manifest profiles: operator_user_data requires exactly one profile",
            ),
            (
                rocky_manifest_data(
                    profiles={"rocky": rocky}, login_user="core", ssh_authorized_keys=[KEY]
                ),
                "^manifest login_user: must be absent with operator configuration \\(ADR 0034\\)",
            ),
            (
                rocky_manifest_data(profiles={"rocky": rocky}, ssh_authorized_keys=[KEY]),
                "^manifest ssh_authorized_keys: must be absent with operator configuration",
            ),
            (
                rocky_manifest_data(profiles={"rocky": rocky}, install=install_data()),
                "^manifest install: must be absent with operator configuration",
            ),
            (
                rocky_manifest_data(profiles={"rocky": rocky}, hostname="node.example.test"),
                "^manifest hostname: must be absent with operator configuration",
            ),
            (
                rocky_manifest_data(profiles={"rocky": rocky}, login_admin=True),
                "^manifest login_admin: must be absent with operator configuration",
            ),
        ]
        for data, reason in cases:
            with (
                self.subTest(reason=reason),
                self.assertRaisesRegex(iso_chain.ValidationError, reason),
            ):
                self.load(data)

    def test_target_composition_over_an_operator_base_refuses_login_values_and_presets(self):
        base = self.root / "base.json"
        base.write_text(
            json.dumps(
                base_manifest(profiles={"rocky": {**rocky_profile(), "operator_kickstart": "t\n"}})
            )
        )
        target = self.root / "target.json"
        target.write_text(json.dumps(target_request()))
        composed = iso_chain.compose_target_manifest(target, base)
        self.assertTrue(iso_chain._operator_mode(iso_chain.load_manifest_bytes(composed)[0]))
        target.write_text(json.dumps(target_request(login_user="core", ssh_authorized_keys=[KEY])))
        with self.assertRaisesRegex(
            iso_chain.ValidationError, "^manifest login_user: must be absent"
        ):
            iso_chain.load_manifest_bytes(iso_chain.compose_target_manifest(target, base))
        target.write_text(
            json.dumps(
                {
                    "format": "iso-chain-target-v2",
                    "preset": {"id": "rocky-9.8-minimal", "revision": 1},
                    "lpar": "sys-r1",
                    "mac": "52:54:00:12:34:56",
                    "network": {"address": "10.0.2.15/24"},
                }
            )
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "^manifest install: must be absent"):
            iso_chain.compose_target_manifest(target, base)


class InstallerCommandLineTests(unittest.TestCase):
    """The build's copy of the installer kernel command line and its bound (ADR 0042)."""

    OPERATOR_USER_DATA = '#cloud-config\n{"autoinstall": {"version": 1}}\n'

    def forms(self, **changes):
        routes = [
            {"destination": "192.0.2.0/24", "gateway": "10.0.2.9"},
            {"destination": "0.0.0.0/0", "gateway": "10.0.2.2"},
        ]
        wide = dict(
            manifest_data()["network"],
            address="10.0.2.15/20",
            routes=routes,
            dns=["10.0.2.3", "10.0.2.4"],
        )
        two_dns = dict(wide, routes=routes[1:])
        one_dns = dict(two_dns, dns=["10.0.2.3"])
        operator = {"operator_kickstart": "text\n"}
        operator_ubuntu = dict(ubuntu_profile(), operator_user_data=self.OPERATOR_USER_DATA)
        named = {"hostname": "node.example.test"}
        login = {"login_user": "core", "ssh_authorized_keys": [KEY]}
        for label, name, factory, values in (
            ("fedora", "fedora", manifest_data, {"network": wide, **named}),
            (
                "fedora operator",
                "fedora",
                manifest_data,
                {"network": wide, "profiles": {"fedora": {**fedora_profile(), **operator}}},
            ),
            ("rocky", "rocky", rocky_manifest_data, {"network": wide, **named}),
            ("rocky login", "rocky", rocky_manifest_data, {"network": wide, **login}),
            (
                "rocky operator",
                "rocky",
                rocky_manifest_data,
                {"network": wide, "profiles": {"rocky": {**rocky_profile(), **operator}}},
            ),
            ("rhel", "rhel", rhel_manifest_data, {"network": wide, **named}),
            ("rhel login", "rhel", rhel_manifest_data, {"network": wide, **login}),
            (
                "rhel operator",
                "rhel",
                rhel_manifest_data,
                {"network": wide, "profiles": {"rhel": {**rhel_profile(), **operator}}},
            ),
            ("ubuntu", "ubuntu", ubuntu_manifest_data, {"network": two_dns, **named}),
            ("ubuntu login", "ubuntu", ubuntu_manifest_data, {"network": two_dns, **login}),
            (
                "ubuntu operator",
                "ubuntu",
                ubuntu_manifest_data,
                {"network": two_dns, "profiles": {"ubuntu": operator_ubuntu}},
            ),
            ("opensuse", "opensuse", opensuse_manifest_data, {"network": one_dns, **named}),
        ):
            yield label, name, factory(**{**values, **changes})

    def load(self, data):
        manifest, _, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        return manifest, digest

    def launcher(self, script, arguments, *parameters, locale="C"):
        source = iso_chain._dracut_asset("iso-chain-launch.sh")
        functions = source.read_text().removesuffix('main "$@"\n')
        self.assertNotIn('main "$@"', functions)
        return subprocess.run(
            ["/bin/sh", "-c", functions + script, "sh", *parameters],
            env={**os.environ, "LC_ALL": locale, "ISO_CHAIN_CMDLINE": arguments},
            capture_output=True,
            check=False,
            text=True,
            timeout=30,
        )

    def test_the_build_line_equals_the_line_the_launcher_emits(self):
        for label, name, data in self.forms():
            with self.subTest(form=label):
                manifest, digest = self.load(data)
                result = self.launcher(
                    "parse_arguments || exit 3\n"
                    'case "$distribution" in\n'
                    "ubuntu) ubuntu_command_line ;;\n"
                    "opensuse) opensuse_command_line ;;\n"
                    "*) anaconda_command_line ;;\n"
                    "esac\n",
                    " ".join(iso_chain._kernel_arguments(manifest, digest, name)),
                )
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertEqual(
                    iso_chain._installer_command_line(manifest, digest, name) + "\n",
                    result.stdout,
                )

    def test_build_and_launcher_accept_2047_bytes_and_refuse_2048(self):
        for label, name, data in self.forms(source="http://10.0.2.2:8000/p"):
            manifest, digest = self.load(data)
            line = iso_chain._installer_command_line(manifest, digest, name)
            # RHEL repeats the source, so the host name takes up an odd remainder.
            repeats = line.count(manifest.source)
            self.assertEqual(repeats, 2 if name == "rhel" else 1)
            room, odd = divmod(2047 - len(line.encode()), repeats)
            for size in (2047, 2048):
                with self.subTest(form=label, size=size):
                    sized = dataclasses.replace(
                        manifest,
                        source=manifest.source + "p" * room,
                        hostname=manifest.host_name + "x" * (odd + size - 2047),
                    )
                    line = iso_chain._installer_command_line(sized, digest, name)
                    self.assertEqual(len(line.encode()), size)
                    gate = self.load_line(line)
                    if size == 2047:
                        iso_chain._check_installer_command_line(sized, digest, name)
                        self.assertIn("kexec-load: passed\n", gate.stdout)
                        continue
                    with self.assertRaisesRegex(iso_chain.ValidationError, "installer kernel"):
                        iso_chain._check_installer_command_line(sized, digest, name)
                    self.assertEqual(gate.returncode, 1)
                    self.assertEqual(gate.stdout, "")
                    self.assertEqual(gate.stderr, "installer-command-line: failed\n")

    def load_line(self, line, locale="C"):
        """Run the launcher's execute_kexec on line with a stub kexec that prints when called."""
        return self.launcher(
            "sync() { :; }\nkexec() { printf 'kexec called\\n'; }\nexecute_kexec \"$1\"\n",
            "unused=1",
            line,
            locale=locale,
        )

    def test_the_launcher_counts_bytes(self):
        # A UTF-8 caller, where a shell that counts characters would accept this line. A host
        # without the locale may add a warning.
        result = self.load_line("\u00e9" * 1024, locale="en_US.UTF-8")
        self.assertIn("installer-command-line: failed\n", result.stderr)
        self.assertEqual(result.stdout, "")

    def rhel_overflow(self):
        """Return RHEL data that fits the launcher bound but not the installer's."""
        profile = rhel_profile()
        base = "/BaseOS/ppc64le/os"
        profile["kernel"]["path"] = f"{base}/ppc/ppc64/vmlinuz"
        profile["initramfs"]["path"] = f"{base}/ppc/ppc64/initrd.img"
        profile["repository"]["path"] = base
        source = ftp_source(location="10.0.2.2/")
        data = rhel_manifest_data(profiles={"rhel": profile}, source=source + "p")
        manifest, digest = self.load(data)
        used = len(" ".join(iso_chain._kernel_arguments(manifest, digest, "rhel")).encode()) + 1
        data["source"] += "p" * (iso_chain.MAX_COMMAND_LINE_BYTES - used)
        return data

    def test_every_build_command_refuses_a_rhel_line_that_repeats_a_long_source(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        data = self.rhel_overflow()
        manifest, digest = self.load(data)
        iso_chain._kernel_arguments(manifest, digest, "rhel")
        config = root / "manifest.json"
        config.write_text(json.dumps(data))
        args = SimpleNamespace(
            config=config,
            target=None,
            base_config=None,
            output=root / "out.iso",
            publish_dir=None,
            publish_url=None,
            engine="podman",
        )
        for command in (
            iso_chain.validate_configuration,
            iso_chain.build_iso,
            iso_chain.container_build,
        ):
            with (
                self.subTest(command=command.__name__),
                mock.patch("scripts.iso_chain.shutil.which", return_value="/usr/bin/podman"),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                mock.patch("scripts.iso_chain.os.execvp") as execvp,
                self.assertRaises(iso_chain.ValidationError) as caught,
            ):
                command(args)
            run.assert_not_called()
            execvp.assert_not_called()
            self.assertEqual(
                str(caught.exception),
                "manifest profiles: installer kernel command line exceeds the 2,048-byte PowerPC "
                "limit; shorten the source, repository path, hostname or routes (ADR 0042)",
            )

    def test_a_carried_profile_that_is_not_selected_is_checked(self):
        data = self.rhel_overflow()
        data["profiles"]["rocky"] = rocky_profile()
        data["selected_profile"] = "rocky"
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = root / "manifest.json"
        config.write_text(json.dumps(data))
        args = SimpleNamespace(config=config, target=None, base_config=None)
        with self.assertRaisesRegex(iso_chain.ValidationError, "installer kernel command line"):
            iso_chain._configuration_manifest(args)


def write_profile_tree(root: Path) -> dict:
    content = b"ks\n"
    directory = root / "profiles/fedora-44"
    directory.mkdir(parents=True)
    (directory / "ks.cfg").write_bytes(content)
    data = manifest_data()
    for profile in data["profiles"].values():
        profile["kickstart"] = {
            "path": "/profiles/fedora-44/ks.cfg",
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    return data


def installer_command_line(manifest, digest, kickstart_argument=None):
    if kickstart_argument is None:
        path = manifest.profile("fedora").kickstart.path
        kickstart_argument = f"inst.ks=cdrom:LABEL={iso_chain._volume_id(digest)}:{path}"
    return (
        "[    1.000000] Kernel command line: inst.text rd.neednet=1 "
        f"{kickstart_argument} console=hvc0 ipv6.disable=1"
    )


def valid_log(second_id: str = SECOND_ID) -> str:
    lines = [
        "Successfully loaded",
        "ISO_CHAIN: GRUB optical handoff",
        "Kernel command line: root=/dev/vda3 iso_chain_stage=optical",
        f"ISO_CHAIN_EVIDENCE: first-kernel boot_id={FIRST_ID}",
        "ISO_CHAIN_EVIDENCE: network-disabled interfaces=lo",
        "kexec_core: Starting new kernel",
        "Linux version 6.17.1",
        "Kernel command line: root=/dev/vda3 iso_chain_stage=kexec",
        f"ISO_CHAIN_EVIDENCE: second-kernel boot_id={second_id} cmdline=iso_chain_stage=kexec",
    ]
    return "\n".join(lines)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        self.modules = self.root / "modules"
        self.modules.mkdir()
        (self.modules / "modinfo.sh").write_text(
            "grub_modinfo_target_cpu=powerpc\ngrub_modinfo_platform=ieee1275\n"
        )
        self.kernel = self.root / "vmlinuz"
        self.kernel.write_bytes(b"kernel")
        self.initramfs = self.root / "initramfs.img"
        self.initramfs.write_bytes(b"initramfs")
        self.output = self.root / "result.iso"
        self.profiles = self.root / "prepared"
        self.config = self.root / "manifest.json"
        self.config.write_text(json.dumps(write_profile_tree(self.profiles)))

    def args(self, **changes):
        values = {
            "grub_modules": self.modules,
            "kernel": self.kernel,
            "initramfs": self.initramfs,
            "config": self.config,
            "output": self.output,
            "profiles": self.profiles,
            "target": None,
            "base_config": None,
            "publish_dir": None,
            "publish_url": None,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def publish_args(self, request):
        publish = self.root / "publish"
        publish.mkdir(exist_ok=True)
        target = self.root / "target.json"
        target.write_text(json.dumps(request))
        base = self.root / "base.json"
        base.write_text(json.dumps(base_manifest()))
        return self.args(
            config=None,
            output=None,
            target=target,
            base_config=base,
            publish_dir=publish,
            publish_url="https://media.example/iso",
        )

    def test_cli_rejects_large_json_integers_before_tools_or_outputs(self):
        target = self.root / "target.json"
        base = self.root / "base.json"
        tools = self.root / "tools"
        tools.mkdir()
        called = self.root / "tool-called"
        for name in ("podman", "docker", "grub2-mkrescue", "grub-mkrescue", "xorriso"):
            tool = tools / name
            tool.write_text('#!/bin/sh\nprintf called > "$TOOL_CALLED"\nexit 99\n')
            tool.chmod(0o700)
        for command in ("build", "container-build"):
            for position, label in (
                ("manifest", "manifest"),
                ("target", "target"),
                ("base", "base manifest"),
            ):
                with self.subTest(command=command, position=position):
                    self.config.write_text(json.dumps(manifest_data()))
                    target.write_text(json.dumps(target_request()))
                    base.write_text(json.dumps(base_manifest()))
                    invalid = {"manifest": self.config, "target": target, "base": base}[position]
                    invalid.write_bytes(b'{"PRIVATE_VALUE_CANARY":' + b"9" * 5000 + b"}")
                    arguments = (
                        ["--config", self.config]
                        if position == "manifest"
                        else ["--target", target, "--base-config", base]
                    )
                    before = set(self.root.rglob("*"))
                    result = subprocess.run(
                        [
                            sys.executable,
                            str(REPOSITORY / "scripts/iso_chain.py"),
                            command,
                            *map(str, arguments),
                            "--grub-modules",
                            str(self.modules),
                            "--kernel",
                            str(self.kernel),
                            "--initramfs",
                            str(self.initramfs),
                            "--profiles",
                            str(self.profiles),
                            "--output",
                            str(self.output),
                        ],
                        cwd=self.root,
                        env=dict(
                            os.environ,
                            PATH=str(tools),
                            TOOL_CALLED=str(called),
                            PYTHONDONTWRITEBYTECODE="1",
                            PYTHONINTMAXSTRDIGITS="4300",
                        ),
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, f"error: {label} JSON: invalid UTF-8 JSON\n")
                    self.assertFalse(called.exists())
                    self.assertEqual(set(self.root.rglob("*")), before)

    def test_cli_keeps_mkrescue_stdout_off_the_result_when_stderr_is_closed(self):
        tools = self.root / "tools"
        tools.mkdir()
        tool = tools / "grub2-mkrescue"
        tool.write_text('#!/bin/sh\necho PRIVATE_CHILD_STDOUT_CANARY\nprintf iso > "$4"\n')
        tool.chmod(0o700)
        data = json.loads(self.config.read_text())
        data["profiles"] = {"fedora": data["profiles"]["fedora"]}
        self.config.write_text(json.dumps(data))
        manifest, _, digest = iso_chain.load_manifest(self.config)
        expected = iso_chain.media_result(
            manifest, digest, hashlib.sha256(b"iso").hexdigest(), 3, None
        )
        result = subprocess.run(
            [
                sys.executable,
                str(REPOSITORY / "scripts/iso_chain.py"),
                "build",
                *map(str, ("--config", self.config, "--grub-modules", self.modules)),
                *map(str, ("--kernel", self.kernel, "--initramfs", self.initramfs)),
                *map(str, ("--profiles", self.profiles, "--output", self.output)),
            ],
            cwd=self.root,
            env=dict(os.environ, PATH=str(tools), PYTHONDONTWRITEBYTECODE="1"),
            stdout=subprocess.PIPE,
            preexec_fn=lambda: os.close(2),
            timeout=60,
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, expected))
        self.assertEqual(self.output.read_bytes(), b"iso")

    def test_refuses_login_values_unless_every_profile_is_rocky_rhel_or_ubuntu_before_grub(self):
        login = {"ssh_authorized_keys": [KEY], "login_user": "core"}
        fedora = json.loads(self.config.read_text())
        rocky_beside_ubuntu = rocky_manifest_data(
            profiles={"rocky": rocky_profile(), "ubuntu": ubuntu_profile()}, **login
        )
        rhel_beside_fedora = rhel_manifest_data(
            profiles={"rhel": rhel_profile(), "fedora": fedora["profiles"]["fedora"]}, **login
        )
        ubuntu_beside_fedora = ubuntu_manifest_data(
            profiles={"ubuntu": ubuntu_profile(), "fedora": fedora["profiles"]["fedora"]},
            **login,
        )
        for data in (
            dict(fedora, **login),
            opensuse_manifest_data(**login),
            rocky_beside_ubuntu,
            rhel_beside_fedora,
            ubuntu_beside_fedora,
        ):
            self.config.write_text(json.dumps(data))
            with (
                self.subTest(profiles=sorted(data["profiles"])),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                self.assertRaisesRegex(
                    iso_chain.ValidationError,
                    "every profile must be rocky or rhel, or every profile ubuntu",
                ),
            ):
                iso_chain.build_iso(self.args())
            run.assert_not_called()

    def test_refuses_operator_configuration_before_grub_or_the_engine(self):
        canary = "PRIVATE_OPERATOR_CANARY"
        text = f"# {canary}\n"
        cases = [
            (
                ubuntu_manifest_data(
                    profiles={"ubuntu": dict(ubuntu_profile(), operator_user_data=text)}
                ),
                "operator_user_data: must be #cloud-config",
            ),
        ]
        for data, reason in cases:
            self.config.write_text(json.dumps(data))
            for name, call in (
                ("build", lambda: iso_chain.build_iso(self.args())),
                ("container", lambda: iso_chain.container_build_command(self.args(), "podman")),
            ):
                with (
                    self.subTest(profile=data["selected_profile"], reason=reason, call=name),
                    mock.patch("scripts.iso_chain.subprocess.run") as run,
                    self.assertRaisesRegex(iso_chain.ValidationError, reason) as caught,
                ):
                    call()
                run.assert_not_called()
                self.assertNotIn(canary, str(caught.exception))
                self.assertIn("(ADR 0034)", str(caught.exception))
                self.assertFalse(self.output.exists())

    def test_refuses_an_unrenderable_ubuntu_lpar_without_echoing_it(self):
        data = ubuntu_manifest_data(ssh_authorized_keys=[KEY], login_user="core", lpar="sys-r1-")
        self.config.write_text(json.dumps(data))
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "lpar") as caught,
        ):
            iso_chain.build_iso(self.args())
        run.assert_not_called()
        self.assertNotIn("sys-r1-", str(caught.exception))

    def test_ubuntu_login_values_stage_and_bind_user_data(self):
        data = ubuntu_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.config.write_text(json.dumps(data))
        manifest, _, digest = iso_chain.load_manifest(self.config)
        rendered = iso_chain._ubuntu_user_data(manifest)
        sha256 = hashlib.sha256(rendered).hexdigest()
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertEqual((stage / "user-data").read_bytes(), rendered)
            self.assertEqual((stage / "meta-data").read_bytes(), b"")
            self.assertFalse((stage / "profiles").exists())
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn(f" iso_chain.profile_user_data_size={len(rendered)} ", config)
            self.assertIn(f" iso_chain.profile_user_data_sha256={sha256} ", config)
            self.assertNotIn("load_env", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            result = json.loads(iso_chain.build_iso(self.args(profiles=empty)))
        run.assert_called_once()
        self.assertEqual((result["distribution"], result["release"]), ("ubuntu", "26.04.1"))
        self.assertNotIn("core", json.dumps(result))
        arguments = iso_chain._kernel_arguments(manifest, digest, "ubuntu")
        live = arguments.index(
            "iso_chain.profile_live_iso_path=/ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso"
        )
        self.assertEqual(
            arguments[live + 1 : live + 3],
            [
                f"iso_chain.profile_user_data_size={len(rendered)}",
                f"iso_chain.profile_user_data_sha256={sha256}",
            ],
        )
        self.assertEqual(iso_chain._profile_user_data(manifest, "ubuntu"), rendered)

    def test_operator_user_data_stages_and_binds_for_ubuntu(self):
        autoinstall = {"version": 1, "late-commands": ["echo PRIVATE_OPERATOR_CANARY"]}
        text = "#cloud-config\n" + json.dumps({"autoinstall": autoinstall}) + "\n"
        profile = dict(ubuntu_profile(), operator_user_data=text)
        self.config.write_text(json.dumps(ubuntu_manifest_data(profiles={"ubuntu": profile})))
        manifest, _, digest = iso_chain.load_manifest(self.config)
        composed = iso_chain._operator_user_data(text, "profiles.ubuntu.operator_user_data")
        sha256 = hashlib.sha256(composed).hexdigest()
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertEqual((stage / "user-data").read_bytes(), composed)
            self.assertEqual((stage / "meta-data").read_bytes(), b"")
            self.assertFalse((stage / "profiles").exists())
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertNotIn("PRIVATE_OPERATOR_CANARY", config)
            self.assertNotIn("grubenv", config)
            self.assertIn(f" iso_chain.profile_user_data_size={len(composed)} ", config)
            self.assertIn(f" iso_chain.profile_user_data_sha256={sha256} ", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            iso_chain.build_iso(self.args(profiles=empty))
        run.assert_called_once()
        self.assertEqual(iso_chain._profile_user_data(manifest, "ubuntu"), composed)
        arguments = iso_chain._kernel_arguments(manifest, digest, "ubuntu")
        self.assertIn(f"iso_chain.profile_user_data_sha256={sha256}", arguments)

    def test_keyless_ubuntu_command_line_names_no_user_data(self):
        manifest, _, digest = iso_chain.load_manifest_bytes(
            json.dumps(ubuntu_manifest_data()).encode()
        )
        arguments = iso_chain._kernel_arguments(manifest, digest, "ubuntu")
        self.assertFalse(any("user_data" in argument for argument in arguments))
        self.assertIsNone(iso_chain._profile_user_data(manifest, "ubuntu"))

    def test_refuses_unrenderable_rocky_login_values_without_echoing_them(self):
        opaque = "--opaque-key-value"
        for changes, field in (
            ({"ssh_authorized_keys": [KEY, opaque], "login_user": "core"}, r"\[1\]"),
            ({"ssh_authorized_keys": [KEY], "login_user": "core", "lpar": "sys-r1-"}, "lpar"),
        ):
            self.config.write_text(json.dumps(rocky_manifest_data(**changes)))
            with (
                self.subTest(field=field),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                self.assertRaisesRegex(iso_chain.ValidationError, field) as caught,
            ):
                iso_chain.build_iso(self.args())
            run.assert_not_called()
            self.assertNotIn(opaque, str(caught.exception))
            self.assertNotIn("sys-r1-", str(caught.exception))

    def test_reserved_accounts(self):
        names = (
            "bin daemon games lp mail nobody sync adm ftp halt operator shutdown "
            "_apt backup irc list man news proxy sys uucp www-data"
        )
        for factory in (rocky_manifest_data, rhel_manifest_data, ubuntu_manifest_data):
            for name in names.split():
                data = factory(login_user=name, ssh_authorized_keys=[KEY], login_admin=True)
                self.config.write_text(json.dumps(data))
                with (
                    self.subTest(profile=factory.__name__, name=name),
                    mock.patch("scripts.iso_chain.subprocess.run") as run,
                    mock.patch("scripts.iso_chain.subprocess.Popen") as popen,
                    self.assertRaisesRegex(
                        iso_chain.ValidationError,
                        "^manifest login_user: must not be a system account$",
                    ),
                ):
                    iso_chain.build_iso(self.args())
                run.assert_not_called()
                popen.assert_not_called()

    def test_refuses_root_as_the_login_user_before_any_external_command(self):
        canary = "ssh-ed25519 AAAA private-canary"
        for factory in (rocky_manifest_data, rhel_manifest_data, ubuntu_manifest_data):
            for admin in ({}, {"login_admin": True}):
                self.config.write_text(
                    json.dumps(factory(ssh_authorized_keys=[canary], login_user="root", **admin))
                )
                with (
                    self.subTest(factory=factory.__name__, admin=admin),
                    mock.patch("scripts.iso_chain.subprocess.run") as run,
                    mock.patch("scripts.iso_chain.subprocess.Popen") as popen,
                    self.assertRaisesRegex(
                        iso_chain.ValidationError, "manifest login_user: must not be root"
                    ) as caught,
                ):
                    iso_chain.build_iso(self.args())
                run.assert_not_called()
                popen.assert_not_called()
                self.assertNotIn("private-canary", str(caught.exception))

    def test_rocky_login_values_stage_and_bind_a_derived_kickstart(self):
        data = rocky_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.config.write_text(json.dumps(data))
        manifest, _, digest = iso_chain.load_manifest(self.config)
        rendered = iso_chain._kickstart(manifest, "rocky")
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertEqual((stage / "profiles/rocky/ks.cfg").read_bytes(), rendered)
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn("iso_chain.profile_kickstart_path=/profiles/rocky/ks.cfg ", config)
            self.assertIn(f"iso_chain.profile_kickstart_size={len(rendered)} ", config)
            sha256 = hashlib.sha256(rendered).hexdigest()
            self.assertIn(f"iso_chain.profile_kickstart_sha256={sha256} ", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            result = json.loads(iso_chain.build_iso(self.args(profiles=empty)))
        run.assert_called_once()
        self.assertEqual((result["distribution"], result["release"]), ("rocky", "9.8"))
        self.assertNotIn("core", json.dumps(result))
        self.assertEqual(
            iso_chain._kernel_arguments(manifest, digest, "rocky")[-7:-4],
            [
                "iso_chain.profile_kickstart_path=/profiles/rocky/ks.cfg",
                f"iso_chain.profile_kickstart_size={len(rendered)}",
                f"iso_chain.profile_kickstart_sha256={hashlib.sha256(rendered).hexdigest()}",
            ],
        )

    def test_rhel_login_values_stage_and_bind_a_derived_kickstart(self):
        data = rhel_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.config.write_text(json.dumps(data))
        manifest, _, _ = iso_chain.load_manifest(self.config)
        rendered = iso_chain._kickstart(manifest, "rhel")
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertEqual((stage / "profiles/rhel/ks.cfg").read_bytes(), rendered)
            self.assertFalse((stage / "profiles/rocky").exists())
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn("iso_chain.profile_kickstart_path=/profiles/rhel/ks.cfg ", config)
            self.assertIn(f"iso_chain.profile_kickstart_size={len(rendered)} ", config)
            sha256 = hashlib.sha256(rendered).hexdigest()
            self.assertIn(f"iso_chain.profile_kickstart_sha256={sha256} ", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            result = json.loads(iso_chain.build_iso(self.args(profiles=empty)))
        run.assert_called_once()
        self.assertEqual((result["distribution"], result["release"]), ("rhel", "9.8"))
        self.assertNotIn("core", json.dumps(result))

    def test_mixed_rocky_and_rhel_login_values_stage_each_kickstart(self):
        data = rocky_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        data["profiles"]["rhel"] = rhel_profile()
        self.config.write_text(json.dumps(data))
        manifest, _, _ = iso_chain.load_manifest(self.config)
        rocky = iso_chain._kickstart(manifest, "rocky")
        rhel = iso_chain._kickstart(manifest, "rhel")
        self.assertNotEqual(rocky, rhel)
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertEqual((stage / "profiles/rocky/ks.cfg").read_bytes(), rocky)
            self.assertEqual((stage / "profiles/rhel/ks.cfg").read_bytes(), rhel)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            iso_chain.build_iso(self.args(profiles=empty))
        run.assert_called_once()

    def test_operator_kickstart_stages_and_binds_for_each_distribution(self):
        text = "# PRIVATE_OPERATOR_CANARY\n%post\necho operator\n%end\nreboot\n"
        for factory, profile, name in (
            (manifest_data, fedora_profile, "fedora"),
            (rocky_manifest_data, rocky_profile, "rocky"),
            (rhel_manifest_data, rhel_profile, "rhel"),
        ):
            data = factory(profiles={name: dict(profile(), operator_kickstart=text)})
            self.config.write_text(json.dumps(data))
            manifest, _, digest = iso_chain.load_manifest(self.config)
            composed = iso_chain._operator_kickstart(text, failure_poweroff=False)
            empty = self.root / f"empty-{name}"
            empty.mkdir()

            def fake_run(command, check, composed=composed, name=name, **kwargs):
                stage = Path(command[5])
                staged = (stage / f"profiles/{name}/ks.cfg").read_bytes()
                self.assertEqual(staged, composed)
                self.assertTrue(staged.startswith(b"%pre --erroronfail"))
                self.assertTrue(staged.endswith(iso_chain.OPERATOR_KICKSTART_MARKER.encode()))
                self.assertIn(text.encode(), staged)
                config = (stage / "boot/grub/grub.cfg").read_text()
                self.assertNotIn("PRIVATE_OPERATOR_CANARY", config)
                self.assertNotIn("grubenv", config)
                Path(command[4]).write_bytes(b"iso")

            with self.subTest(profile=name):
                with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
                    iso_chain.build_iso(self.args(profiles=empty))
                run.assert_called_once()
                self.assertEqual(
                    iso_chain._kernel_arguments(manifest, digest, name)[-7:-4],
                    [
                        f"iso_chain.profile_kickstart_path=/profiles/{name}/ks.cfg",
                        f"iso_chain.profile_kickstart_size={len(composed)}",
                        f"iso_chain.profile_kickstart_sha256={hashlib.sha256(composed).hexdigest()}",
                    ],
                )
                self.assertEqual(iso_chain._profile_kickstart(manifest, name)[1], composed)
                self.output.unlink()

    def test_operator_rocky_and_rhel_profiles_stage_each_file(self):
        rocky = dict(rocky_profile(), operator_kickstart="# rocky\n")
        data = rocky_manifest_data(
            profiles={"rocky": rocky, "rhel": dict(rhel_profile(), operator_kickstart="# rhel\n")}
        )
        self.config.write_text(json.dumps(data))
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            for name in ("rocky", "rhel"):
                staged = (stage / f"profiles/{name}/ks.cfg").read_text()
                self.assertIn(f"# {name}\n", staged)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            iso_chain.build_iso(self.args(profiles=empty))
        run.assert_called_once()

    def test_keyless_rocky_command_line_names_no_kickstart(self):
        manifest, _, digest = iso_chain.load_manifest_bytes(
            json.dumps(rocky_manifest_data()).encode()
        )
        arguments = iso_chain._kernel_arguments(manifest, digest, "rocky")
        self.assertFalse(any("kickstart" in argument for argument in arguments))
        self.assertIsNone(iso_chain._profile_kickstart(manifest, "rocky"))

    def test_build_returns_canonical_media_result(self):
        data = json.loads(self.config.read_text())
        self.config.write_text(
            json.dumps(dict(data, profiles={"fedora": data["profiles"]["fedora"]}))
        )

        def fake_run(command, check, **kwargs):
            self.assertIs(kwargs["stdout"], sys.stderr)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            encoded = iso_chain.build_iso(self.args())
        self.assertTrue(encoded.endswith(b"}\n"))
        result = json.loads(encoded)
        self.assertEqual(
            encoded, json.dumps(result, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )
        self.assertEqual(
            sorted(result),
            [
                "architecture",
                "distribution",
                "format",
                "iso_sha256",
                "iso_size",
                "mac",
                "manifest_sha256",
                "network",
                "release",
            ],
        )
        self.assertEqual(result["format"], "iso-chain-media-v1")
        self.assertEqual(result["architecture"], "ppc64le")
        self.assertEqual(result["iso_sha256"], hashlib.sha256(b"iso").hexdigest())
        self.assertEqual(result["iso_size"], 3)
        self.assertEqual(result["manifest_sha256"], iso_chain.load_manifest(self.config)[2])
        self.assertEqual((result["distribution"], result["release"]), ("fedora", "44"))
        self.assertEqual(result["mac"], "52:54:00:12:34:56")
        self.assertEqual(
            result["network"],
            {
                "address": "10.0.2.15/24",
                "routes": [{"destination": "0.0.0.0/0", "gateway": "10.0.2.2"}],
                "dns": ["10.0.2.3"],
            },
        )

    def test_multi_profile_prepared_build_prints_no_result(self):
        self.config.write_text(
            json.dumps(
                manifest_data(profiles=base_manifest()["profiles"], selected_profile="rocky")
            )
        )

        def fake_run(command, check, **kwargs):
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            self.assertEqual(iso_chain.build_iso(self.args()), b"")
        self.assertTrue(self.output.is_file())

    def test_publishes_by_digest_with_url(self):
        args = self.publish_args(target_request())

        def fake_run(command, check, **kwargs):
            config = (Path(command[5]) / "boot/grub/grub.cfg").read_text()
            self.assertIn("menuentry 'rocky'", config)
            self.assertNotIn("menuentry 'ubuntu'", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            result = json.loads(iso_chain.build_iso(args))
            with self.assertRaisesRegex(iso_chain.ValidationError, "appeared during build"):
                iso_chain.build_iso(args)
        name = hashlib.sha256(b"iso").hexdigest() + ".iso"
        self.assertEqual([path.name for path in args.publish_dir.iterdir()], [name])
        self.assertEqual(result["url"], "https://media.example/iso/" + name)
        self.assertEqual(result["operation_binding"], "0" * 32)
        self.assertEqual((result["distribution"], result["release"]), ("rocky", "9.8"))

    def test_publishes_with_a_plain_http_url_on_any_host(self):
        args = SimpleNamespace(
            **{
                **vars(self.publish_args(target_request())),
                "publish_url": "http://media.example/iso",
            }
        )

        def fake_run(command, check, **kwargs):
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            result = json.loads(iso_chain.build_iso(args))
        self.assertTrue(result["url"].startswith("http://media.example/iso/"))

    def test_rejects_input_and_publish_forms_before_tool(self):
        published = self.publish_args(target_request())
        unbound = target_request()
        del unbound["operation_binding"]
        unbound_path = self.root / "unbound.json"
        unbound_path.write_text(json.dumps(unbound))
        bound_config = self.root / "bound-manifest.json"
        bound_config.write_text(
            json.dumps(
                manifest_data(
                    profiles=base_manifest()["profiles"],
                    selected_profile="rocky",
                    operation_binding="0" * 32,
                )
            )
        )
        cases = [
            self.args(config=None),
            self.args(target=published.target),
            self.args(target=published.target, base_config=published.base_config),
            self.args(output=None),
            self.args(publish_dir=published.publish_dir),
            self.args(output=None, publish_dir=published.publish_dir),
            self.args(output=None, publish_url=published.publish_url),
            SimpleNamespace(**{**vars(published), "publish_url": "ftp://opaque-host"}),
            SimpleNamespace(**{**vars(published), "publish_url": "https://opaque-host/a/"}),
            SimpleNamespace(**{**vars(published), "publish_url": "https://opaque-host/a?"}),
            SimpleNamespace(**{**vars(published), "publish_url": "https://opaque-host/a#"}),
            self.args(config=None, target=published.target, base_config=published.base_config),
            SimpleNamespace(**{**vars(published), "target": unbound_path}),
            SimpleNamespace(
                **{**vars(published), "target": None, "base_config": None, "config": bound_config}
            ),
        ]
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            for args in cases:
                with (
                    self.subTest(args=vars(args)),
                    self.assertRaises(iso_chain.ValidationError) as caught,
                ):
                    iso_chain.build_iso(args)
                self.assertNotIn("opaque-host", str(caught.exception))
        run.assert_not_called()

    def test_build_stages_manifest_menu_and_publishes_once(self):
        def fake_run(command, check, **kwargs):
            self.assertTrue(check)
            self.assertEqual(command[:3], ["grub2-mkrescue", "-d", str(self.modules.resolve())])
            digest = iso_chain.load_manifest(self.config)[2]
            self.assertEqual(command[6:], ["--", "-volid", "ISO_CHAIN_" + digest[:16].upper()])
            stage = Path(command[5])
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn("ISO_CHAIN: GRUB optical handoff", config)
            self.assertIn("set timeout=5", config)
            self.assertIn('set default="fedora"', config)
            self.assertIn("menuentry 'fedora'", config)
            self.assertIn("menuentry 'rescue'", config)
            self.assertIn("iso_chain.mac=52:54:00:12:34:56", config)
            self.assertIn("iso_chain.address=10.0.2.15/24", config)
            self.assertIn("iso_chain.route=0.0.0.0/0,10.0.2.2", config)
            self.assertIn("iso_chain.dns=10.0.2.3", config)
            self.assertIn("iso_chain.source=http://10.0.2.2:8000", config)
            self.assertIn("iso_chain.profile=fedora", config)
            for command_line in (
                line for line in config.splitlines() if line.startswith("set iso_chain_args_")
            ):
                self.assertIn("ipv6.disable=1", command_line.strip("'").split())
            self.assertIn("rd.systemd.unit=iso-chain.target", config)
            self.assertEqual(
                (stage / "iso-chain/config.json").read_bytes(),
                iso_chain.load_manifest(self.config)[1],
            )
            self.assertEqual(
                [(stage / name).read_bytes() for name in ("boot/vmlinuz", "boot/initramfs.img")],
                [b"kernel", b"initramfs"],
            )
            self.assertEqual(
                sorted(path.name for path in (stage / "profiles").rglob("*") if path.is_file()),
                ["ks.cfg"],
            )
            self.assertEqual((stage / "profiles/fedora-44/ks.cfg").read_bytes(), b"ks\n")
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            iso_chain.build_iso(self.args())
        self.assertEqual(self.output.read_bytes(), b"iso")

    def test_ubuntu_manifest_stages_no_kickstart(self):
        self.config.write_text(json.dumps(ubuntu_manifest_data()))
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertFalse((stage / "profiles").exists())
            self.assertFalse((stage / "user-data").exists())
            self.assertFalse((stage / "meta-data").exists())
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn("iso_chain.profile_live_iso_path=", config)
            self.assertNotIn("load_env", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            iso_chain.build_iso(self.args(profiles=empty))
        run.assert_called_once()
        self.assertEqual(self.output.read_bytes(), b"iso")

    def test_rocky_manifest_stages_no_kickstart(self):
        self.config.write_text(json.dumps(rocky_manifest_data()))
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertFalse((stage / "profiles").exists())
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn("iso_chain.profile_repository_path=/pub/rocky/9.8/", config)
            self.assertNotIn("iso_chain.profile_kickstart", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            iso_chain.build_iso(self.args(profiles=empty))
        run.assert_called_once()

    def test_rhel_manifest_stages_no_kickstart(self):
        self.config.write_text(json.dumps(rhel_manifest_data()))
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertFalse((stage / "profiles").exists())
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn("iso_chain.profile_repository_path=/pub/rhel/9.8/", config)
            self.assertNotIn("iso_chain.profile_kickstart", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            iso_chain.build_iso(self.args(profiles=empty))
        run.assert_called_once()

    def test_opensuse_profile_stages_nothing(self):
        self.config.write_text(json.dumps(opensuse_manifest_data()))
        empty = self.root / "empty-profiles"
        empty.mkdir()

        def fake_run(command, check, **kwargs):
            stage = Path(command[5])
            self.assertFalse((stage / "profiles").exists())
            config = (stage / "boot/grub/grub.cfg").read_text()
            self.assertIn("iso_chain.profile_repository_path=/distribution/leap/15.6/", config)
            self.assertNotIn("iso_chain.profile_treeinfo", config)
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run) as run:
            iso_chain.build_iso(self.args(profiles=empty))
        run.assert_called_once()

    def test_rejects_profile_digest_mismatch_before_running_tool(self):
        for name, content, label in (
            ("ks.cfg", b"k", "profile Kickstart: size does not match"),
            ("ks.cfg", b"kX\n", "profile Kickstart does not match the manifest"),
        ):
            target = self.profiles / "profiles/fedora-44" / name
            original = target.read_bytes()
            target.write_bytes(content)
            self.addCleanup(target.write_bytes, original)
            with (
                self.subTest(name=name),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                self.assertRaisesRegex(iso_chain.ValidationError, label),
            ):
                iso_chain.build_iso(self.args())
            run.assert_not_called()
            target.write_bytes(original)

    def test_build_rejects_bad_inputs_before_running_tool(self):
        for changes in (
            {"kernel": self.root / "missing"},
            {"initramfs": self.modules},
            {"grub_modules": self.kernel},
            {"config": self.root / "missing.json"},
            {"profiles": self.root / "missing"},
        ):
            with (
                self.subTest(changes=changes),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
            ):
                with self.assertRaises(iso_chain.ValidationError):
                    iso_chain.build_iso(self.args(**changes))
                run.assert_not_called()

    def test_build_rejects_wrong_grub_platform_and_existing_output(self):
        (self.modules / "modinfo.sh").write_text(
            "grub_modinfo_target_cpu=x86_64\ngrub_modinfo_platform=efi\n"
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "powerpc-ieee1275"):
            iso_chain.build_iso(self.args())
        self.output.write_bytes(b"existing")
        with self.assertRaisesRegex(iso_chain.ValidationError, "already exists"):
            iso_chain.build_iso(self.args(grub_modules=self.root))

    def test_failed_tool_and_publication_race_do_not_overwrite(self):
        with (
            mock.patch(
                "scripts.iso_chain.subprocess.run",
                side_effect=subprocess.CalledProcessError(7, ["grub2-mkrescue"]),
            ),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            iso_chain.build_iso(self.args())
        self.assertFalse(self.output.exists())

        def race(command, check, **kwargs):
            Path(command[4]).write_bytes(b"generated")
            self.output.write_bytes(b"racer")

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=race),
            self.assertRaisesRegex(iso_chain.ValidationError, "appeared during build"),
        ):
            iso_chain.build_iso(self.args())
        self.assertEqual(self.output.read_bytes(), b"racer")

    def test_builds_distinct_manifests_and_rejects_too_long_command_before_tool(self):
        other = self.root / "other.json"
        other.write_text(
            json.dumps({**json.loads(self.config.read_text()), "selected_profile": "rescue"})
        )
        configs = []

        def fake_run(command, check, **kwargs):
            configs.append((Path(command[5]) / "boot/grub/grub.cfg").read_text())
            Path(command[4]).write_bytes(b"iso")

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            iso_chain.build_iso(self.args(output=self.root / "first.iso"))
            iso_chain.build_iso(self.args(config=other, output=self.root / "second.iso"))
        self.assertIn('set default="fedora"', configs[0])
        self.assertIn('set default="rescue"', configs[1])
        self.assertNotEqual(configs[0], configs[1])

        huge_profile = "p" + "a" * 2047
        profile = iso_chain.load_manifest_bytes(json.dumps(manifest_data()).encode())[0].profile(
            "fedora"
        )
        huge_manifest = iso_chain.Manifest(
            version=2,
            lpar="sys-r1",
            network=iso_chain.NetworkConfig(
                mac="52:54:00:12:34:56",
                address="10.0.2.15/24",
                routes=(("0.0.0.0/0", "10.0.2.2"),),
                dns=("10.0.2.3",),
            ),
            source="http://10.0.2.2:8000",
            profiles=((huge_profile, profile),),
            selected_profile=huge_profile,
        )
        with (
            mock.patch.object(
                iso_chain, "load_manifest", return_value=(huge_manifest, b"{}\n", "a" * 64)
            ),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "2,048"),
        ):
            iso_chain.build_iso(self.args(output=self.root / "long.iso"))
        run.assert_not_called()

    def test_longest_ftp_userinfo_fits_command_line_and_grub_quoting(self):
        source = ftp_source("u:" + "p" * 126, "mirror.example/pub/fedora")
        manifest, _, digest = iso_chain.load_manifest_bytes(
            json.dumps(manifest_data(source=source)).encode()
        )
        arguments = iso_chain._kernel_arguments(manifest, digest, "fedora")
        self.assertIn(f"iso_chain.source={source}", arguments)
        config = iso_chain._grub_config(manifest, digest)
        self.assertIn(f"set iso_chain_args_0='{' '.join(arguments)}'\n", config)

    def test_refuses_ftp_source_before_any_command(self):
        data = json.loads(self.config.read_text())
        self.config.write_text(json.dumps({**data, "source": ftp_source("fake-user:%41")}))
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "^manifest source: ") as caught,
        ):
            iso_chain.build_iso(self.args())
        run.assert_not_called()
        self.assertNotIn("fake", str(caught.exception))

    def test_publish_url_stays_credential_free(self):
        ftp_url = ftp_source(location="media.example/iso")
        for url in (ftp_url, f"https://{FTP_USERINFO}@media.example"):
            with self.subTest(url=url), self.assertRaises(iso_chain.ValidationError):
                iso_chain._validate_origin(url, "publish_url")

    def test_menu_entries_fit_the_powervm_cas_reboot_buffer(self):
        manifest, _, digest = iso_chain.load_manifest_bytes(json.dumps(manifest_data()).encode())
        config = iso_chain._grub_config(manifest, digest)
        entries = re.findall(r"^ *menuentry .*?^ *}$", config, re.MULTILINE | re.DOTALL)
        self.assertEqual(len(entries), len(manifest.profiles))
        profile_entries = entries
        for index, ((profile, _), entry) in enumerate(zip(manifest.profiles, profile_entries)):
            with self.subTest(profile=profile):
                arguments = " ".join(iso_chain._kernel_arguments(manifest, digest, profile))
                self.assertIn(f"set iso_chain_args_{index}='{arguments}'\n", config)
                self.assertIn(f"linux /boot/vmlinuz $iso_chain_args_{index}\n", entry)
                self.assertNotIn("iso_chain.", entry)
                self.assertLess(len(entry.encode()), 1024)

    def test_all_media_boot_only_optical_launcher_profiles(self):
        text = "reboot\n"
        plain = [
            factory()
            for factory in (
                manifest_data,
                rocky_manifest_data,
                rhel_manifest_data,
                ubuntu_manifest_data,
                opensuse_manifest_data,
            )
        ]
        keyed = [
            factory(ssh_authorized_keys=[KEY], login_user="core")
            for factory in (
                rocky_manifest_data,
                rhel_manifest_data,
                ubuntu_manifest_data,
            )
        ]
        operator = [
            factory(profiles={name: dict(profile(), operator_kickstart=text)})
            for factory, profile, name in (
                (manifest_data, fedora_profile, "fedora"),
                (rocky_manifest_data, rocky_profile, "rocky"),
                (rhel_manifest_data, rhel_profile, "rhel"),
            )
        ]
        operator.append(
            ubuntu_manifest_data(
                profiles={
                    "ubuntu": dict(
                        ubuntu_profile(),
                        operator_user_data='#cloud-config\n{"autoinstall": {"version": 1}}\n',
                    )
                }
            )
        )
        for data in plain + keyed + operator:
            for overwrite in (False, True):
                candidate = dict(data, overwrite_disk=True) if overwrite else data
                manifest, _, digest = iso_chain.load_manifest_bytes(json.dumps(candidate).encode())
                with self.subTest(profile=manifest.selected_profile, overwrite=overwrite):
                    config = iso_chain._grub_config(manifest, digest)
                    self.assertTrue(
                        config.startswith(
                            f'set timeout=5\nset default="{manifest.selected_profile}"\n'
                        )
                    )
                    for forbidden in (
                        "search",
                        "configfile",
                        "grubenv",
                        "installed_disk",
                        "load_env",
                    ):
                        self.assertNotIn(forbidden, config)
                    self.assertEqual(config.count("menuentry "), len(manifest.profiles))
                    self.assertEqual(config.count("GRUB optical handoff"), len(manifest.profiles))

    def verify(self, content: str):
        path = self.root / "boot.log"
        path.write_text(content)
        return iso_chain.verify_log(path)

    def test_accepts_ordered_distinct_kernel_evidence(self):
        self.assertEqual(
            self.verify(valid_log()),
            ("optical-boot: passed", "network: passed", "kexec: passed"),
        )

    def test_rejects_missing_reordered_or_replayed_evidence(self):
        for content in (
            valid_log().replace("Successfully loaded\n", ""),
            "\n".join(reversed(valid_log().splitlines())),
            valid_log(FIRST_ID),
            valid_log().replace(SECOND_ID, "not-a-uuid"),
            valid_log().replace("Linux version 6.17.1\n", ""),
        ):
            with self.subTest(content=content), self.assertRaises(iso_chain.ValidationError):
                self.verify(content)

    def test_classifies_second_kernel_without_service_marker(self):
        content = valid_log().rsplit("\n", 1)[0]
        with self.assertRaisesRegex(iso_chain.ValidationError, "evidence service"):
            self.verify(content)

    def test_rejects_network_evidence_without_echoing_log(self):
        for forbidden in (
            "/l-lan@30000002",
            "ISO_CHAIN_EVIDENCE: network-disabled interfaces=eth0,lo",
            "DHCPACK from 10.0.2.2",
        ):
            secret = f"private-{forbidden}"
            with self.subTest(forbidden=forbidden):
                with self.assertRaises(iso_chain.ValidationError) as caught:
                    self.verify(valid_log() + "\n" + forbidden + "\n" + secret)
                self.assertNotIn(secret, str(caught.exception))

    def test_bounds_the_bytes_read_from_a_console_log(self):
        path = self.root / "boot.log"
        path.write_bytes(b"placeholder")
        descriptor = os.open(path, os.O_RDONLY)
        self.addCleanup(os.close, descriptor)
        stream = mock.MagicMock()
        stream.__enter__.return_value = stream
        stream.fileno.return_value = descriptor
        stream.read.return_value = b"x" * (iso_chain.MAX_LOG_BYTES + 1)
        with (
            mock.patch.object(Path, "open", return_value=stream),
            self.assertRaisesRegex(iso_chain.ValidationError, "exceeds 16 MiB"),
        ):
            iso_chain.verify_log(path)
        stream.read.assert_called_once_with(iso_chain.MAX_LOG_BYTES + 1)

    def test_ignores_marker_text_inside_an_echoed_command(self):
        echoed = "printf 'ISO_CHAIN_EVIDENCE: network-disabled interfaces=eth0,lo\\n'"
        self.assertEqual(self.verify(echoed + "\n" + valid_log()), iso_chain.PASS_LINES)

    def test_rejects_echoed_positive_marker_without_emitted_evidence(self):
        echoed = "printf 'ISO_CHAIN_EVIDENCE: network-disabled interfaces=lo\\n'"
        content = valid_log().replace("ISO_CHAIN_EVIDENCE: network-disabled interfaces=lo", echoed)
        with self.assertRaises(iso_chain.ValidationError):
            self.verify(content)

    def test_rejects_boot_id_with_trailing_junk(self):
        content = valid_log().replace(
            f"first-kernel boot_id={FIRST_ID}", f"first-kernel boot_id={FIRST_ID}-junk"
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "malformed boot ID"):
            self.verify(content)

    def test_rejects_boot_id_with_misplaced_hyphens(self):
        malformed = "1111111-11111-4111-8111-111111111111"
        content = valid_log().replace(FIRST_ID, malformed)
        with self.assertRaisesRegex(iso_chain.ValidationError, "malformed boot ID"):
            self.verify(content)


SUDOERS_DROP_IN = (
    "cat >/etc/sudoers.d/90-iso-chain-login <<'ISO_CHAIN_SUDOERS'\n"
    "core ALL=(ALL) NOPASSWD:ALL\n"
    "ISO_CHAIN_SUDOERS\n"
    "chmod 0440 /etc/sudoers.d/90-iso-chain-login\n"
    "restorecon /etc/sudoers.d/90-iso-chain-login\n"
    "visudo -cf /etc/sudoers.d/90-iso-chain-login\n"
)


EXPECTED_FAILURE_HOOK = (
    "# ADR 0039: text mode asks instead of failing, so the error hook never runs there.\n"
    "cmdline\n"
    "%onerror --interpreter=/bin/sh\n"
    "# ADR 0039: the installer failed; print ADR 0038's marker and power off.\n"
    'printf "\\nISO_CHAIN: failed stage=installer\\n" >/dev/console || :\n'
    "systemctl poweroff --force || :; echo o >/proc/sysrq-trigger\n"
    "%end\n"
)
EXPECTED_GUARD_TRAP = (
    'trap \'status=$?; [ "$status" -eq 0 ] || '
    '{ printf "\\nISO_CHAIN: failed stage=installer\\n" >/dev/console || :; '
    "systemctl poweroff --force || :; echo o >/proc/sysrq-trigger; }' EXIT\n"
)
EXPECTED_WATCH = """\
# ADR 0044: Anaconda runs no %onerror after a failed %pre or %post script or a command error, so
# watch for both from outside it.
(
    trap '' HUP
    set +eu
    while sleep 2; do
        failed=
        for line in $(sed -n 's/.*Error code [0-9-]* running the kickstart script at line \
\\([0-9]*\\)$/\\1/p' /tmp/anaconda.log); do
            sed -n "${line}p" /run/install/ks.cfg |
                grep -Eq '^[^#]*[[:space:]]--erroronfail([[:space:]]|$)' && failed=1
        done
        case "$(tmux list-panes -t anaconda:main -F '#{pane_dead} #{pane_dead_status}')" in
        '1 0') [ -n "$failed" ] || exit ;;
        '1 '*) failed=1 ;;
        esac
        [ -n "$failed" ] || continue
        [ "$(systemctl is-system-running)" != stopping ] || exit
        printf "\\nISO_CHAIN: failed stage=installer\\n" >/dev/console || :
        systemctl poweroff --force || :; echo o >/proc/sysrq-trigger
        exit
    done
) </dev/null >/dev/null 2>&1 &
"""


ZERO_LINE = "zero=30e14955ebf1352266dc2ff8067e68104607e750abb9d3b36582b8af909fcb58\n"


def zero_check(prefix):
    """ADR 0018's zero first/last MiB check as a guard with this failure prefix renders it."""
    blank = f"echo '{prefix}: failed blank' >&2; exit 1"
    return (
        'sectors=$(cat "/sys/block/$disk/size")\n'
        f"case \"$sectors\" in '' | *[!0-9]*) {blank} ;; esac\n"
        "for skip in 0 $((sectors - 2048)); do\n"
        '    found=$(dd if="/dev/$disk" bs=512 skip="$skip" count=2048 2>/dev/null | sha256sum)\n'
        f'    [ "${{found%% *}}" = "$zero" ] || {{ {blank}; }}\n'
        "done\n"
    )


def without_zero_check(text, prefix="iso-chain-disk"):
    """The expected opted-in guard text: the plain text less its one zero check (ADR 0045)."""
    assert text.count(ZERO_LINE) == 1 and text.count(zero_check(prefix)) == 1
    return text.replace(ZERO_LINE, "").replace(zero_check(prefix), "")


def run_guard(test, script, data):
    """Run a guard script against one fake disk holding data; return its status and stderr."""
    root = Path(test.enterContext(tempfile.TemporaryDirectory()))
    (root / "block/vda/device").mkdir(parents=True)
    (root / "block/vda/size").write_text(f"{len(data) // 512}\n")
    (root / "dev").mkdir()
    (root / "dev/vda").write_bytes(data)
    script = script.replace("/sys/block", str(root / "block")).replace(
        "/dev/$disk", f"{root}/dev/$disk"
    )
    script = script.replace("cat >/tmp/", f"cat >{root}/")
    done = subprocess.run(
        ["/bin/sh", "-c", script], capture_output=True, text=True, timeout=60, check=False
    )
    return done.returncode, done.stderr


def guard_script(text):
    """The tool-owned guard %pre body of a Kickstart, from its set -eu to its %end."""
    start = text.index(
        "set -eu\n", text.index("%pre --erroronfail --interpreter=/bin/sh\n# ADR 0018")
    )
    return text[start : text.index("%end\n", start)]


NONZERO_DISK = b"\x01" * (4 * 1024 * 1024)


def armed(text):
    """The default Kickstart text with ADR 0039's trap added after each tool-owned set -eu."""
    return text.replace("set -eu\n", "set -eu\n" + EXPECTED_GUARD_TRAP)


class RockyKickstartTests(unittest.TestCase):
    def render(self, keys=(KEY,), **changes):
        data = rocky_manifest_data(ssh_authorized_keys=list(keys), login_user="core", **changes)
        manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        return iso_chain._kickstart(manifest, "rocky").decode()

    def test_failure_poweroff_appends_one_fixed_hook_and_nothing_else(self):
        plain = self.render()
        armed_text = self.render(failure_poweroff=True)
        self.assertNotIn("%onerror", plain)
        self.assertNotIn("trap", plain)
        self.assertEqual(armed_text, armed(plain) + EXPECTED_FAILURE_HOOK)
        self.assertEqual(armed_text.count("%onerror"), 1)
        self.assertEqual(armed_text.count("trap "), 3)
        self.assertEqual(armed_text.count("--erroronfail"), plain.count("--erroronfail"))

    def test_overwrite_disk_drops_only_the_zero_check(self):
        plain = self.render()
        opted = self.render(overwrite_disk=True)
        self.assertEqual(opted, without_zero_check(plain))
        self.assertIn('[ "$count" -eq 1 ]', guard_script(opted))
        status, error = run_guard(self, guard_script(plain), NONZERO_DISK)
        self.assertEqual((status, error), (1, "iso-chain-disk: failed blank\n"))
        self.assertEqual(run_guard(self, guard_script(opted), NONZERO_DISK), (0, ""))
        both = self.render(overwrite_disk=True, failure_poweroff=True)
        self.assertEqual(both, without_zero_check(self.render(failure_poweroff=True)))

    def test_custom_install_settings(self):
        settings = install_data(
            timezone="Europe/London", locale="en_GB.UTF-8", keyboard="gb", packages=["tmux", "vim"]
        )
        rendered = self.render(install=settings)
        expected = self.render().replace("lang en_US.UTF-8\n", "lang en_GB.UTF-8\n")
        expected = expected.replace("keyboard us\n", "keyboard gb\n")
        expected = expected.replace("timezone UTC --utc\n", "timezone Europe/London --utc\n")
        expected = expected.replace("@^minimal-environment\n", "@^minimal-environment\ntmux\nvim\n")
        self.assertEqual(rendered, expected)
        self.assertNotIn("--ignoremissing", rendered)

    def test_custom_content_binding(self):
        baseline = self.render(install=install_data()).encode()
        self.assertEqual(baseline, self.render().encode())
        for change in (
            {"timezone": "Asia/Tokyo"},
            {"locale": "en_GB.UTF-8"},
            {"keyboard": "gb"},
            {"packages": ["tmux"]},
        ):
            with self.subTest(change=change):
                data = rocky_manifest_data(
                    login_user="core", ssh_authorized_keys=[KEY], install=install_data(**change)
                )
                manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
                artifact, rendered = iso_chain._profile_kickstart(manifest, "rocky")
                self.assertNotEqual(rendered, baseline)
                self.assertEqual(artifact.size, len(rendered))
                self.assertEqual(artifact.sha256, hashlib.sha256(rendered).hexdigest())

    def test_bundled_presets(self):
        for distribution, name in (
            ("rocky", "rocky-9.8-minimal-v1.json"),
            ("ubuntu", "ubuntu-26.04.1-server-v1.json"),
        ):
            preset = iso_chain.REPOSITORY_ROOT / "assets/presets" / name
            with self.subTest(preset=name):
                self.assertEqual(json.loads(preset.read_text()), install_data(distribution))

    def test_every_key_round_trips_through_the_kickstart_tokenizer(self):
        keys = [
            "ssh-ed25519 AAAA a'b",
            'ssh-ed25519 AAAA "q" \\ # %pre $(id) `id`',
            "%post",
            "%end ssh-ed25519 AAAA",
            "ssh-ed25519 AAAA \u043a\u043b\u044e\u0447",
        ]
        rendered = self.render(keys)
        lines = [line for line in rendered.splitlines() if line.startswith("sshkey ")]
        self.assertEqual(
            [shlex.split(line, comments=True) for line in lines],
            [["sshkey", "--username=core", key] for key in keys],
        )
        self.assertEqual(rendered.count("\nuser --name=core\n"), 1)
        for header, count in (("%pre", 1), ("%post", 2), ("%packages", 1)):
            headers = [line.split(" ")[0] for line in rendered.splitlines()]
            self.assertEqual(headers.count(header), count, header)
        self.assertEqual(rendered.splitlines()[-1], "reboot")
        for forbidden in ("poweroff", "halt", "shutdown", "rootpw --plaintext", "--password"):
            self.assertNotIn(forbidden, rendered)

    def test_grants_the_login_user_no_administrative_access(self):
        # ADR 0023: the login user gets no group, password, or sudo rule; root stays locked.
        rendered = self.render()
        lines = rendered.splitlines()
        commands = [line for line in lines if line.split(" ")[0] in ("user", "rootpw")]
        self.assertEqual(commands, ["user --name=core", "rootpw --lock"])
        for grant in (
            "wheel",
            "sudo",
            "admin",
            "usermod",
            "gpasswd",
            "--groups",
            "--password",
            "--iscrypted",
        ):
            self.assertNotIn(grant, rendered)

    def test_login_admin_renders_the_fixed_rule_and_nothing_else(self):
        plain = self.render()
        granted = self.render(login_admin=True)
        self.assertEqual(granted.count(SUDOERS_DROP_IN), 1)
        self.assertEqual(granted.replace(SUDOERS_DROP_IN, ""), plain)
        self.assertLess(granted.index(SUDOERS_DROP_IN), granted.index("iso_chain_installed=1"))
        commands = [
            line for line in granted.splitlines() if line.split(" ")[0] in ("user", "rootpw")
        ]
        self.assertEqual(commands, ["user --name=core", "rootpw --lock"])
        for forbidden in ("wheel", "--groups", "--password", "--iscrypted", "usermod", "chpasswd"):
            self.assertNotIn(forbidden, granted)

    def test_generated_lines_start_with_fixed_commands(self):
        template = iso_chain.ROCKY_KICKSTART.read_text()
        rendered = self.render(["ssh-ed25519 AAAA one", "ssh-ed25519 AAAA two"])
        self.assertTrue(rendered.endswith(template))
        generated = rendered[: -len(template)]
        section = False
        for line in generated.splitlines():
            if line.startswith("%post"):
                section = True
            elif line == "%end":
                section = False
            elif not section:
                self.assertIn(line.split(" ")[0], ("network", "user", "sshkey"))

    def test_the_largest_login_values_fit_the_kickstart_bound(self):
        rendered = self.render(["'" * iso_chain.MAX_KEY_LENGTH] * iso_chain.MAX_KEYS)
        self.assertLessEqual(len(rendered.encode()), iso_chain.MAX_KICKSTART_BYTES)
        wide = self.render(["\U0001f511" * iso_chain.MAX_KEY_LENGTH] * iso_chain.MAX_KEYS)
        self.assertLessEqual(len(wide.encode()), iso_chain.MAX_KICKSTART_BYTES)

    def test_names_no_fixed_device_and_keeps_the_installer_disk_guard(self):
        rendered = self.render()
        self.assertIsNone(re.search(r"\b(?:[vsh]d[a-z]+|nvme\d+n\d+)\b", rendered))
        pre = rendered[rendered.index("%pre ") : rendered.index("%end", rendered.index("%pre "))]
        for option in ("--only-use=", "--drives=", "--boot-drive=", "--ondisk="):
            values = re.findall(re.escape(option) + r"(\S+)", pre)
            self.assertTrue(values, option)
            self.assertEqual(set(values), {"$disk"}, option)
        for guard in (
            '[ "$count" -eq 1 ] || { echo "iso-chain-disk: failed count=$count" >&2; exit 1; }',
            "for skip in 0 $((sectors - 2048)); do",
            '[ "${found%% *}" = "$zero" ] || { echo \'iso-chain-disk: failed blank\' >&2; exit 1; }',
            "zero=" + hashlib.sha256(bytes(1024 * 1024)).hexdigest(),
            'case "${entry##*/}" in sr*) continue ;; esac',
        ):
            self.assertIn(guard, pre)
        self.assertIn("%pre --erroronfail --interpreter=/bin/sh\n", rendered)
        self.assertIn('--leavebootorder --append="console=hvc0 ipv6.disable=1"\n', rendered)

    def test_renders_the_manifest_host_name_and_persistent_static_network(self):
        rendered = self.render(
            network={
                "mac": "52:54:00:12:34:56",
                "address": "10.0.2.15/24",
                "routes": [
                    {"destination": "192.0.2.0/24", "gateway": "10.0.2.4"},
                    {"destination": "0.0.0.0/0", "gateway": "10.0.2.2"},
                ],
                "dns": ["10.0.2.3", "10.0.2.5"],
            }
        )
        self.assertIn("\nnetwork --hostname=sys-r1\n", "\n" + rendered)
        keyfile = (
            "[connection]\nid=iso-chain\ntype=ethernet\nautoconnect=true\n\n"
            "[ethernet]\nmac-address=52:54:00:12:34:56\n\n"
            "[ipv4]\nmethod=manual\naddress1=10.0.2.15/24\ngateway=10.0.2.2\n"
            "route1=192.0.2.0/24,10.0.2.4\ndns=10.0.2.3;10.0.2.5;\n\n"
            "[ipv6]\nmethod=disabled\n"
        )
        self.assertIn(keyfile, rendered)
        self.assertIn(
            "rm -f /etc/NetworkManager/system-connections/* "
            "/etc/sysconfig/network-scripts/ifcfg-*\n",
            rendered,
        )
        self.assertIn(
            "restorecon /etc/NetworkManager/system-connections/iso-chain.nmconnection\n", rendered
        )
        no_dns = self.render(
            network={**rocky_manifest_data()["network"], "dns": []},
        )
        self.assertNotIn("dns=", no_dns)

    def test_ends_with_the_completion_marker_after_every_rendered_step(self):
        rendered = self.render()
        marker = (
            "%post --erroronfail --interpreter=/bin/sh\n"
            "# ADR 0021, ADR 0054: retain the final installer completion marker.\n"
            "set -eu\n"
            "grub2-editenv /boot/grub2/grubenv set iso_chain_installed=1\n"
            "%end\n"
            "\n"
            "reboot\n"
        )
        self.assertTrue(rendered.endswith(marker))
        self.assertEqual(rendered.count("iso_chain_installed"), 1)
        self.assertLess(rendered.index("ISO_CHAIN_KEYFILE"), rendered.rindex("%post "))

    def test_rendering_is_deterministic_and_bound_to_login_values(self):
        self.assertEqual(self.render(), self.render())
        self.assertNotEqual(self.render(), self.render(["ssh-ed25519 AAAA other"]))

    def test_install_defaults(self):
        data = rocky_manifest_data(login_user="example_user", ssh_authorized_keys=[KEY])
        legacy = iso_chain.load_manifest_bytes(json.dumps(data).encode())[0]
        data["install"] = install_data()
        value = iso_chain.load_manifest_bytes(json.dumps(data).encode())[0]
        self.assertEqual(
            iso_chain._kickstart(value, "rocky"), iso_chain._kickstart(legacy, "rocky")
        )


# ADR 0034's fixed Kickstart marker, pinned independently of the module constant.
EXPECTED_OPERATOR_MARKER = (
    "%post --erroronfail --interpreter=/bin/sh\n"
    "# ADR 0021, ADR 0034, ADR 0054: retain the final installer completion marker.\n"
    "set -eu\n"
    "grub2-editenv /boot/grub2/grubenv set iso_chain_installed=1\n"
    "%end\n"
)


class DiskFirmwareLoadTests(unittest.TestCase):
    load = "Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded"

    def test_operator_proves_only_the_single_disk_firmware_load(self):
        iso_chain._verify_installed_disk_boot(self.load.encode(), "node", True)
        for invalid in (
            "",
            "Successfully loaded",
            self.load.replace("scsi@3", "ethernet@4"),
            self.load.replace("scsi@3", "scsi@3/disk@0"),
            self.load.replace("Successfully loaded", "Load failed"),
            self.load + "\n" + self.load,
            self.load + "\nTrying to load:  from: net ... ",
            self.load + "\nISO_CHAIN: GRUB optical handoff",
            self.load + "\nISO_CHAIN: configuration passed",
            self.load.replace(" ...   ", " ... \n"),
            "Trying to load:  from: net ... Successfully loaded\n" + self.load,
        ):
            with (
                self.subTest(invalid=invalid),
                self.assertRaisesRegex(iso_chain.ValidationError, "one disk firmware load"),
            ):
                iso_chain._verify_installed_disk_boot(invalid.encode(), "node", True)

    def test_rejects_service_only_witness_and_launcher_fragments(self):
        fragments = (
            "ISO_CHAIN: GRUB searching /grub2/grubenv",
            "ISO_CHAIN: GRUB installed-disk handoff",
            "media: passed",
            "artifacts: passed",
            "kexec-load: passed",
            "kexec-exec: started",
            "[    0.261] log[1]: kexec-exec: started",
        )
        for operator in (False, True):
            invalid = [f"[    0.261] log[1]: {self.load}"]
            invalid.extend(self.load + "\n" + fragment for fragment in fragments)
            for console in invalid:
                with (
                    self.subTest(operator=operator, console=console),
                    self.assertRaisesRegex(iso_chain.ValidationError, "one disk firmware load"),
                ):
                    iso_chain._verify_installed_disk_boot(
                        (console + "\nnode login: ").encode(), "node", operator
                    )
        iso_chain._verify_installed_disk_boot(
            ("\x1b[0m" + self.load + "\r\nnode login: ").encode(), "node", False
        )
        iso_chain._verify_installed_disk_boot(
            (
                self.load
                + "\nmemory: guest report\n[    1.0] unrelated kernel output\nnode login: "
            ).encode(),
            "node",
            False,
        )

    def test_derived_requires_the_expected_login_after_disk_load(self):
        iso_chain._verify_installed_disk_boot(
            (self.load + "\nnode login: ").encode(), "node", False
        )
        for invalid in (
            self.load,
            "node login: \n" + self.load,
            self.load + "\nother login: ",
            self.load + "\n[    0.261] log[1]: node login: ",
        ):
            with (
                self.subTest(invalid=invalid),
                self.assertRaisesRegex(iso_chain.ValidationError, "login prompt"),
            ):
                iso_chain._verify_installed_disk_boot(invalid.encode(), "node", False)


class HostNamePromptTests(unittest.TestCase):
    def test_the_login_prompt_names_the_first_label(self):
        name = iso_chain.load_manifest_bytes(
            json.dumps(manifest_data(hostname="node.example.test")).encode()
        )[0].prompt_name
        self.assertEqual(name, "node")
        boot = b"Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded\nnode login: \n"
        iso_chain._verify_installed_disk_boot(boot, name, False)
        with self.assertRaisesRegex(iso_chain.ValidationError, "login prompt"):
            iso_chain._verify_installed_disk_boot(boot.replace(b"node", b"sys-r1"), name, False)


class OperatorKickstartTests(unittest.TestCase):
    def test_guard_first_text_unchanged_marker_last(self):
        text = "%pre\necho operator\n%end\n\tbootloader --leavebootorder\n%post\nprivate é\n%end\n"
        composed = iso_chain._operator_kickstart(text, failure_poweroff=False).decode()
        guard, rest = composed.split(text, 1)
        self.assertEqual(rest, EXPECTED_OPERATOR_MARKER)
        template = iso_chain.ROCKY_KICKSTART.read_text()
        check = template[template.index("set -eu\nzero=") : template.index("cat >/tmp/iso-chain")]
        self.assertEqual(
            guard,
            "%pre --erroronfail --interpreter=/bin/sh\n"
            "# ADR 0018, ADR 0034: the blank-disk guard runs before every operator section.\n"
            + check
            + "%end\n",
        )
        self.assertTrue(check.endswith("done\n"))
        self.assertIn('[ "$count" -eq 1 ]', check)
        self.assertNotIn("cat >", check)
        self.assertNotIn(" of=", check)
        self.assertEqual(
            iso_chain._operator_kickstart(text, failure_poweroff=False), composed.encode()
        )

    def test_failure_poweroff_traps_the_guard_and_adds_the_hook_only_when_set(self):
        text = "%pre\necho operator\n%end\n"
        plain = iso_chain._operator_kickstart(text, failure_poweroff=False)
        self.assertEqual(iso_chain._operator_kickstart(text, failure_poweroff=False), plain)
        self.assertNotIn(b"%onerror", plain)
        self.assertEqual(
            iso_chain._operator_kickstart(text, failure_poweroff=True),
            armed(plain.decode()).replace("%end\n", EXPECTED_WATCH + "%end\n", 1).encode()
            + EXPECTED_FAILURE_HOOK.encode(),
        )
        self.assertEqual(
            iso_chain._operator_kickstart(text, failure_poweroff=True).count(b"' EXIT"), 2
        )
        own = "%pre\nset -eu\nfalse\n%end\n"
        composed = iso_chain._operator_kickstart(own, failure_poweroff=True).decode()
        self.assertEqual(composed.count("' EXIT"), 2)
        self.assertIn(own, composed)
        with self.assertRaisesRegex(iso_chain.ValidationError, "^composed Kickstart exceeds"):
            overhead = len(iso_chain._operator_kickstart("\n", failure_poweroff=True)) - 1
            iso_chain._operator_kickstart(
                "x" * (1024 * 1024 - overhead) + "\n", failure_poweroff=True
            )

    def test_overwrite_disk_drops_only_the_guards_zero_check(self):
        text = "%pre\necho operator\n%end\n"
        for poweroff in (False, True):
            plain = iso_chain._operator_kickstart(text, failure_poweroff=poweroff).decode()
            opted = iso_chain._operator_kickstart(
                text, failure_poweroff=poweroff, overwrite_disk=True
            ).decode()
            with self.subTest(failure_poweroff=poweroff):
                self.assertEqual(opted, without_zero_check(plain))
                self.assertEqual(opted.count(EXPECTED_WATCH), int(poweroff))
        plain = iso_chain._operator_kickstart(text, failure_poweroff=False).decode()
        opted = without_zero_check(plain)
        self.assertEqual(run_guard(self, guard_script(plain), NONZERO_DISK)[0], 1)
        self.assertEqual(run_guard(self, guard_script(opted), NONZERO_DISK), (0, ""))
        profile = dict(rocky_profile(), operator_kickstart=text)
        data = rocky_manifest_data(profiles={"rocky": profile}, overwrite_disk=True)
        manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.assertEqual(iso_chain._profile_kickstart(manifest, "rocky")[1].decode(), opted)

    def run_watcher(self, header, *, log="", pane="0 ", system="running"):
        """Run the composed watcher against fake installer state; return its console and power-off."""
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        composed = iso_chain._operator_kickstart("reboot\n", failure_poweroff=True).decode()
        script = composed[composed.index("(\n    trap") : composed.index("%end\n")]
        for path in (
            "/tmp/anaconda.log",
            "/run/install/ks.cfg",
            "/dev/console",
            "/proc/sysrq-trigger",
        ):
            self.assertIn(path, script)
            (root / Path(path).name).write_text("")
            script = script.replace(path, str(root / Path(path).name))
        (root / "anaconda.log").write_text(log)
        (root / "ks.cfg").write_text(f"text\n{header}\nfalse\n%end\n")
        # The third sleep fails, so a watcher that sees nothing also ends.
        tools = {
            "sleep": f'echo x >>"{root}/ticks"; [ "$(wc -l <"{root}/ticks")" -lt 3 ]',
            "tmux": f"echo '{pane}'",
            "systemctl": f'[ "$1" != poweroff ] || echo "$*" >>"{root}/off"; echo {system}',
        }
        (root / "bin").mkdir()
        for name, body in tools.items():
            (root / "bin" / name).write_text(f"#!/bin/sh\n{body}\n")
            (root / "bin" / name).chmod(0o755)
        subprocess.run(
            ["/bin/sh", "-c", f"set -eu\n{script}wait"],
            env={"PATH": f"{root}/bin:/usr/bin:/bin"},
            timeout=30,
            check=True,
        )
        off = (root / "off").read_text() if (root / "off").exists() else ""
        return (root / "console").read_text(), off, (root / "sysrq-trigger").read_text()

    def test_watcher_powers_off_only_after_a_fatal_anaconda_failure(self):
        failed = "16:06:07,648 ERR kickstart.script: Error code 1 running the kickstart script at"
        log = f"16:06:01,000 INF main: started\n{failed} line 2\n"
        fired = ("\nISO_CHAIN: failed stage=installer\n", "poweroff --force\n", "o\n")
        silent = ("", "", "")
        fatal = "%post --erroronfail"
        for name, header, state, expected in (
            ("fatal script", fatal, {"log": log}, fired),
            ("option order", "%pre --log=/x --erroronfail # why", {"log": log}, fired),
            ("several failures", fatal, {"log": f"{failed} line 1\n{log}"}, fired),
            ("dead pane", "%post", {"pane": "1 1"}, fired),
            ("killed pane", "%post", {"pane": "1 "}, fired),
            ("fatal script, clean exit", fatal, {"log": log, "pane": "1 0"}, fired),
            ("running install", fatal, {}, silent),
            ("finished install", fatal, {"pane": "1 0"}, silent),
            ("tolerated script", "%post", {"log": log}, silent),
            ("flag in a comment", "%post # not --erroronfail", {"log": log}, silent),
            ("flag in a value", "%post --log=/x/--erroronfail", {"log": log}, silent),
            ("longer word", "%post --erroronfail-x", {"log": log}, silent),
            ("no tmux session", "%post", {"pane": ""}, silent),
            ("shutdown", fatal, {"log": log, "pane": "1 1", "system": "stopping"}, silent),
        ):
            with self.subTest(name):
                self.assertEqual(self.run_watcher(header, **state), expected)

    def test_media_carries_the_hook_for_each_operator_distribution(self):
        for name, factory, profile in (
            ("fedora", manifest_data, dict(manifest_data()["profiles"]["fedora"])),
            ("rocky", rocky_manifest_data, rocky_profile()),
            ("rhel", rhel_manifest_data, rhel_profile()),
        ):
            profile.pop("kickstart", None)
            for opted in (False, True):
                data = factory(
                    profiles={name: dict(profile, operator_kickstart="reboot\n")},
                    **({"failure_poweroff": True} if opted else {}),
                )
                manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
                artifact, rendered = iso_chain._profile_kickstart(manifest, name)
                with self.subTest(distribution=name, armed=opted):
                    self.assertEqual(rendered.endswith(EXPECTED_FAILURE_HOOK.encode()), opted)
                    self.assertEqual(artifact.sha256, hashlib.sha256(rendered).hexdigest())

    def test_composed_size_is_bounded(self):
        overhead = len(iso_chain._operator_kickstart("\n", failure_poweroff=False)) - 1
        text = "x" * (1024 * 1024 - overhead - 1) + "\n"
        self.assertEqual(
            len(iso_chain._operator_kickstart(text, failure_poweroff=False)), 1024 * 1024
        )
        with self.assertRaisesRegex(
            iso_chain.ValidationError, "^composed Kickstart exceeds 1 MiB$"
        ) as caught:
            iso_chain._operator_kickstart("x" + text, failure_poweroff=False)
        self.assertNotIn("xxx", str(caught.exception))


class RhelKickstartTests(unittest.TestCase):
    def render(self, factory, distribution, keys=(KEY,), **changes):
        data = factory(ssh_authorized_keys=list(keys), login_user="core", **changes)
        manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        return iso_chain._kickstart(manifest, distribution).decode()

    def test_failure_poweroff_appends_one_fixed_hook_and_nothing_else(self):
        for factory, distribution in ((rhel_manifest_data, "rhel"), (rocky_manifest_data, "rocky")):
            plain = self.render(factory, distribution)
            armed_text = self.render(factory, distribution, failure_poweroff=True)
            with self.subTest(distribution=distribution):
                self.assertNotIn("%onerror", plain)
                self.assertEqual(armed_text, armed(plain) + EXPECTED_FAILURE_HOOK)
                self.assertEqual(armed_text.count("trap "), 3)

    def test_overwrite_disk_drops_only_the_zero_check(self):
        plain = self.render(rhel_manifest_data, "rhel")
        opted = self.render(rhel_manifest_data, "rhel", overwrite_disk=True)
        self.assertEqual(opted, without_zero_check(plain))
        self.assertEqual(run_guard(self, guard_script(plain), NONZERO_DISK)[0], 1)
        self.assertEqual(run_guard(self, guard_script(opted), NONZERO_DISK), (0, ""))

    def test_template_matches_rockys_apart_from_its_header_and_volume_group(self):
        def split(text):
            lines = text.splitlines(keepends=True)
            count = next(i for i, line in enumerate(lines) if not line.startswith("#"))
            return "".join(lines[:count]), "".join(lines[count:])

        rocky_header, rocky_body = split(iso_chain.ROCKY_KICKSTART.read_text())
        rhel_header, rhel_body = split(iso_chain.RHEL_KICKSTART.read_text())
        self.assertTrue(rhel_header.startswith("# Red Hat Enterprise Linux"))
        self.assertIn("ADR 0031", rhel_header)
        self.assertNotIn("rocky", rhel_header.lower())
        self.assertIn("ADR 0019", rocky_header)
        expected = rocky_body.replace("volgroup rocky", "volgroup rhel")
        expected = expected.replace("--vgname=rocky", "--vgname=rhel")
        self.assertEqual(rhel_body, expected)
        self.assertNotIn("rocky", rhel_body.lower())

    def test_render_equals_rockys_for_the_same_manifest_apart_from_the_template(self):
        keys = ["ssh-ed25519 AAAA one", "ssh-ed25519 AAAA two"]
        rocky = self.render(rocky_manifest_data, "rocky", keys)
        rhel = self.render(rhel_manifest_data, "rhel", keys)
        rocky_template = iso_chain.ROCKY_KICKSTART.read_text()
        rhel_template = iso_chain.RHEL_KICKSTART.read_text()
        self.assertTrue(rhel.endswith(rhel_template))
        self.assertTrue(rocky.endswith(rocky_template))
        self.assertEqual(rhel[: -len(rhel_template)], rocky[: -len(rocky_template)])

    def test_renders_the_login_user_keys_and_completion_marker(self):
        rendered = self.render(rhel_manifest_data, "rhel")
        self.assertIn("\nuser --name=core\n", rendered)
        self.assertEqual(rendered.count("sshkey --username=core "), 1)
        self.assertIn("volgroup rhel pv.01\n", rendered)
        self.assertIn("grub2-editenv /boot/grub2/grubenv set iso_chain_installed=1\n", rendered)
        self.assertEqual(rendered.splitlines()[-1], "reboot")
        self.assertNotIn("\nrepo ", "\n" + rendered)

    def test_grants_the_login_user_no_administrative_access(self):
        # ADR 0023: the login user gets no group, password, or sudo rule; root stays locked.
        rendered = self.render(rhel_manifest_data, "rhel")
        commands = [
            line for line in rendered.splitlines() if line.split(" ")[0] in ("user", "rootpw")
        ]
        self.assertEqual(commands, ["user --name=core", "rootpw --lock"])
        for grant in (
            "wheel",
            "sudo",
            "admin",
            "usermod",
            "gpasswd",
            "--groups",
            "--password",
            "--iscrypted",
        ):
            self.assertNotIn(grant, rendered)

    def test_login_admin_renders_the_fixed_rule_and_nothing_else(self):
        plain = self.render(rhel_manifest_data, "rhel")
        granted = self.render(rhel_manifest_data, "rhel", login_admin=True)
        self.assertEqual(granted.count(SUDOERS_DROP_IN), 1)
        self.assertEqual(granted.replace(SUDOERS_DROP_IN, ""), plain)
        self.assertLess(granted.index(SUDOERS_DROP_IN), granted.index("iso_chain_installed=1"))
        self.assertIn("\nrootpw --lock\n", granted)

    def test_refuses_unrenderable_values_without_echoing_them(self):
        opaque = "--opaque-key-value"
        for keys, changes, field in (
            ((KEY, opaque), {}, r"\[1\]"),
            ((KEY,), {"lpar": "sys-r1-"}, "lpar"),
        ):
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(iso_chain.ValidationError, field) as caught,
            ):
                self.render(rhel_manifest_data, "rhel", keys, **changes)
            self.assertNotIn(opaque, str(caught.exception))
            self.assertNotIn("sys-r1-", str(caught.exception))
        with self.assertRaisesRegex(iso_chain.ValidationError, "unattended rhel install"):
            self.render(rhel_manifest_data, "rhel", lpar="sys-r1-")
        for factory, distribution in ((rhel_manifest_data, "rhel"), (rocky_manifest_data, "rocky")):
            rendered = self.render(
                factory, distribution, hostname="node.example.test", lpar="sys-r1-"
            )
            self.assertIn("network --hostname=node.example.test\n", rendered)
            self.assertNotIn("sys-r1-", rendered)
            plain = self.render(factory, distribution)
            self.assertIn("network --hostname=sys-r1\n", plain)


class UbuntuUserDataTests(unittest.TestCase):
    def render(self, keys=(KEY,), **changes):
        data = ubuntu_manifest_data(ssh_authorized_keys=list(keys), login_user="core", **changes)
        manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        return iso_chain._ubuntu_user_data(manifest)

    def document(self, rendered: bytes) -> dict:
        header, body = rendered.decode().split("\n", 1)
        self.assertEqual(header, "#cloud-config")
        document = json.loads(body)
        self.assertEqual(list(document), ["autoinstall"])
        return document["autoinstall"]

    def test_every_key_round_trips_as_one_quoted_value(self):
        keys = [
            "ssh-ed25519 AAAA a'b",
            'ssh-ed25519 AAAA "q" \\ # %pre $(id) `id`',
            "- item",
            "key: {value}, [list] &anchor *alias !tag |block >fold",
            "ssh-ed25519 AAAA \u043a\u043b\u044e\u0447 \U0001f511",
        ]
        autoinstall = self.document(self.render(keys))
        self.assertEqual(
            autoinstall["user-data"],
            {
                "hostname": "sys-r1",
                "disable_root": True,
                "users": [
                    {
                        "name": "core",
                        "lock_passwd": True,
                        "shell": "/bin/bash",
                        "ssh_authorized_keys": keys,
                    }
                ],
            },
        )

    def test_renders_the_static_network_matched_by_mac(self):
        network = {
            "mac": "52:54:00:12:34:56",
            "address": "10.0.2.15/24",
            "routes": [{"destination": "0.0.0.0/0", "gateway": "10.0.2.2"}],
            "dns": ["10.0.2.3", "10.0.2.5"],
        }
        autoinstall = self.document(self.render(network=network))
        self.assertEqual(
            autoinstall["network"],
            {
                "version": 2,
                "ethernets": {
                    "iso0": {
                        "match": {"macaddress": "52:54:00:12:34:56"},
                        "addresses": ["10.0.2.15/24"],
                        "routes": [{"to": "default", "via": "10.0.2.2"}],
                        "nameservers": {"addresses": ["10.0.2.3", "10.0.2.5"]},
                        "dhcp4": False,
                        "dhcp6": False,
                        "accept-ra": False,
                        "link-local": [],
                    }
                },
            },
        )
        no_dns = self.document(self.render(network={**network, "dns": []}))
        self.assertNotIn("nameservers", no_dns["network"]["ethernets"]["iso0"])

    def test_template_installs_offline_with_guard_marker_and_reboot(self):
        autoinstall = self.document(self.render())
        self.assertEqual(autoinstall["version"], 1)
        self.assertEqual(
            autoinstall["apt"],
            {"geoip": False, "fallback": "offline-install", "mirror-selection": {"primary": []}},
        )
        self.assertEqual(autoinstall["refresh-installer"], {"update": False})
        self.assertEqual(autoinstall["storage"], {"layout": {"name": "direct"}})
        self.assertEqual(autoinstall["ssh"], {"install-server": True, "allow-pw": False})
        self.assertEqual(autoinstall["shutdown"], "reboot")
        self.assertEqual(
            autoinstall["late-commands"],
            [
                [
                    "curtin",
                    "in-target",
                    "--target=/target",
                    "--",
                    "grub-editenv",
                    "/boot/grub/grubenv",
                    "set",
                    "iso_chain_installed=1",
                ]
            ],
        )
        self.assertNotIn("identity", autoinstall)
        [[shell, flag, script]] = autoinstall["early-commands"]
        self.assertEqual((shell, flag), ("sh", "-c"))
        for guard in (
            '[ "$count" -eq 1 ] || { echo "autoinstall-disk: failed count=$count" >&2; exit 1; }',
            "for skip in 0 $((sectors - 2048)); do",
            "zero=" + hashlib.sha256(bytes(1024 * 1024)).hexdigest(),
            'case "${entry##*/}" in sr*) continue ;; esac',
            'echo "autoinstall-disk: passed $disk"',
        ):
            self.assertIn(guard, script)

    def test_rendering_names_no_device_and_no_launcher_failure_text(self):
        rendered = self.render().decode()
        self.assertNotIn("iso-chain", rendered)
        self.assertIsNone(re.search(r"\b(?:[vsh]d[a-z]+|nvme\d+n\d+)\b", rendered))
        for forbidden in ("poweroff", "password", "passwd:"):
            self.assertNotIn(forbidden, rendered)

    def test_grants_the_login_user_no_administrative_access(self):
        # ADR 0023: one locked, groupless user with keys only, root disabled, no identity.
        rendered = self.render()
        autoinstall = self.document(rendered)
        [user] = autoinstall["user-data"]["users"]
        self.assertEqual(set(user), {"name", "lock_passwd", "shell", "ssh_authorized_keys"})
        self.assertIs(user["lock_passwd"], True)
        self.assertIs(autoinstall["user-data"]["disable_root"], True)
        self.assertNotIn("identity", autoinstall)
        for grant in ("wheel", "sudo", "admin", "usermod", "gpasswd", "groups", "chpasswd"):
            self.assertNotIn(grant, rendered.decode())

    def test_login_admin_adds_only_the_sudo_rule(self):
        plain = self.document(self.render())["user-data"]
        granted = self.document(self.render(login_admin=True))["user-data"]
        [user] = granted.pop("users")
        self.assertEqual(user.pop("sudo"), "ALL=(ALL) NOPASSWD:ALL")
        [plain_user] = plain.pop("users")
        self.assertEqual(user, plain_user)
        self.assertEqual(granted, plain)
        self.assertIs(granted["disable_root"], True)
        self.assertIs(user["lock_passwd"], True)

    def test_the_largest_login_values_fit_the_user_data_bound(self):
        wide = self.render(["\U0001f511" * iso_chain.MAX_KEY_LENGTH] * iso_chain.MAX_KEYS)
        self.assertLessEqual(len(wide), iso_chain.MAX_USER_DATA_BYTES)
        escaped = self.render(['"\\' * (iso_chain.MAX_KEY_LENGTH // 2)] * iso_chain.MAX_KEYS)
        self.assertLessEqual(len(escaped), iso_chain.MAX_USER_DATA_BYTES)

    def test_hostname_replaces_the_lpar_and_lifts_the_hyphen_rule(self):
        rendered = self.document(self.render(hostname="node.example.test", lpar="sys-r1-"))
        self.assertEqual(rendered["user-data"]["hostname"], "node.example.test")
        # cloud-init keeps only the first label unless it is told to prefer the FQDN.
        self.assertEqual(rendered["user-data"]["fqdn"], "node.example.test")
        self.assertIs(rendered["user-data"]["prefer_fqdn_over_hostname"], True)
        plain = self.document(self.render())["user-data"]
        self.assertEqual(plain["hostname"], "sys-r1")
        self.assertNotIn("fqdn", plain)
        self.assertNotIn("prefer_fqdn_over_hostname", plain)

    def test_refuses_an_lpar_ending_in_a_hyphen(self):
        with self.assertRaisesRegex(iso_chain.ValidationError, "lpar") as caught:
            self.render(lpar="sys-r1-")
        self.assertNotIn("sys-r1-", str(caught.exception))

    def test_refuses_root_as_the_login_user(self):
        data = ubuntu_manifest_data(ssh_authorized_keys=[KEY], login_user="root")
        with self.assertRaisesRegex(iso_chain.ValidationError, "manifest login_user"):
            iso_chain.load_manifest_bytes(json.dumps(data).encode())

    def test_rendering_is_deterministic_and_bound_to_login_values(self):
        self.assertEqual(self.render(), self.render())
        self.assertNotEqual(self.render(), self.render(["ssh-ed25519 AAAA other"]))

    def test_install_settings_only_change_the_allowed_autoinstall_fields(self):
        legacy = self.document(self.render())
        for timezone in ("UTC", "Etc/UTC", "America/New_York", "Europe/London", "Asia/Tokyo"):
            for locale in ("en_US.UTF-8", "en_GB.UTF-8"):
                for keyboard in ("us", "gb"):
                    with self.subTest(timezone=timezone, locale=locale, keyboard=keyboard):
                        settings = install_data(
                            "ubuntu", timezone=timezone, locale=locale, keyboard=keyboard
                        )
                        actual = self.document(self.render(install=settings))
                        expected = {
                            **legacy,
                            "timezone": timezone,
                            "locale": locale,
                            "keyboard": {"layout": keyboard, "variant": ""},
                            "late-commands": [
                                ubuntu_settings_step(timezone, locale),
                                *legacy["late-commands"],
                            ],
                        }
                        self.assertEqual(actual, expected)
                        self.assertNotIn("packages", actual)
                        self.assertNotIn("snaps", actual)

    def test_install_settings_step_precedes_the_completion_marker(self):
        legacy = self.document(self.render())["late-commands"]
        self.assertNotIn("sh", [part for command in legacy for part in command])
        install = install_data("ubuntu", timezone="Europe/London", locale="en_GB.UTF-8")
        commands = self.document(self.render(install=install))["late-commands"]
        self.assertEqual(commands[0], ubuntu_settings_step("Europe/London", "en_GB.UTF-8"))
        self.assertEqual(
            commands[-1][4:], ["grub-editenv", "/boot/grub/grubenv", "set", "iso_chain_installed=1"]
        )
        self.assertEqual(len(commands), len(legacy) + 1)
        self.assertEqual(iso_chain.UBUNTU_SETTINGS_SCRIPT, EXPECTED_UBUNTU_SETTINGS_SCRIPT)

    def test_install_defaults_are_explicit_and_legacy_bytes_stay_unchanged(self):
        rendered = self.render()
        self.assertEqual(
            hashlib.sha256(rendered).hexdigest(),
            # pragma: allowlist nextline secret — fixed digest of synthetic legacy user data.
            "faceb27c42e8b904b8a7d565dfab4d79dd96834512482c56c0909e544b5d50ff",
        )
        default = self.document(self.render(install=install_data("ubuntu")))
        self.assertEqual(default["timezone"], "Etc/UTC")
        self.assertEqual(default["locale"], "en_US.UTF-8")
        self.assertEqual(default["keyboard"], {"layout": "us", "variant": ""})

    def test_customized_user_data_size_bound_and_handoff_digest(self):
        data = ubuntu_manifest_data(
            login_user="core",
            ssh_authorized_keys=[KEY],
            install=install_data(
                "ubuntu", timezone="Europe/London", locale="en_GB.UTF-8", keyboard="gb"
            ),
        )
        manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        rendered = iso_chain._ubuntu_user_data(manifest)
        arguments = iso_chain._kernel_arguments(manifest, "0" * 64, "ubuntu")
        self.assertIn(f"iso_chain.profile_user_data_size={len(rendered)}", arguments)
        self.assertIn(
            f"iso_chain.profile_user_data_sha256={hashlib.sha256(rendered).hexdigest()}", arguments
        )
        with mock.patch.object(iso_chain, "MAX_USER_DATA_BYTES", len(rendered)):
            self.assertEqual(iso_chain._ubuntu_user_data(manifest), rendered)
        with (
            mock.patch.object(iso_chain, "MAX_USER_DATA_BYTES", len(rendered) - 1),
            self.assertRaisesRegex(iso_chain.ValidationError, "exceeds 1 MiB"),
        ):
            iso_chain._ubuntu_user_data(manifest)

    def operator_text(self, autoinstall):
        return "#cloud-config\n" + json.dumps({"autoinstall": autoinstall}) + "\n"

    def test_operator_user_data_injects_the_guard_first_and_the_marker_last(self):
        template = json.loads(iso_chain.UBUNTU_AUTOINSTALL.read_text())
        operator = {
            "version": 1,
            "identity": {"hostname": "operator-host", "username": "op", "password": "$6$x"},
            "early-commands": [["echo", "early"]],
            "late-commands": ["echo late", ["echo", "late é\tdone\n"]],
            "storage": {"layout": {"name": "lvm"}},
            "size": 10**20,
            "flag": True,
            "empty": None,
            "k" * 998: {"\t" * 498 + "k": 1},
            "deep": json.loads("[" * 63 + "]" * 63),
        }
        field = "profiles.ubuntu.operator_user_data"
        rendered = iso_chain._operator_user_data(self.operator_text(operator), field)
        autoinstall = self.document(rendered)
        self.assertEqual(
            autoinstall,
            {
                **operator,
                "early-commands": [template["early-commands"][0], ["echo", "early"]],
                "late-commands": [*operator["late-commands"], template["late-commands"][-1]],
            },
        )
        self.assertEqual(
            rendered,
            b"#cloud-config\n"
            + json.dumps(
                {"autoinstall": autoinstall}, ensure_ascii=False, indent=2, sort_keys=True
            ).encode()
            + b"\n",
        )
        self.assertEqual(
            iso_chain._operator_user_data(self.operator_text(operator), field), rendered
        )
        bare = self.document(iso_chain._operator_user_data(self.operator_text({}), field))
        self.assertEqual(
            bare,
            {
                "early-commands": template["early-commands"][:1],
                "late-commands": template["late-commands"][-1:],
            },
        )

    def test_operator_user_data_grammar_refusals_share_one_reason(self):
        canary = "PRIVATE_OPERATOR_CANARY"
        field = "profiles.ubuntu.operator_user_data"
        refused = [
            json.dumps({"autoinstall": {"x": canary}}) + "\n",
            "#cloud-config\r\n{}\n",
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}"}}}} {{}}\n',
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}", "x": 1}}}}\n',
            '#cloud-config\n{"autoinstall": {}, "autoinstall": {}}\n',
            '#cloud-config\n{"autoinstall": {"x": NaN}}\n',
            '#cloud-config\n{"autoinstall": {"x": Infinity}}\n',
            '#cloud-config\n{"autoinstall": {"x": -Infinity}}\n',
            '#cloud-config\n{"autoinstall": {"x": 1.5}}\n',
            '#cloud-config\n{"autoinstall": {"x": 1.0}}\n',
            '#cloud-config\n{"autoinstall": {"x": 1e16}}\n',
            '#cloud-config\n{"autoinstall": {"x": 1E+2}}\n',
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}\\u0000"}}}}\n',
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}\\r"}}}}\n',
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}\\u0085"}}}}\n',
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}\\u2028"}}}}\n',
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}\\uffff"}}}}\n',
            f'#cloud-config\n{{"autoinstall": {{"x": "{canary}\\ud800"}}}}\n',
            f'#cloud-config\n{{"autoinstall": {{"{canary}\\u001b": 1}}}}\n',
            f'#cloud-config\n[{{"autoinstall": "{canary}"}}]\n',
            '#cloud-config\n"autoinstall"\n',
            '#cloud-config\n{"autoinstall": []}\n',
            '#cloud-config\n{"autoinstall": {}, "other": {}}\n',
            "#cloud-config\n{}\n",
            '#cloud-config\n{"autoinstall": {"early-commands": {"a": 1}}}\n',
            '#cloud-config\n{"autoinstall": {"late-commands": "echo"}}\n',
            '#cloud-config\n{"autoinstall": {"' + "k" * 999 + '": 1}}\n',
            '#cloud-config\n{"autoinstall": {"' + "\\n" * 500 + '": 1}}\n',
            '#cloud-config\n{"autoinstall": {"x": ' + "[" * 64 + "]" * 64 + "}}\n",
            '#cloud-config\n{"autoinstall": {"user-data": {"' + "k" * 1001 + '": 1}}}\n',
            '#cloud-config\n{"autoinstall": {"x": ' + "[" * 100000 + "]" * 100000 + "}}\n",
            "#cloud-config\n" + "[" * 100000 + "]" * 100000 + "\n",
        ]
        for text in refused:
            with (
                self.subTest(text=text[:60]),
                self.assertRaisesRegex(
                    iso_chain.ValidationError,
                    "^manifest profiles.<profile>.operator_user_data: must be #cloud-config and "
                    "one JSON object holding only an autoinstall object, integer numbers and "
                    "permitted characters, keys of at most 1,000 serialised characters and at most "
                    "64 nesting levels \\(ADR 0034\\)$",
                ) as caught,
            ):
                iso_chain._operator_user_data(text, field)
            self.assertNotIn(canary, str(caught.exception))

    def test_operator_user_data_size_is_bounded(self):
        field = "profiles.ubuntu.operator_user_data"
        text = self.operator_text({"x": "PRIVATE_OPERATOR_CANARY"})
        rendered = iso_chain._operator_user_data(text, field)
        with mock.patch.object(iso_chain, "MAX_USER_DATA_BYTES", len(rendered)):
            self.assertEqual(iso_chain._operator_user_data(text, field), rendered)
        with (
            mock.patch.object(iso_chain, "MAX_USER_DATA_BYTES", len(rendered) - 1),
            self.assertRaisesRegex(iso_chain.ValidationError, "^composed user data exceeds 1 MiB$"),
        ):
            iso_chain._operator_user_data(text, field)

    def test_failure_poweroff_adds_one_fixed_error_commands_list_only_when_set(self):
        hook = iso_chain.FAILURE_UBUNTU_ERROR_COMMANDS
        default = self.render()
        self.assertNotIn(b"error-commands", default)
        self.assertEqual(
            self.document(self.render(failure_poweroff=True)),
            {**self.document(default), "error-commands": hook},
        )
        self.assertEqual([command[:2] for command in hook], [["sh", "-c"]])
        script = hook[0][2]
        self.assertIn("ISO_CHAIN: failed stage=installer", script)
        self.assertLess(script.index("ISO_CHAIN"), script.index("systemctl poweroff --force"))

    def test_overwrite_disk_drops_only_the_early_guards_zero_check(self):
        field = "profiles.ubuntu.operator_user_data"
        text = self.operator_text({"version": 1, "early-commands": [["echo", "early"]]})
        operator = dict(ubuntu_profile(), operator_user_data=text)
        pairs = (
            (self.render(), self.render(overwrite_disk=True)),
            (
                iso_chain._operator_user_data(text, field),
                iso_chain._operator_user_data(text, field, overwrite_disk=True),
            ),
        )
        data = ubuntu_manifest_data(profiles={"ubuntu": operator}, overwrite_disk=True)
        manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.assertEqual(iso_chain._profile_user_data(manifest, "ubuntu"), pairs[1][1])
        for plain, opted in pairs:
            plain, opted = self.document(plain), self.document(opted)
            script = plain["early-commands"][0][2]
            expected = without_zero_check(script, "autoinstall-disk")
            self.assertEqual(opted["early-commands"][0], ["sh", "-c", expected])
            self.assertEqual(
                {**opted, "early-commands": opted["early-commands"][1:]},
                {**plain, "early-commands": plain["early-commands"][1:]},
            )
            self.assertEqual(run_guard(self, script, NONZERO_DISK)[0], 1)
            self.assertEqual(run_guard(self, expected, NONZERO_DISK), (0, ""))

    def test_failure_poweroff_adds_error_commands_to_operator_user_data(self):
        field = "profiles.ubuntu.operator_user_data"
        text = self.operator_text({"version": 1, "late-commands": [["echo", "late"]]})
        default = iso_chain._operator_user_data(text, field)
        self.assertEqual(
            iso_chain._operator_user_data(text, field, failure_poweroff=False), default
        )
        self.assertNotIn(b"error-commands", default)
        armed = iso_chain._operator_user_data(text, field, failure_poweroff=True)
        self.assertEqual(
            self.document(armed),
            {**self.document(default), "error-commands": iso_chain.FAILURE_UBUNTU_ERROR_COMMANDS},
        )

    def test_failure_poweroff_reaches_profile_and_validate_config_composition(self):
        text = self.operator_text({"version": 1})
        profile = dict(ubuntu_profile(), operator_user_data=text)
        data = ubuntu_manifest_data(profiles={"ubuntu": profile}, failure_poweroff=True)
        manifest, _, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.assertIn(b"error-commands", iso_chain._profile_user_data(manifest, "ubuntu"))
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "manifest.json"
        path.write_text(json.dumps(data))
        args = SimpleNamespace(config=str(path), target=None, base_config=None)
        with mock.patch.object(
            iso_chain, "_operator_user_data", wraps=iso_chain._operator_user_data
        ) as compose:
            iso_chain.validate_configuration(args)
        self.assertTrue(compose.call_args.kwargs["failure_poweroff"])


class ContainerBuildTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps(manifest_data()))
        self.kernel = self.root / "vmlinuz"
        self.kernel.write_bytes(b"kernel")
        self.initramfs = self.root / "initramfs.img"
        self.initramfs.write_bytes(b"initramfs")
        self.output = self.root / "launcher.iso"
        self.profiles = self.root / "prepared"
        self.profiles.mkdir()

    def args(self, **changes):
        values = {
            "config": self.manifest,
            "kernel": self.kernel,
            "initramfs": self.initramfs,
            "output": self.output,
            "profiles": self.profiles,
            "grub_modules": None,
            "engine": None,
            "image": iso_chain.CONTAINER_IMAGE,
            "target": None,
            "base_config": None,
            "publish_dir": None,
            "publish_url": None,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def mounts(self, command):
        return [command[index + 1] for index, token in enumerate(command) if token == "--mount"]

    def inner(self, command):
        return command[command.index(iso_chain.CONTAINER_PYTHON) :]

    def test_composes_one_mount_per_directory_and_keeps_the_output_writable(self):
        command = iso_chain.container_build_command(self.args(), "docker")
        repository = iso_chain.REPOSITORY_ROOT
        self.assertEqual(
            self.mounts(command),
            [
                f"type=bind,source={repository},target={repository},readonly",
                f"type=bind,source={self.root},target={self.root}",
                f"type=bind,source={self.profiles},target={self.profiles},readonly",
            ],
        )
        self.assertEqual(
            self.inner(command),
            [
                iso_chain.CONTAINER_PYTHON,
                str(repository / "scripts/iso_chain.py"),
                "build",
                "--grub-modules",
                iso_chain.CONTAINER_MODULE_DIRECTORY,
                "--kernel",
                str(self.kernel),
                "--initramfs",
                str(self.initramfs),
                "--profiles",
                str(self.profiles),
                "--config",
                str(self.manifest),
                "--output",
                str(self.output),
            ],
        )

    def publish_args(self, request, **changes):
        requests = self.root / "requests"
        requests.mkdir(exist_ok=True)
        target = requests / f"target-{len(list(requests.iterdir()))}.json"
        target.write_text(json.dumps(request))
        base = self.root / "base.json"
        base.write_text(json.dumps(base_manifest()))
        publish = self.root / "publish"
        publish.mkdir(exist_ok=True)
        values = {
            "config": None,
            "output": None,
            "target": target,
            "base_config": base,
            "publish_dir": publish,
            "publish_url": "https://media.example",
        }
        return self.args(**{**values, **changes})

    def test_refuses_unrenderable_login_values_before_engine(self):
        login = {"ssh_authorized_keys": [KEY], "login_user": "core"}
        ubuntu = self.publish_args(target_request(profile="ubuntu-26.04.1", **login))
        self.assertEqual(iso_chain.container_build_command(ubuntu, "docker")[0], "docker")
        dashed_lpar = self.publish_args(
            target_request(profile="ubuntu-26.04.1", lpar="sys-r1-", **login)
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "lpar"):
            iso_chain.container_build_command(dashed_lpar, "docker")
        rocky = self.publish_args(target_request(**login))
        self.assertEqual(iso_chain.container_build_command(rocky, "docker")[0], "docker")
        dashed = self.publish_args(
            target_request(ssh_authorized_keys=["-oProxyCommand=x"], login_user="core")
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "must not start with -"):
            iso_chain.container_build_command(dashed, "docker")

    def test_forwards_target_and_publish_inputs(self):
        args = self.publish_args(target_request())
        command = iso_chain.container_build_command(args, "docker")
        mounts = self.mounts(command)
        requests = args.target.parent
        self.assertIn(f"type=bind,source={requests},target={requests},readonly", mounts)
        self.assertIn(f"type=bind,source={args.publish_dir},target={args.publish_dir}", mounts)
        inner = self.inner(command)
        self.assertEqual(
            inner[inner.index("--target") :],
            [
                "--target",
                str(args.target),
                "--base-config",
                str(args.base_config),
                "--publish-dir",
                str(args.publish_dir),
                "--publish-url",
                "https://media.example",
            ],
        )
        self.assertNotIn("--output", inner)
        self.assertNotIn("--config", inner)

    def test_rejects_target_and_publish_inputs_before_engine(self):
        unbound = target_request()
        del unbound["operation_binding"]
        cases = (
            (self.publish_args(target_request(mac="opaque-mac")), "network.mac"),
            (self.publish_args(unbound), "operation_binding"),
            (self.publish_args(target_request(), publish_url="ftp://opaque-host"), "publish_url"),
            (
                self.publish_args(target_request(), publish_dir=iso_chain.REPOSITORY_ROOT),
                "must not be the repository root",
            ),
            (self.args(output=None), "--output"),
        )
        for args, message in cases:
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(iso_chain.ValidationError, message) as caught,
            ):
                iso_chain.container_build_command(args, "docker")
            self.assertNotIn("opaque", str(caught.exception))

    def test_accepts_plain_http_publish_url_on_any_host(self):
        args = self.publish_args(target_request(), publish_url="http://media.example/iso")
        command = iso_chain.container_build_command(args, "docker")
        self.assertIn("http://media.example/iso", command)

    def test_binds_a_supplied_module_directory_read_only(self):
        modules = self.root / "modules"
        modules.mkdir()
        (modules / "modinfo.sh").write_text("grub_modinfo_target_cpu=powerpc\n")
        command = iso_chain.container_build_command(self.args(grub_modules=modules), "docker")
        self.assertIn(f"type=bind,source={modules},target={modules},readonly", self.mounts(command))
        self.assertEqual(self.inner(command)[4], str(modules))

    def test_refuses_paths_it_cannot_mount(self):
        comma = self.root / "comma,dir"
        comma.mkdir()
        kernel = comma / "vmlinuz"
        kernel.write_bytes(b"kernel")
        cases = (
            (self.args(kernel=kernel), "cannot contain a comma"),
            (self.args(output=Path("/launcher.iso")), "filesystem root"),
            (self.args(kernel=self.root / "missing"), "kernel: unavailable"),
            (
                self.args(output=iso_chain.REPOSITORY_ROOT / "launcher.iso"),
                "must not be the repository root",
            ),
        )
        for args, message in cases:
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                iso_chain.container_build_command(args, "docker")
        self.output.write_bytes(b"iso")
        with self.assertRaisesRegex(iso_chain.ValidationError, "already exists"):
            iso_chain.container_build_command(self.args(), "docker")

    def test_refuses_an_unavailable_engine_before_running_anything(self):
        with (
            mock.patch("scripts.iso_chain.shutil.which", return_value=None),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            mock.patch("scripts.iso_chain.os.execvp") as execute,
            self.assertRaisesRegex(iso_chain.ValidationError, "install podman or docker"),
        ):
            iso_chain.container_build(self.args())
        run.assert_not_called()
        execute.assert_not_called()

    def test_reports_an_unavailable_image_with_the_engine_diagnostic(self):
        stderr = b"warning: something\nCannot connect to the Docker daemon at unix:///sock\n"
        with (
            mock.patch("scripts.iso_chain.shutil.which", return_value="/usr/bin/docker"),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            mock.patch("scripts.iso_chain.os.execvp") as execute,
            self.assertRaisesRegex(
                iso_chain.ValidationError, "Cannot connect to the Docker daemon"
            ),
        ):
            run.return_value = subprocess.CompletedProcess([], 1, b"", stderr)
            iso_chain.container_build(self.args())
        run.assert_called_once_with(
            ["/usr/bin/docker", "image", "inspect", iso_chain.CONTAINER_IMAGE],
            check=False,
            capture_output=True,
        )
        execute.assert_not_called()

    def test_mounts_an_output_directory_inside_the_repository_separately(self):
        nested = iso_chain.REPOSITORY_ROOT / "docs"
        command = iso_chain.container_build_command(
            self.args(output=nested / "launcher.iso"), "docker"
        )
        repository = iso_chain.REPOSITORY_ROOT
        self.assertEqual(
            self.mounts(command),
            [
                f"type=bind,source={repository},target={repository},readonly",
                f"type=bind,source={self.root},target={self.root},readonly",
                f"type=bind,source={nested},target={nested}",
                f"type=bind,source={self.profiles},target={self.profiles},readonly",
            ],
        )

    def test_prefers_podman_and_falls_back_to_docker(self):
        def both(name):
            return f"/opt/bin/{name}" if name in iso_chain.CONTAINER_ENGINES else None

        def docker_only(name):
            return "/usr/local/bin/docker" if name == "docker" else None

        with mock.patch("scripts.iso_chain.shutil.which", side_effect=both):
            self.assertEqual(iso_chain._container_engine(None), "/opt/bin/podman")
        with mock.patch("scripts.iso_chain.shutil.which", side_effect=docker_only):
            self.assertEqual(iso_chain._container_engine(None), "/usr/local/bin/docker")

    def test_honours_an_explicit_engine_and_names_a_missing_one(self):
        def podman_only(name):
            return "/usr/bin/podman" if name == "podman" else None

        with mock.patch("scripts.iso_chain.shutil.which", side_effect=podman_only):
            self.assertEqual(iso_chain._container_engine("podman"), "/usr/bin/podman")
            with self.assertRaisesRegex(iso_chain.ValidationError, "unavailable: docker"):
                iso_chain._container_engine("docker")
        with (
            mock.patch("scripts.iso_chain.shutil.which", return_value=None),
            self.assertRaisesRegex(iso_chain.ValidationError, "install podman or docker"),
        ):
            iso_chain._container_engine(None)

    def test_executes_the_detected_engine_with_the_composed_argv(self):
        with (
            mock.patch("scripts.iso_chain.shutil.which", return_value="/usr/bin/podman"),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            mock.patch("scripts.iso_chain.os.execvp") as execute,
        ):
            run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
            args = self.args(image="other:1")
            expected = iso_chain.container_build_command(args, "/usr/bin/podman")
            iso_chain.container_build(args)
        self.assertEqual(execute.call_args.args[0], "/usr/bin/podman")
        self.assertEqual(execute.call_args.args[1], expected)
        run.assert_called_once_with(
            ["/usr/bin/podman", "image", "inspect", "other:1"],
            check=False,
            capture_output=True,
        )

    def test_block_mount(self):
        request = target_request(login_user="example_user", ssh_authorized_keys=[KEY])
        del request["profile"]
        request.update(
            format="iso-chain-target-v2", preset={"id": "rocky-9.8-minimal", "revision": 1}
        )
        args = self.publish_args(request)
        private = self.root / "blocks"
        private.mkdir()
        block = private / "block.json"
        block.write_text('{"format":"iso-chain-block-v1"}')
        args.block_config = block
        command = iso_chain.container_build_command(args, "docker")
        self.assertIn(f"type=bind,source={private},target={private},readonly", self.mounts(command))
        index = command.index("--block-config")
        self.assertEqual(command[index + 1], str(block))
        with self.assertRaises(iso_chain.ValidationError):
            iso_chain.container_build_command(self.args(block_config=block), "docker")
        args.target.write_text(json.dumps(target_request()))
        with self.assertRaises(iso_chain.ValidationError):
            iso_chain.container_build_command(args, "docker")


class SmokeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.manifest = iso_chain.load_manifest_bytes(json.dumps(manifest_data()).encode())[0]

    def command(self, state="matched"):
        return iso_chain.qemu_command(
            Path("/tmp/test.iso"),
            Path("/tmp/a,b.qcow2"),
            self.manifest,
            self.root / "capture",
            state,
        )

    def test_exact_adapter_and_capture_topology(self):
        for state, macs in (
            ("matched", ["52:54:00:12:34:56"]),
            ("missing", ["52:54:00:12:34:57"]),
            ("duplicate", ["52:54:00:12:34:56"] * 2),
        ):
            with self.subTest(state=state):
                command = self.command(state)
                self.assertEqual(command[command.index("-nic") + 1], "none")
                self.assertEqual(command[command.index("-cpu") + 1], "power9")
                self.assertEqual(command[command.index("-m") + 1], "4096M")
                self.assertIn("pseries,accel=tcg", command)
                self.assertIn("-snapshot", command)
                self.assertIn("file=/tmp/a,,b.qcow2,format=qcow2,if=virtio", command)
                self.assertEqual(command.count("-netdev"), len(macs))
                self.assertEqual(command.count("-object"), len(macs))
                for index, mac in enumerate(macs):
                    self.assertIn(f"virtio-net-pci,netdev=net{index},mac={mac}", command)
                    self.assertIn(f"user,id=net{index},ipv6=off", command)
                    self.assertIn(
                        f"filter-dump,id=dump{index},netdev=net{index},"
                        f"file={self.root}/capture-net{index}.pcap",
                        command,
                    )

    def test_rejects_unknown_adapter_state(self):
        with self.assertRaisesRegex(iso_chain.ValidationError, "adapter state"):
            self.command("arbitrary")

    def test_accepts_bounded_explicit_memory(self):
        command = iso_chain.qemu_command(
            Path("/tmp/test.iso"),
            Path("/tmp/disk.qcow2"),
            self.manifest,
            self.root / "capture",
            "matched",
            8192,
        )
        self.assertEqual(command[command.index("-m") + 1], "8192M")
        for memory in (1023, 65537, True):
            with self.subTest(memory=memory), self.assertRaises(iso_chain.ValidationError):
                iso_chain.qemu_command(
                    Path("/tmp/test.iso"),
                    Path("/tmp/disk.qcow2"),
                    self.manifest,
                    self.root / f"capture-{memory}",
                    "matched",
                    memory,
                )

    def test_rejects_each_existing_capture_without_overwriting(self):
        for index in (0, 1):
            path = self.root / f"capture-net{index}.pcap"
            path.write_bytes(b"retain")
            with self.assertRaisesRegex(iso_chain.ValidationError, "capture"):
                self.command("duplicate")
            self.assertEqual(path.read_bytes(), b"retain")
            path.unlink()

    def test_rejects_dangling_capture_symlink(self):
        (self.root / "capture-net0.pcap").symlink_to(self.root / "missing")
        with self.assertRaisesRegex(iso_chain.ValidationError, "capture"):
            self.command()


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.iso = self.root / "launcher.iso"
        self.iso.write_bytes(b"iso")
        self.config = self.root / "manifest.json"
        _, canonical, _ = iso_chain.load_manifest_bytes(json.dumps(manifest_data()).encode())
        self.config.write_bytes(canonical)
        self.output = self.root / "install"
        self.manifest = iso_chain.load_manifest(self.config)[0]

    def args(self, **changes):
        values = {
            "iso": self.iso,
            "config": self.config,
            "output": self.output,
            "disk_size_gib": 20,
            "memory_mib": 4096,
            "install_timeout_seconds": 7200,
            "boot_timeout_seconds": 600,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def test_install_fedora_rejects_a_selected_ubuntu_profile(self):
        _, canonical, _ = iso_chain.load_manifest_bytes(json.dumps(ubuntu_manifest_data()).encode())
        self.config.write_bytes(canonical)
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(
                iso_chain.ValidationError, "install-fedora requires a selected Fedora profile"
            ),
        ):
            iso_chain.install_fedora(self.args())
        run.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_reference_kickstart_has_bounded_power_storage_and_boot_proof(self):
        path = Path("assets/kickstart/fedora-44-power9.ks")
        content = path.read_text()
        for expected in (
            "text",
            "rootpw --lock",
            "firstboot --disable",
            "ignoredisk --only-use=vda",
            "clearpart --all --initlabel --drives=vda",
            "@^server-product-environment",
            "%post --erroronfail",
            "/var/lib/iso-chain/install-complete",
            "installed-boot: passed boot_id=",
            "systemctl mask serial-getty@hvc0.service",
            "systemctl enable iso-chain-installed.service",
            "StandardOutput=journal+console",
            "StandardError=journal+console",
            "poweroff",
        ):
            self.assertIn(expected, content)
        for forbidden in ("http://", "https://", "ssh-rsa", "password=", ">/dev/hvc0"):
            self.assertNotIn(forbidden, content)

    def test_fixed_fedora_fixtures_carry_no_failure_hook(self):
        for name in ("power9", "powervm"):
            text = Path(f"assets/kickstart/fedora-44-{name}.ks").read_text()
            self.assertNotIn("%onerror", text)

    def test_powervm_kickstart_differs_from_the_reference_only_in_its_disk(self):
        reference = Path("assets/kickstart/fedora-44-power9.ks").read_text()
        powervm = Path("assets/kickstart/fedora-44-powervm.ks").read_text()
        self.assertNotIn("vda", powervm)
        self.assertIn("ignoredisk --only-use=sda", powervm)
        self.assertIn("clearpart --all --initlabel --drives=sda", powervm)
        self.assertEqual(powervm.replace("sda", "vda"), reference)
        self.assertLessEqual(len(powervm.encode()), iso_chain.MAX_KICKSTART_BYTES)

    def test_install_and_boot_commands_have_fixed_distinct_topology(self):
        install, boot = iso_chain.install_qemu_commands(
            self.iso,
            self.root / "disk.qcow2",
            self.manifest,
            self.root / "capture.pipe",
            4096,
        )
        for command in (install, boot):
            self.assertIn("pseries,accel=tcg", command)
            self.assertEqual(command[command.index("-cpu") + 1], "power9")
            self.assertIn("-nographic", command)
            self.assertNotIn("-display", command)
            self.assertNotIn("-serial", command)
            self.assertNotIn("-snapshot", command)
            self.assertEqual(command[command.index("-monitor") + 1], "none")
            self.assertNotIn("-qmp", command)
        self.assertIn("media=cdrom", " ".join(install))
        self.assertIn("filter-dump", " ".join(install))
        self.assertNotIn("media=cdrom", " ".join(boot))
        self.assertNotIn("filter-dump", " ".join(boot))
        self.assertEqual(boot[boot.index("-nic") + 1], "none")
        self.assertIn("strict=on", boot)
        self.assertIn("virtio-blk-pci,drive=installed,bootindex=1,addr=0x3", boot)

    def test_boot_marker_requires_exactly_one_canonical_uuid(self):
        marker = f"installed-boot: passed boot_id={SECOND_ID}\n".encode()
        self.assertEqual(iso_chain._installed_boot_id(marker), SECOND_ID)
        prefixed = b"[   92.123456] iso-chain-installed[1274]: " + marker
        try:
            prefixed_id = iso_chain._installed_boot_id(prefixed)
        except iso_chain.ValidationError as error:
            self.fail(f"systemd-prefixed marker was rejected: {error}")
        self.assertEqual(prefixed_id, SECOND_ID)
        for content in (b"", marker + marker, b"installed-boot: passed boot_id=bad\n"):
            with self.subTest(content=content), self.assertRaises(iso_chain.ValidationError):
                iso_chain._installed_boot_id(content)

    def test_bounded_stream_never_writes_past_limit(self):
        destination = self.root / "bounded"
        with self.assertRaisesRegex(iso_chain.ValidationError, "limit"):
            iso_chain._copy_bounded_stream(io.BytesIO(b"abcdef"), destination, 5, "capture")
        self.assertEqual(destination.read_bytes(), b"abcde")

    def test_bounded_stream_copies_immediately_available_buffered_bytes(self):
        class BufferedPipe:
            def __init__(self):
                self.chunks = [b"guest diagnostic\n", b""]

            def read(self, _size):
                return b""

            def read1(self, _size):
                return self.chunks.pop(0)

        destination = self.root / "incremental"
        iso_chain._copy_bounded_stream(BufferedPipe(), destination, 64, "console")
        self.assertEqual(destination.read_bytes(), b"guest diagnostic\n")

    def test_bounded_stream_flushes_each_available_block_before_eof(self):
        class LiveBufferedPipe:
            def __init__(self):
                self.first = True
                self.blocked = threading.Event()
                self.release = threading.Event()

            def read(self, _size):
                return b""

            def read1(self, _size):
                if self.first:
                    self.first = False
                    return b"guest diagnostic\n"
                self.blocked.set()
                self.release.wait(1)
                return b""

        source = LiveBufferedPipe()
        destination = self.root / "live-incremental"
        errors = []

        def copy():
            try:
                iso_chain._copy_bounded_stream(source, destination, 64, "console")
            except (OSError, iso_chain.ValidationError, IndexError) as error:
                errors.append(error)

        thread = threading.Thread(target=copy)
        thread.start()
        try:
            self.assertTrue(source.blocked.wait(1), "reader did not consume the first block")
            self.assertEqual(destination.read_bytes(), b"guest diagnostic\n")
        finally:
            source.release.set()
            thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])

    def test_qemu_phase_rejects_timeout_nonzero_and_console_overflow(self):
        timeout_process = mock.MagicMock()
        timeout_process.stdout = io.BytesIO(b"")
        timeout_process.wait.side_effect = [
            subprocess.TimeoutExpired(["qemu"], 1),
            0,
        ]
        nonzero_process = mock.MagicMock()
        nonzero_process.stdout = io.BytesIO(b"")
        nonzero_process.wait.return_value = 2
        overflow_process = mock.MagicMock()
        overflow_process.stdout = io.BytesIO(b"overflow")
        overflow_process.wait.return_value = 0
        cases = (
            (timeout_process, "timed out", iso_chain.MAX_LOG_BYTES),
            (nonzero_process, "phase failed", iso_chain.MAX_LOG_BYTES),
            (overflow_process, "byte limit", 4),
        )
        for index, (process, reason, log_limit) in enumerate(cases):
            with (
                self.subTest(reason=reason),
                mock.patch("scripts.iso_chain.subprocess.Popen", return_value=process),
                mock.patch.object(iso_chain, "MAX_LOG_BYTES", log_limit),
                self.assertRaisesRegex(iso_chain.ValidationError, reason),
            ):
                iso_chain._run_qemu_phase(["qemu"], self.root / f"phase-{index}.log", 1)

    def test_qemu_phase_copies_fifo_capture_and_enforces_its_ceiling(self):
        fifo = self.root / "capture.pipe"
        capture = self.root / "capture.pcap"
        log = self.root / "console.log"
        program = (
            "import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(b'pcap'); print('console')"
        )
        self.assertEqual(
            iso_chain._run_qemu_phase(
                [sys.executable, "-c", program, str(fifo)], log, 10, fifo, capture
            ),
            0,
        )
        self.assertEqual(capture.read_bytes(), b"pcap")
        self.assertEqual(log.read_text(), "console\n")
        self.assertFalse(fifo.exists())

        overflow_fifo = self.root / "overflow.pipe"
        overflow_capture = self.root / "overflow.pcap"
        overflow_log = self.root / "overflow.log"
        with (
            mock.patch.object(iso_chain, "MAX_INSTALL_CAPTURE_BYTES", 3),
            self.assertRaisesRegex(iso_chain.ValidationError, "byte limit"),
        ):
            iso_chain._run_qemu_phase(
                [sys.executable, "-c", program, str(overflow_fifo)],
                overflow_log,
                10,
                overflow_fifo,
                overflow_capture,
            )
        self.assertEqual(overflow_capture.read_bytes(), b"pca")
        self.assertFalse(overflow_fifo.exists())

    def fake_disk(self, command, **kwargs):
        self.assertEqual(command[:4], ["qemu-img", "create", "-f", "qcow2"])
        Path(command[4]).write_bytes(b"fresh")
        return subprocess.CompletedProcess(command, 0)

    def fake_phase(self, command, log, timeout, capture_fifo=None, capture=None):
        disk = next(
            Path(value.split(",", 1)[0].split("=", 1)[1])
            for value in command
            if value.startswith("file=") and "format=qcow2" in value
        )
        if capture is not None:
            capture.write_bytes(b"pcap")
            log.write_text("install complete\n")
            disk.write_bytes(b"installed")
        else:
            log.write_text(f"installed-boot: passed boot_id={SECOND_ID}\n")
        return 0

    def test_terminating_signals_raise_once_and_keep_an_ignore(self):
        names = (signal.SIGHUP, signal.SIGTERM)
        for name in names:
            self.addCleanup(signal.signal, name, signal.signal(name, signal.SIG_DFL))
        with iso_chain._terminating_signals():
            with self.assertRaises(iso_chain.Terminated) as raised:
                signal.raise_signal(signal.SIGHUP)
            self.assertEqual(raised.exception.signum, signal.SIGHUP)
            self.assertEqual([signal.getsignal(name) for name in names], [signal.SIG_IGN] * 2)
        self.assertEqual([signal.getsignal(name) for name in names], [signal.SIG_DFL] * 2)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        with iso_chain._terminating_signals():
            self.assertIs(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)
            self.assertIs(signal.getsignal(signal.SIGTERM), iso_chain._raise_terminated)
        self.assertIs(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)

    def test_main_translates_signals_only_for_install_commands(self):
        for name in (signal.SIGHUP, signal.SIGTERM):
            self.addCleanup(signal.signal, name, signal.signal(name, signal.SIG_DFL))
        paths = ["--iso", str(self.iso), "--config", str(self.config), "--output", "out"]
        seen = []

        def record(*_):
            seen.append(signal.getsignal(signal.SIGTERM))
            return "ok"

        for command, function, arguments, translated in (
            ("install-fedora", "install_fedora", paths, True),
            ("install-rocky", "install_rocky", paths, True),
            ("install-ubuntu", "install_ubuntu", paths, True),
            ("verify-pcap", "verify_pcap", [str(self.iso)], False),
        ):
            seen.clear()
            with (
                self.subTest(command=command),
                mock.patch.object(iso_chain, function, side_effect=record),
                mock.patch.object(sys, "argv", ["iso_chain", command, *arguments]),
                mock.patch("sys.stdout"),
            ):
                self.assertEqual(iso_chain.main(), 0)
                self.assertEqual(seen == [iso_chain._raise_terminated], translated)

    def test_signal_after_publication_keeps_the_published_result(self):
        publish = iso_chain._publish_directory

        def publish_then_signal(source, destination):
            publish(source, destination)
            raise iso_chain.Terminated(signal.SIGTERM)

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=self.fake_phase),
            mock.patch("scripts.iso_chain._publish_directory", side_effect=publish_then_signal),
            self.assertRaises(iso_chain.Terminated),
        ):
            iso_chain.install_fedora(self.args())
        self.assertTrue((self.output / "result.json").is_file())
        self.assertEqual(list(self.root.glob(".iso-chain-install-*")), [])

    def test_signalled_install_stops_children_and_removes_staging(self):
        tools, pids = self.root / "tools", self.root / "pids"
        tools.mkdir()
        pids.mkdir()
        for name in ("qemu-img", "qemu-system-ppc64"):
            (tools / name).write_text(
                FAKE_INSTALL_TOOL.format(python=Path(sys.executable).resolve())
            )
            (tools / name).chmod(0o755)
        for hang, signum, report in (
            ("qemu-system-ppc64", signal.SIGTERM, ()),
            ("qemu-system-ppc64", signal.SIGHUP, ()),
            ("qemu-img", signal.SIGTERM, ()),
            ("qemu-system-ppc64", signal.SIGTERM, ("--json",)),
        ):
            with self.subTest(hang=hang, signum=signum, report=report):
                pid_file = pids / hang
                pid_file.unlink(missing_ok=True)
                environment = dict(
                    os.environ,
                    PATH=f"{tools}{os.pathsep}{os.environ['PATH']}",
                    FAKE_HANG=hang,
                    FAKE_PIDS=str(pids),
                )
                cli = subprocess.Popen(
                    [
                        sys.executable,
                        "-c",
                        INTERRUPTIBLE_CLI,
                        "install-fedora",
                        "--iso",
                        str(self.iso),
                        "--config",
                        str(self.config),
                        "--output",
                        str(self.output),
                        "--disk-size-gib",
                        "20",
                        "--memory-mib",
                        "4096",
                        "--install-timeout-seconds",
                        "60",
                        "--boot-timeout-seconds",
                        "60",
                        *report,
                    ],
                    cwd=REPOSITORY,
                    env=environment,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                self.addCleanup(cli.communicate)
                self.addCleanup(cli.kill)
                deadline = time.monotonic() + 30
                while not pid_file.exists() and time.monotonic() < deadline:
                    if cli.poll() is not None:
                        self.fail(f"install exited early: {cli.communicate()[1]}")
                    time.sleep(0.05)
                child = int(pid_file.read_text())
                os.kill(cli.pid, signum)
                stdout, stderr = cli.communicate(timeout=60)
                self.assertEqual(cli.returncode, 128 + signum)
                self.assertEqual(stdout, "")
                self.assertIn(f"error: interrupted by {signal.Signals(signum).name}", stderr)
                self.assertEqual(list(self.root.glob(".iso-chain-install-*")), [])
                self.assertFalse(self.output.exists())
                with self.assertRaises(ProcessLookupError):
                    os.kill(child, 0)
                    os.kill(child, signal.SIGKILL)

    def test_successful_install_publishes_fresh_disk_logs_capture_and_result(self):
        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=self.fake_phase),
        ):
            iso_chain.install_fedora(self.args())

        self.assertEqual(
            sorted(path.name for path in self.output.iterdir()),
            [
                "boot-console.log",
                "disk.qcow2",
                "install-console.log",
                "install.pcap",
                "result.json",
            ],
        )
        result = json.loads((self.output / "result.json").read_bytes())
        self.assertEqual(result["disk_size_gib"], 20)
        self.assertNotEqual(result["disk_sha256_before"], result["disk_sha256_after"])

    def test_install_rejects_unsafe_storage_process_and_result_states(self):
        self.output.mkdir()
        with self.assertRaisesRegex(iso_chain.ValidationError, "exists"):
            iso_chain.install_fedora(self.args())
        self.output.rmdir()
        for size in (7, 257, True):
            with self.subTest(size=size), self.assertRaises(iso_chain.ValidationError):
                iso_chain.install_fedora(self.args(disk_size_gib=size))

        with (
            mock.patch("scripts.iso_chain.shutil.disk_usage") as usage,
            self.assertRaisesRegex(iso_chain.ValidationError, "capture capacity"),
        ):
            usage.return_value = SimpleNamespace(free=1)
            iso_chain.install_fedora(self.args())

        for failure in (
            subprocess.CalledProcessError(1, ["qemu-img"]),
            subprocess.TimeoutExpired(["qemu-img"], 60),
        ):
            with (
                self.subTest(failure=failure),
                mock.patch("scripts.iso_chain.subprocess.run", side_effect=failure),
                self.assertRaisesRegex(iso_chain.ValidationError, "disk creation"),
            ):
                iso_chain.install_fedora(self.args())
            self.assertFalse(self.output.exists())

    def test_install_rejects_unchanged_disk_and_missing_boot_marker(self):
        def create_disk(command, **kwargs):
            Path(command[4]).write_bytes(b"fresh")
            return subprocess.CompletedProcess(command, 0)

        def unchanged_phase(command, log, timeout, capture_fifo=None, capture=None):
            if capture is not None:
                capture.write_bytes(b"pcap")
                log.write_text("install complete\n")
            else:
                log.write_text(f"installed-boot: passed boot_id={SECOND_ID}\n")
            return 0

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=create_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=unchanged_phase),
            self.assertRaisesRegex(iso_chain.ValidationError, "did not record"),
        ):
            iso_chain.install_fedora(self.args())
        self.assertFalse(self.output.exists())

        def missing_marker(command, log, timeout, capture_fifo=None, capture=None):
            if capture is not None:
                capture.write_bytes(b"pcap")
                log.write_text("install complete\n")
                disk = next(
                    Path(value.split(",", 1)[0].split("=", 1)[1])
                    for value in command
                    if value.startswith("file=") and "format=qcow2" in value
                )
                disk.write_bytes(b"installed")
            else:
                log.write_text("ordinary boot\n")
            return 0

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=create_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=missing_marker),
            self.assertRaisesRegex(iso_chain.ValidationError, "installed-boot"),
        ):
            iso_chain.install_fedora(self.args())
        self.assertFalse(self.output.exists())

    def rocky_config(self, **changes):
        data = rocky_manifest_data(
            **{"ssh_authorized_keys": [KEY], "login_user": "core", **changes}
        )
        _, canonical, _ = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.config.write_bytes(canonical)

    def test_install_rocky_requires_an_unattended_rocky_profile(self):
        self.rocky_config()
        keyless = self.root / "keyless.json"
        keyless.write_bytes(
            iso_chain.load_manifest_bytes(json.dumps(rocky_manifest_data()).encode())[1]
        )
        fedora = self.root / "fedora.json"
        fedora.write_bytes(iso_chain.load_manifest_bytes(json.dumps(manifest_data()).encode())[1])
        for config in (keyless, fedora):
            with (
                self.subTest(config=config.name),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                mock.patch("scripts.iso_chain._run_qemu_phase") as phase,
                self.assertRaisesRegex(iso_chain.ValidationError, "install-rocky requires"),
            ):
                iso_chain.install_rocky(self.args(config=config))
            run.assert_not_called()
            phase.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_unattended_install_refuses_overwrite_disk_media(self):
        text = "PRIVATE_OPERATOR_CANARY\n"
        fedora = dict(manifest_data()["profiles"]["fedora"], operator_kickstart=text)
        del fedora["kickstart"]
        cases = (
            (
                iso_chain.install_rocky,
                rocky_manifest_data(ssh_authorized_keys=[KEY], login_user="c"),
            ),
            (
                iso_chain.install_ubuntu,
                ubuntu_manifest_data(ssh_authorized_keys=[KEY], login_user="c"),
            ),
            (iso_chain.install_fedora, manifest_data(profiles={"fedora": fedora})),
        )
        for command, data in cases:
            config = self.root / f"{command.__name__}.json"
            config.write_bytes(
                iso_chain.load_manifest_bytes(json.dumps(dict(data, overwrite_disk=True)).encode())[
                    1
                ]
            )
            with (
                self.subTest(command=command.__name__),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                mock.patch("scripts.iso_chain._run_qemu_phase") as phase,
                self.assertRaisesRegex(iso_chain.ValidationError, "overwrite_disk.*ADR 0045"),
            ):
                command(self.args(config=config))
            run.assert_not_called()
            phase.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_install_rocky_reboots_into_the_disk_without_the_iso_with_a_captured_nic(self):
        self.rocky_config()
        calls = []

        def create_disk(command, **kwargs):
            Path(command[4]).write_bytes(b"fresh")
            return subprocess.CompletedProcess(command, 0)

        def phase(command, log, timeout, capture_fifo=None, capture=None, until=None):
            calls.append((command, timeout, until))
            capture.write_bytes(b"pcap")
            if until is None:
                log.write_text("reboot: Restarting system\n")
                disk = next(
                    Path(value.split(",", 1)[0].split("=", 1)[1])
                    for value in command
                    if value.startswith("file=") and "format=qcow2" in value
                )
                disk.write_bytes(b"installed")
            else:
                log.write_text("sys-r1 login: ")
            return 0

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=create_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=phase),
        ):
            iso_chain.install_rocky(self.args(boot_timeout_seconds=900))
        self.assertEqual([until for _, _, until in calls], [None, b"sys-r1 login:"])
        self.assertEqual([timeout for _, timeout, _ in calls], [7200, 900])
        for command, _, _ in calls:
            joined = " ".join(command)
            self.assertEqual(command[-1], "-no-reboot")
            self.assertEqual("media=cdrom" in joined, command == calls[0][0])
            self.assertIn("bootindex=1", joined)
            self.assertIn("mac=52:54:00:12:34:56", joined)
            self.assertIn("filter-dump", joined)
        self.assertEqual(
            sorted(path.name for path in self.output.iterdir()),
            [
                "boot-console.log",
                "boot.pcap",
                "disk.qcow2",
                "install-console.log",
                "install.pcap",
                "result.json",
            ],
        )
        result = json.loads((self.output / "result.json").read_bytes())
        self.assertEqual(result["boot_stop"], "login-prompt")
        self.assertNotIn("boot_exit_status", result)
        self.assertEqual(result["disk_sha256_after"], hashlib.sha256(b"installed").hexdigest())

    def test_install_rocky_rejects_an_install_that_left_the_disk_unchanged(self):
        self.rocky_config()

        def create_disk(command, **kwargs):
            Path(command[4]).write_bytes(b"fresh")
            return subprocess.CompletedProcess(command, 0)

        def phase(command, log, timeout, capture_fifo=None, capture=None, until=None):
            capture.write_bytes(b"pcap")
            log.write_text("console\n")
            return 0

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=create_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=phase) as run_phase,
            self.assertRaisesRegex(iso_chain.ValidationError, "did not record"),
        ):
            iso_chain.install_rocky(self.args())
        self.assertEqual(run_phase.call_count, 1)
        self.assertFalse(self.output.exists())

    def run_operator_install(self, command, data):
        self.config.write_bytes(iso_chain.load_manifest_bytes(json.dumps(data).encode())[1])
        untils = []

        def create_disk(argv, **kwargs):
            Path(argv[4]).write_bytes(b"fresh")
            return subprocess.CompletedProcess(argv, 0)

        def phase(argv, log, timeout, capture_fifo=None, capture=None, until=None):
            untils.append(until)
            capture.write_bytes(b"pcap")
            log.write_text("console\n")
            if until is None:
                disk = next(
                    Path(value.split(",", 1)[0].split("=", 1)[1])
                    for value in argv
                    if value.startswith("file=") and "format=qcow2" in value
                )
                disk.write_bytes(b"installed")
            return 0

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=create_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=phase),
        ):
            command(self.args())
        return untils, json.loads((self.output / "result.json").read_bytes())

    def test_operator_installs_stop_the_boot_phase_at_the_installed_disk_handoff(self):
        text = "#cloud-config\n" + json.dumps({"autoinstall": {"version": 1}}) + "\n"
        for command, data in (
            (
                iso_chain.install_fedora,
                manifest_data(
                    profiles={
                        "fedora": {
                            **{
                                k: v
                                for k, v in manifest_data()["profiles"]["fedora"].items()
                                if k != "kickstart"
                            },
                            "operator_kickstart": "reboot\n",
                        }
                    }
                ),
            ),
            (
                iso_chain.install_rocky,
                rocky_manifest_data(
                    profiles={"rocky": dict(rocky_profile(), operator_kickstart="reboot\n")}
                ),
            ),
            (
                iso_chain.install_ubuntu,
                ubuntu_manifest_data(
                    profiles={"ubuntu": dict(ubuntu_profile(), operator_user_data=text)}
                ),
            ),
        ):
            with self.subTest(command=command.__name__):
                untils, result = self.run_operator_install(command, data)
                self.assertEqual(
                    untils,
                    [
                        None,
                        b"Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded",
                    ],
                )
                self.assertEqual(result["boot_stop"], "disk-firmware-load")
                self.assertNotIn("boot_exit_status", result)
                self.assertTrue((self.output / "boot.pcap").is_file())
                shutil.rmtree(self.output)

    def test_install_ubuntu_requires_an_unattended_ubuntu_profile(self):
        keyless = self.root / "keyless.json"
        keyless.write_bytes(
            iso_chain.load_manifest_bytes(json.dumps(ubuntu_manifest_data()).encode())[1]
        )
        self.rocky_config()
        for config in (keyless, self.config):
            with (
                self.subTest(config=config.name),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                mock.patch("scripts.iso_chain._run_qemu_phase") as phase,
                self.assertRaisesRegex(iso_chain.ValidationError, "install-ubuntu requires"),
            ):
                iso_chain.install_ubuntu(self.args(config=config))
            run.assert_not_called()
            phase.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_install_ubuntu_reboots_into_the_disk_without_the_iso_with_a_captured_nic(self):
        data = ubuntu_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.config.write_bytes(iso_chain.load_manifest_bytes(json.dumps(data).encode())[1])
        calls = []

        def create_disk(command, **kwargs):
            Path(command[4]).write_bytes(b"fresh")
            return subprocess.CompletedProcess(command, 0)

        def phase(command, log, timeout, capture_fifo=None, capture=None, until=None):
            calls.append((command, until))
            capture.write_bytes(b"pcap")
            if until is None:
                disk = next(
                    Path(value.split(",", 1)[0].split("=", 1)[1])
                    for value in command
                    if value.startswith("file=") and "format=qcow2" in value
                )
                disk.write_bytes(b"installed")
            log.write_text("console\n")
            return 0

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=create_disk),
            mock.patch("scripts.iso_chain._run_qemu_phase", side_effect=phase),
        ):
            iso_chain.install_ubuntu(self.args())
        self.assertEqual([until for _, until in calls], [None, b"sys-r1 login:"])
        for command, _ in calls:
            self.assertEqual(command[-1], "-no-reboot")
            self.assertIn("bootindex=1", " ".join(command))
        result = json.loads((self.output / "result.json").read_bytes())
        self.assertEqual(result["boot_stop"], "login-prompt")
        self.assertEqual(result["disk_sha256_after"], hashlib.sha256(b"installed").hexdigest())

    def test_parser_exposes_the_ubuntu_install_contract(self):
        args = iso_chain.parser().parse_args(
            ["install-ubuntu", "--iso", "a.iso", "--config", "m.json", "--output", "out"]
        )
        self.assertEqual(
            (args.command, args.disk_size_gib, args.memory_mib), ("install-ubuntu", 20, 8192)
        )
        self.assertEqual((args.install_timeout_seconds, args.boot_timeout_seconds), (14400, 3600))

    def test_qemu_phase_stops_at_its_console_marker(self):
        waiting = "import sys,time; print('booting'); print('sys-r1 login: ', end='', flush=True); time.sleep(60)"
        log = self.root / "marker.log"
        started = time.monotonic()
        self.assertEqual(
            iso_chain._run_qemu_phase(
                [sys.executable, "-c", waiting], log, 30, until=b"sys-r1 login:"
            ),
            0,
        )
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(log.read_text(), "booting\nsys-r1 login: ")
        for program, reason in (
            ("print('booted')", "before its console marker"),
            ("import time; time.sleep(60)", "timed out"),
        ):
            with (
                self.subTest(reason=reason),
                self.assertRaisesRegex(iso_chain.ValidationError, reason),
            ):
                iso_chain._run_qemu_phase(
                    [sys.executable, "-c", program],
                    self.root / f"{len(reason)}.log",
                    2,
                    until=b"sys-r1 login:",
                )

    def test_parser_exposes_the_rocky_install_contract(self):
        args = iso_chain.parser().parse_args(
            ["install-rocky", "--iso", "a.iso", "--config", "m.json", "--output", "out"]
        )
        self.assertEqual(
            (args.disk_size_gib, args.memory_mib),
            (20, 8192),
        )
        self.assertEqual((args.install_timeout_seconds, args.boot_timeout_seconds), (14400, 3600))

    def test_parser_exposes_complete_install_contract(self):
        args = iso_chain.parser().parse_args(
            [
                "install-fedora",
                "--iso",
                str(self.iso),
                "--config",
                str(self.config),
                "--output",
                str(self.output),
                "--disk-size-gib",
                "32",
            ]
        )
        self.assertEqual(args.disk_size_gib, 32)
        self.assertEqual(args.memory_mib, 4096)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.manifest, _, self.digest = iso_chain.load_manifest_bytes(
            json.dumps(manifest_data()).encode()
        )
        self.log = self.root / "console.log"
        self.pcap = self.root / "capture.pcap"
        self.pcap.write_bytes(b"pcap header")

    def content(self, profile="fedora"):
        return "\n".join(
            (
                "ISO_CHAIN: GRUB optical handoff",
                "[    0.000000] Kernel command line: "
                + " ".join(iso_chain._kernel_arguments(self.manifest, self.digest, profile)),
                "ISO_CHAIN: configuration passed",
                "adapter-match: passed",
                "profile: passed",
                (
                    "memory: passed memtotal_mib=8000 memavailable_mib=6000 "
                    "run_available_bytes=8589934592"
                ),
                "disk: passed",
                "media: passed",
                "artifacts: passed",
                "kexec-load: passed",
                "kexec-exec: started",
                installer_command_line(self.manifest, self.digest),
            )
        )

    def verify(self, content, profile="fedora"):
        self.log.write_text(content)
        return iso_chain.verify_launcher_log(self.log, self.manifest, profile)

    def test_recomputes_the_digest_of_non_ascii_login_values(self):
        data = manifest_data(ssh_authorized_keys=[KEY + " \u043a\u043b\u044e\u0447"])
        data["login_user"] = "core"
        self.manifest, _, self.digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.verify(self.content())

    def test_verifiers_exist(self):
        self.assertTrue(callable(getattr(iso_chain, "verify_launcher_log", None)))
        self.assertTrue(callable(getattr(iso_chain, "verify_pcap", None)))

    def test_accepts_exact_default_and_explicit_allowed_manual_profile(self):
        expected = (
            "configuration: passed",
            "adapter-match: passed",
            "profile: passed",
            "memory: passed",
            "disk: passed",
            "media: passed",
            "artifacts: passed",
            "kexec-load: passed",
            "kexec-exec: started",
        )
        for profile in ("fedora", "rescue"):
            self.assertEqual(self.verify(self.content(profile), profile), expected)
        with self.assertRaises(iso_chain.ValidationError):
            self.verify(self.content("rescue"))
        with self.assertRaises(iso_chain.ValidationError):
            self.verify(self.content(), "unknown")

    def test_rejects_missing_or_misordered_disk_marker(self):
        missing = self.content().replace("disk: passed\n", "")
        with self.assertRaises(iso_chain.ValidationError):
            self.verify(missing)
        with self.assertRaises(iso_chain.ValidationError):
            self.verify(missing.replace("profile: passed", "disk: passed\nprofile: passed"))
        with self.assertRaisesRegex(iso_chain.ValidationError, "failure evidence"):
            self.verify(self.content().replace("disk: passed", "disk: failed"))

    def test_rejects_the_failure_marker_even_outside_the_launcher_window(self):
        good = self.content()
        marker = "ISO_CHAIN: failed stage=disk"
        for bad in (
            marker + "\n" + good,
            good.replace(
                "ISO_CHAIN: configuration passed", marker + "\nISO_CHAIN: configuration passed"
            ),
            good.replace("disk: passed", marker),
            good + "\n[  OK  ] " + marker,
        ):
            with (
                self.subTest(bad=bad[:60]),
                self.assertRaisesRegex(iso_chain.ValidationError, "failure evidence"),
            ):
                self.verify(bad)

    def test_rejects_missing_or_failed_media_marker(self):
        with self.assertRaises(iso_chain.ValidationError):
            self.verify(self.content().replace("media: passed\n", ""))
        with self.assertRaisesRegex(iso_chain.ValidationError, "failure evidence"):
            self.verify(self.content().replace("media: passed", "media: failed"))

    def test_rejects_reordered_replayed_spoofed_or_failed_evidence(self):
        good = self.content()
        for bad in (
            "\n".join(reversed(good.splitlines())),
            good + "\nISO_CHAIN: configuration passed",
            good + "\nlauncher: failed",
            good + "\nkexec-exec: returned",
            good + "\nkexec-exec: failed",
            good + "\nkexec-unload: failed",
            good + "\n[FAILED] Failed to start iso-chain-launch.service.",
            good.replace("profile: passed", "printf 'profile: passed'"),
            good.replace(self.digest, "0" * 64),
            good.replace("iso_chain.profile=fedora", "iso_chain.profile=fedora-junk"),
            good.replace("iso_chain.profile=fedora", "iso_chain.profile=fedora " * 2),
            good.replace("\nkexec-exec: started", ""),
        ):
            with self.subTest(bad=bad), self.assertRaises(iso_chain.ValidationError) as caught:
                self.verify(bad)
            self.assertNotIn(self.digest, str(caught.exception))

    def test_bounds_console_input(self):
        with (
            mock.patch.object(iso_chain, "MAX_LOG_BYTES", 32),
            self.assertRaisesRegex(iso_chain.ValidationError, "limit"),
        ):
            self.verify(self.content())

    def test_distinguishes_early_platform_diagnostics_from_launcher_failure(self):
        diagnostic = "[    0.9] secvar-sysfs: Failed to retrieve secvar operations\n"
        good = self.content().replace(
            "ISO_CHAIN: configuration passed", diagnostic + "ISO_CHAIN: configuration passed"
        )
        self.assertIn("kexec-exec: started", self.verify(good))
        self.assertIn("kexec-exec: started", self.verify(self.content() + "\n" + diagnostic))
        with self.assertRaises(iso_chain.ValidationError):
            self.verify(
                self.content().replace("artifacts: passed", diagnostic + "artifacts: passed")
            )

    def test_accepts_wrapped_launcher_and_second_kernel_command_lines(self):
        command_line = " ".join(iso_chain._kernel_arguments(self.manifest, self.digest, "fedora"))
        arguments = command_line.split()
        middle = len(arguments) // 2
        original = "[    0.000000] Kernel command line: " + command_line
        wrapped = (
            "[    0.000000] Kernel command line: "
            + " ".join(arguments[:middle])
            + " \\\n[    0.000000] Kernel command line: "
            + " ".join(arguments[middle:])
        )
        content = self.content().replace(original, wrapped)
        installer = installer_command_line(self.manifest, self.digest)
        content = content.replace(
            installer,
            installer.replace(" console=", " \\\n[    1.000000] Kernel command line: console="),
        )
        self.assertIn("kexec-exec: started", self.verify(content))

    def test_requires_one_exact_installer_kickstart_label(self):
        good = self.content()
        installer = installer_command_line(self.manifest, self.digest)
        label = iso_chain._volume_id(self.digest)
        expected = f"inst.ks=cdrom:LABEL={label}:/profiles/fedora-44/ks.cfg"
        self.assertIn(expected, good)
        kickstart_variants = (
            good.replace(" " + expected, ""),
            good.replace(label, "ISO_CHAIN_0000000000000000"),
            good.replace(":/profiles/fedora-44/ks.cfg", ":/profiles/other/ks.cfg"),
            good.replace(expected, expected + " " + expected),
            good.replace(expected, expected + " ks=cdrom:/ks.cfg"),
            good.replace(expected, expected + " inst.ks"),
            good.replace(expected, expected + ' "ks=hd:sdb:/other.ks"'),
            good.replace(expected, f'"{expected}"'),
        )
        command_line_variants = (
            good.replace("\n" + installer, ""),
            good.replace("\n" + installer, "").replace(
                "kexec-exec: started", installer + "\nkexec-exec: started"
            ),
            good + "\nAnaconda starting\n" + installer,
            good + " \\",
            good + "\n" + installer,
        )
        for pattern, variants in (
            ("installer Kickstart evidence", kickstart_variants),
            ("installer kernel command line", command_line_variants),
        ):
            for bad in variants:
                with (
                    self.subTest(bad=bad),
                    self.assertRaisesRegex(iso_chain.ValidationError, pattern) as caught,
                ):
                    self.verify(bad)
                self.assertNotIn(self.digest, str(caught.exception))
                self.assertNotIn(label, str(caught.exception))
        launcher = good.splitlines()[1]
        with self.assertRaisesRegex(
            iso_chain.ValidationError, "one contiguous launcher kernel command line"
        ):
            self.verify(good.replace(launcher + "\n", ""))

    def test_tcpdump_is_bounded_captured_and_filters_dhcp_or_ipv6(self):
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"", b"private banner")
            self.assertEqual(iso_chain.verify_pcap(self.pcap), "dhcp-ipv6-filter: absent")
        run.assert_called_once_with(
            [
                "tcpdump",
                "-nn",
                "-r",
                str(self.pcap.resolve()),
                "-c",
                "1",
                "ip6 or (udp and (port 67 or port 68))",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )

    def test_packet_match_and_tool_failure_never_echo_packet_contents(self):
        for outcome in (
            subprocess.CompletedProcess([], 0, b"private packet", b""),
            subprocess.CalledProcessError(1, ["tcpdump"], stderr=b"private packet"),
            subprocess.TimeoutExpired(["tcpdump"], 30, output=b"private packet"),
        ):
            with mock.patch("scripts.iso_chain.subprocess.run") as run:
                if isinstance(outcome, Exception):
                    run.side_effect = outcome
                else:
                    run.return_value = outcome
                with self.assertRaises(iso_chain.ValidationError) as caught:
                    iso_chain.verify_pcap(self.pcap)
                self.assertNotIn("private", str(caught.exception))

    def test_empty_or_oversized_pcap_is_not_absence_evidence(self):
        for size in (0, 64 * 1024 * 1024 + 1):
            with self.pcap.open("wb") as stream:
                stream.truncate(size)
            with mock.patch("scripts.iso_chain.subprocess.run") as run:
                with self.assertRaises(iso_chain.ValidationError):
                    iso_chain.verify_pcap(self.pcap)
                run.assert_not_called()


class InstallerEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = {
            name: self.root / name
            for name in (
                "record.json",
                "manifest.json",
                "console.log",
                "access.jsonl",
                "capture.pcap",
                "disk-before.sha256",
                "disk-after.sha256",
            )
        }
        manifest, canonical, digest = iso_chain.load_manifest_bytes(
            json.dumps(manifest_data()).encode()
        )
        self.manifest = manifest
        self.manifest_digest = digest
        self.paths["manifest.json"].write_bytes(canonical)
        console = "\n".join(
            (
                "ISO_CHAIN: GRUB optical handoff",
                "[    0.000000] Kernel command line: "
                + " ".join(iso_chain._kernel_arguments(manifest, digest, "fedora")),
                "ISO_CHAIN: configuration passed",
                "adapter-match: passed",
                "profile: passed",
                (
                    "memory: passed memtotal_mib=8000 memavailable_mib=6000 "
                    "run_available_bytes=8589934592"
                ),
                "disk: passed",
                "media: passed",
                "artifacts: passed",
                "kexec-load: passed",
                "kexec-exec: started",
                installer_command_line(manifest, digest),
            )
        )
        self.paths["console.log"].write_text(console)
        profile = manifest.profile("fedora")
        request_paths = (
            profile.kernel.path,
            profile.initramfs.path,
            profile.repository.treeinfo.path,
            profile.repository.repomd.path,
            "/repository/repodata/primary.xml.gz",
        )
        response_sizes = (6, 9, 10, 11, 20)
        access = b"".join(
            json.dumps(
                {
                    "method": "GET",
                    "path": path,
                    "status": 200,
                    "bytes": response_sizes[index - 1],
                    "index": index,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            + b"\n"
            for index, path in enumerate(request_paths, 1)
        )
        self.paths["access.jsonl"].write_bytes(access)
        self.paths["capture.pcap"].write_bytes(b"pcap")
        disk_digest = "a" * 64 + "\n"
        self.paths["disk-before.sha256"].write_text(disk_digest)
        self.paths["disk-after.sha256"].write_text(disk_digest)
        self.record = {
            "version": 1,
            "manifest_sha256": digest,
            "profile": "fedora",
            "qemu_memory_mib": 8192,
            "guest_memtotal_mib": 8000,
            "guest_memavailable_mib": 6000,
            "disk_label": "test-disk",
            "evidence_sha256": {
                key: hashlib.sha256(self.paths[name].read_bytes()).hexdigest()
                for key, name in (
                    ("manifest", "manifest.json"),
                    ("console", "console.log"),
                    ("access_log", "access.jsonl"),
                    ("pcap", "capture.pcap"),
                    ("disk_before", "disk-before.sha256"),
                    ("disk_after", "disk-after.sha256"),
                )
            },
            "same_run_collection": True,
            "installer_ready": True,
            "intended_disk_visible": True,
            "intended_source_confirmed": True,
        }
        self.write_record()

    def write_record(self):
        self.paths["record.json"].write_bytes(
            json.dumps(self.record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )

    def args(self):
        return SimpleNamespace(
            record=self.paths["record.json"],
            config=self.paths["manifest.json"],
            console_log=self.paths["console.log"],
            access_log=self.paths["access.jsonl"],
            pcap=self.paths["capture.pcap"],
            disk_hash_before=self.paths["disk-before.sha256"],
            disk_hash_after=self.paths["disk-after.sha256"],
        )

    def verify(self):
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
            return iso_chain.verify_installer_evidence(self.args())

    def test_reads_manifest_above_64_kib(self):
        limits = {}
        read = iso_chain._read_evidence_file

        def record(path, label, maximum):
            limits[label] = maximum
            if label == "manifest":
                raise iso_chain.ValidationError("stop")
            return read(path, label, maximum)

        with (
            mock.patch("scripts.iso_chain._read_evidence_file", side_effect=record),
            self.assertRaisesRegex(iso_chain.ValidationError, "stop"),
        ):
            iso_chain.verify_installer_evidence(self.args())
        self.assertEqual(limits["manifest"], 2 * 1024 * 1024)

    def write_access_with_failures(self, failed_paths):
        records = self.paths["access.jsonl"].read_bytes().splitlines()
        for path in failed_paths:
            failed = dict(json.loads(records[-1]), path=path, status=404, bytes=7)
            failed["index"] = len(records) + 1
            records.append(json.dumps(failed, sort_keys=True, separators=(",", ":")).encode())
        self.paths["access.jsonl"].write_bytes(b"\n".join(records) + b"\n")
        self.record["evidence_sha256"]["access_log"] = hashlib.sha256(
            self.paths["access.jsonl"].read_bytes()
        ).hexdigest()
        self.write_record()

    def test_accepts_each_fedora_anaconda_probe_404_once(self):
        # A v4 Fedora stage1 fetches install.img from the repository and probes these (ADR 0011).
        self.write_access_with_failures(
            ["/repository/images/updates.img", "/repository/images/product.img"]
        )
        self.assertIn("http-evidence: passed", self.verify())

    def test_rejects_a_repeated_probe_or_other_fedora_404(self):
        for failed in (
            ["/repository/images/updates.img", "/repository/images/updates.img"],
            ["/repository/Packages/missing.rpm"],
        ):
            with self.subTest(failed=failed):
                self.setUp()
                self.write_access_with_failures(failed)
                with self.assertRaisesRegex(iso_chain.ValidationError, "failed or reordered"):
                    self.verify()

    def test_accepts_bound_machine_evidence_and_labels_operator_observations(self):
        self.assertEqual(
            self.verify(),
            (
                "manifest: passed",
                "memory: passed",
                "http-evidence: passed",
                "disk-unchanged: passed",
                "dhcp-ipv6-filter: absent",
                "capture-provenance: operator-reviewed",
                "same-run: operator-reviewed",
                "installer-readiness: operator-reviewed",
                "storage-visibility: operator-reviewed",
                "intended-source: operator-reviewed",
            ),
        )

    def test_rejects_installer_kickstart_from_another_label(self):
        console = self.paths["console.log"].read_text()
        label = iso_chain._volume_id(self.manifest_digest)
        self.paths["console.log"].write_text(console.replace(label, "ISO_CHAIN_0000000000000000"))
        self.record["evidence_sha256"]["console"] = hashlib.sha256(
            self.paths["console.log"].read_bytes()
        ).hexdigest()
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "installer Kickstart evidence"):
            self.verify()

    def test_rejects_kernel_request_on_origin(self):
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ]
        records.append(
            {**records[-1], "path": "/profiles/fedora-44/vmlinuz", "index": len(records) + 1}
        )
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
                for record in records
            )
        )
        self.record["evidence_sha256"]["access_log"] = hashlib.sha256(
            self.paths["access.jsonl"].read_bytes()
        ).hexdigest()
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "outside the selected profile"):
            self.verify()

    def test_rejects_repeated_kernel_request(self):
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ]
        records.append({**records[0], "index": len(records) + 1})
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
                for record in records
            )
        )
        self.record["evidence_sha256"]["access_log"] = hashlib.sha256(
            self.paths["access.jsonl"].read_bytes()
        ).hexdigest()
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "missing a required artifact"):
            self.verify()

    def test_rejects_replacement_disk_change_missing_corroboration_and_false_flags(self):
        self.paths["console.log"].write_text("replacement")
        with self.assertRaises(iso_chain.ValidationError):
            self.verify()
        self.setUp()
        self.paths["disk-after.sha256"].write_text("b" * 64 + "\n")
        self.record["evidence_sha256"]["disk_after"] = hashlib.sha256(
            self.paths["disk-after.sha256"].read_bytes()
        ).hexdigest()
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "disk"):
            self.verify()
        self.setUp()
        lines = self.paths["access.jsonl"].read_bytes().splitlines(keepends=True)
        self.paths["access.jsonl"].write_bytes(b"".join(lines[:-1]))
        self.record["evidence_sha256"]["access_log"] = hashlib.sha256(
            self.paths["access.jsonl"].read_bytes()
        ).hexdigest()
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "corroboration"):
            self.verify()
        self.setUp()
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ]
        records[-1]["path"] = "/repository/../profiles/outside"
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
                for record in records
            )
        )
        self.record["evidence_sha256"]["access_log"] = hashlib.sha256(
            self.paths["access.jsonl"].read_bytes()
        ).hexdigest()
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "path"):
            self.verify()
        self.setUp()
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ]
        records.insert(0, records.pop())
        for index, record in enumerate(records, 1):
            record["index"] = index
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
                for record in records
            )
        )
        self.record["evidence_sha256"]["access_log"] = hashlib.sha256(
            self.paths["access.jsonl"].read_bytes()
        ).hexdigest()
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "order"):
            self.verify()
        for field in (
            "same_run_collection",
            "installer_ready",
            "intended_disk_visible",
            "intended_source_confirmed",
        ):
            self.setUp()
            self.record[field] = False
            self.write_record()
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(iso_chain.ValidationError, "operator"),
            ):
                self.verify()

    def test_rejects_noncanonical_duplicate_unknown_and_oversized_inputs(self):
        self.paths["record.json"].write_text('{"version":1,"version":1}\n')
        with self.assertRaises(iso_chain.ValidationError):
            self.verify()
        self.setUp()
        self.record["unknown"] = True
        self.write_record()
        with self.assertRaisesRegex(iso_chain.ValidationError, "unknown"):
            self.verify()
        for label in (
            "record",
            "manifest",
            "console",
            "access log",
            "packet capture",
            "disk hash",
        ):
            with (
                self.subTest(label=label),
                self.assertRaisesRegex(iso_chain.ValidationError, "limit"),
            ):
                iso_chain._read_evidence_file(self.paths["record.json"], label, 8)

    def test_parser_exposes_complete_verifier_contract(self):
        arguments = ["verify-installer-evidence"]
        for option, name in (
            ("record", "record.json"),
            ("config", "manifest.json"),
            ("console-log", "console.log"),
            ("access-log", "access.jsonl"),
            ("pcap", "capture.pcap"),
            ("disk-hash-before", "disk-before.sha256"),
            ("disk-hash-after", "disk-after.sha256"),
        ):
            arguments.extend((f"--{option}", str(self.paths[name])))
        self.assertEqual(
            iso_chain.parser().parse_args(arguments).command, "verify-installer-evidence"
        )


class UbuntuEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = {
            name: self.root / name
            for name in (
                "record.json",
                "manifest.json",
                "console.log",
                "access.jsonl",
                "capture.pcap",
                "disk-before.sha256",
                "disk-after.sha256",
            )
        }
        self.write_inputs(ubuntu_manifest_data())

    def write_inputs(self, data, sizes=(6, 9, 13)):
        manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.manifest = manifest
        profile = manifest.profile("ubuntu")
        self.paths["manifest.json"].write_bytes(canonical)
        self.handoff = iso_chain._ubuntu_handoff(manifest, profile, None)
        self.write_console(self.handoff)
        self.write_access(
            [
                (profile.kernel.path, sizes[0]),
                (profile.initramfs.path, sizes[1]),
                (profile.live_iso.path, sizes[2]),
            ]
        )
        self.paths["capture.pcap"].write_bytes(b"pcap")
        self.paths["disk-before.sha256"].write_text("a" * 64 + "\n")
        self.paths["disk-after.sha256"].write_text("a" * 64 + "\n")
        self.record = {
            "version": 1,
            "manifest_sha256": digest,
            "profile": "ubuntu",
            "qemu_memory_mib": 8192,
            "guest_memtotal_mib": 8000,
            "guest_memavailable_mib": 6000,
            "disk_label": "test-disk",
            "same_run_collection": True,
            "installer_ready": True,
            "intended_disk_visible": True,
            "intended_source_confirmed": True,
        }

    def write_console(self, handoff, launcher_extra=()):
        digest = hashlib.sha256(self.paths["manifest.json"].read_bytes()).hexdigest()
        console = "\n".join(
            (
                "ISO_CHAIN: GRUB optical handoff",
                "[    0.000000] Kernel command line: "
                + " ".join(iso_chain._kernel_arguments(self.manifest, digest, "ubuntu")),
                "ISO_CHAIN: configuration passed",
                "adapter-match: passed",
                "profile: passed",
                (
                    "memory: passed memtotal_mib=8000 memavailable_mib=6000 "
                    "run_available_bytes=8589934592"
                ),
                "disk: passed",
                *launcher_extra,
                "artifacts: passed",
                "kexec-load: passed",
                "kexec-exec: started",
                "[    0.000000] Kernel command line: " + " ".join(handoff),
            )
        )
        self.paths["console.log"].write_text(console)

    def write_access(self, requests):
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(
                    {"method": "GET", "path": path, "status": 200, "bytes": size, "index": index},
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
                + b"\n"
                for index, (path, size) in enumerate(requests, 1)
            )
        )

    def verify(self):
        self.record["evidence_sha256"] = {
            key: hashlib.sha256(self.paths[name].read_bytes()).hexdigest()
            for key, name in (
                ("manifest", "manifest.json"),
                ("console", "console.log"),
                ("access_log", "access.jsonl"),
                ("pcap", "capture.pcap"),
                ("disk_before", "disk-before.sha256"),
                ("disk_after", "disk-after.sha256"),
            )
        }
        self.paths["record.json"].write_bytes(
            json.dumps(self.record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )
        args = SimpleNamespace(
            record=self.paths["record.json"],
            config=self.paths["manifest.json"],
            console_log=self.paths["console.log"],
            access_log=self.paths["access.jsonl"],
            pcap=self.paths["capture.pcap"],
            disk_hash_before=self.paths["disk-before.sha256"],
            disk_hash_after=self.paths["disk-after.sha256"],
        )
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
            return iso_chain.verify_installer_evidence(args)

    def test_accepts_ubuntu_evidence_without_media_marker(self):
        self.assertEqual(
            self.verify(),
            (
                "manifest: passed",
                "memory: passed",
                "http-evidence: passed",
                "disk-unchanged: passed",
                "dhcp-ipv6-filter: absent",
                "capture-provenance: operator-reviewed",
                "same-run: operator-reviewed",
                "installer-readiness: operator-reviewed",
                "storage-visibility: operator-reviewed",
                "installer-network: operator-reviewed",
            ),
        )
        self.assertNotIn(
            "media: passed",
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "ubuntu"),
        )

    def test_rejects_missing_repeated_quoted_or_different_handoff(self):
        ip, bootif, url, *tail = self.handoff
        self.assertEqual(tail, ["console=hvc0", "ipv6.disable=1"])
        for handoff in (
            [ip, bootif, *tail],
            [ip, bootif, url, url, *tail],
            [ip, bootif, '"' + url + '"', "console=hvc1", tail[1]],
            [ip, "BOOTIF=01-52-54-00-12-34-57", url, *tail],
            [ip.replace(":off", ":dhcp"), bootif, url, *tail],
            [ip, bootif, url.replace(".iso", "-other.iso"), *tail],
            [ip, bootif, url, "url" + url.removeprefix("iso-url"), *tail],
            [ip, bootif, url, "cloud-config-url=http://10.0.2.2:8000/config", *tail],
            [ip, bootif, url, "ds=nocloud", *tail],
            [ip, bootif, url, "console=hvc0"],
        ):
            self.write_console(handoff)
            with (
                self.subTest(handoff=handoff),
                self.assertRaisesRegex(iso_chain.ValidationError, "installer handoff evidence"),
            ):
                self.verify()

    def test_rejects_http_evidence_other_than_the_three_pinned_requests(self):
        profile = self.manifest.profile("ubuntu")
        kernel, initramfs, iso = (
            (profile.kernel.path, 6),
            (profile.initramfs.path, 9),
            (profile.live_iso.path, 13),
        )
        for requests in (
            [initramfs, kernel, iso],
            [kernel, initramfs, iso, ("/ubuntu/other", 5)],
            [kernel, initramfs, (iso[0], 12)],
            [kernel, initramfs],
            [kernel, initramfs, iso, iso],
        ):
            self.write_access(requests)
            with (
                self.subTest(requests=requests),
                self.assertRaisesRegex(iso_chain.ValidationError, "HTTP evidence must be exactly"),
            ):
                self.verify()

    def test_rejects_a_404_record(self):
        self.write_access(
            [
                (self.manifest.profile("ubuntu").kernel.path, 6),
                (self.manifest.profile("ubuntu").initramfs.path, 9),
                (self.manifest.profile("ubuntu").live_iso.path, 13),
                ("/ubuntu/missing", 7),
            ]
        )
        records = self.paths["access.jsonl"].read_bytes().splitlines()
        records[-1] = records[-1].replace(b'"status":200', b'"status":404')
        self.paths["access.jsonl"].write_bytes(b"\n".join(records) + b"\n")
        with self.assertRaisesRegex(iso_chain.ValidationError, "failed or reordered"):
            self.verify()

    def test_unattended_ubuntu_requires_media_and_the_whole_casper_line(self):
        data = ubuntu_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.write_inputs(data)
        manifest, _, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        label = "ISO_CHAIN_" + digest[:16].upper()
        unattended = iso_chain._ubuntu_handoff(manifest, manifest.profile("ubuntu"), label)
        self.assertEqual(
            unattended[3:],
            [
                "autoinstall",
                "ds=nocloud",
                f"cc:datasource:%20{{NoCloud:%20{{fs_label:%20{label}}}}}%20end_cc",
                "console=hvc0",
                "---",
                "ipv6.disable=1",
                "rd.systemd.mask=systemd-networkd.service",
                "rd.systemd.mask=systemd-networkd.socket",
            ],
        )
        self.write_console(unattended, launcher_extra=("media: passed",))
        log = self.paths["console.log"]
        self.assertIn("media: passed", iso_chain.verify_launcher_log(log, manifest, "ubuntu"))
        for handoff, extra, message in (
            (unattended, (), "launcher evidence"),
            (self.handoff, ("media: passed",), "installer handoff evidence"),
            ([arg for arg in unattended if arg != "autoinstall"], ("media: passed",), "handoff"),
            ([*unattended, "url=http://10.0.2.2:8000/x"], ("media: passed",), "handoff"),
            (
                [arg.replace(label, label.lower()) for arg in unattended],
                ("media: passed",),
                "handoff",
            ),
        ):
            self.write_console(handoff, launcher_extra=extra)
            with (
                self.subTest(handoff=handoff, extra=extra),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                iso_chain.verify_launcher_log(log, manifest, "ubuntu")

    def test_accepts_a_live_iso_larger_than_2_gib(self):
        data = ubuntu_manifest_data()
        size = 3 * 1024**3
        data["profiles"]["ubuntu"]["live_iso"]["size"] = size
        self.write_inputs(data, sizes=(6, 9, size))
        self.assertEqual(self.verify()[2], "http-evidence: passed")


class RockyEvidenceTests(unittest.TestCase):
    write_access = UbuntuEvidenceTests.write_access
    verify = UbuntuEvidenceTests.verify

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = {
            name: self.root / name
            for name in (
                "record.json",
                "manifest.json",
                "console.log",
                "access.jsonl",
                "capture.pcap",
                "disk-before.sha256",
                "disk-after.sha256",
            )
        }
        manifest, canonical, digest = iso_chain.load_manifest_bytes(
            json.dumps(rocky_manifest_data()).encode()
        )
        self.manifest = manifest
        self.profile = manifest.profile("rocky")
        self.paths["manifest.json"].write_bytes(canonical)
        self.repo = f"inst.repo={manifest.source}{self.profile.repository.path}"
        self.write_console([self.repo])
        self.pins = [
            (self.profile.kernel.path, 6),
            (self.profile.initramfs.path, 9),
            (self.profile.repository.treeinfo.path, 10),
            (self.profile.repository.repomd.path, 11),
        ]
        self.base = self.profile.repository.path
        self.appstream = "/pub/rocky/9.8/AppStream/ppc64le/os/repodata/repomd.xml"
        self.write_access(
            [*self.pins, (f"{self.base}/images/install.img", 20), (self.appstream, 5)]
        )
        self.paths["capture.pcap"].write_bytes(b"pcap")
        self.paths["disk-before.sha256"].write_text("a" * 64 + "\n")
        self.paths["disk-after.sha256"].write_text("a" * 64 + "\n")
        self.record = {
            "version": 1,
            "manifest_sha256": digest,
            "profile": "rocky",
            "qemu_memory_mib": 8192,
            "guest_memtotal_mib": 8000,
            "guest_memavailable_mib": 6000,
            "disk_label": "test-disk",
            "same_run_collection": True,
            "installer_ready": True,
            "intended_disk_visible": True,
            "intended_source_confirmed": True,
        }

    def write_console(self, installer):
        digest = hashlib.sha256(self.paths["manifest.json"].read_bytes()).hexdigest()
        self.paths["console.log"].write_text(
            "\n".join(
                (
                    "ISO_CHAIN: GRUB optical handoff",
                    "[    0.000000] Kernel command line: "
                    + " ".join(iso_chain._kernel_arguments(self.manifest, digest, "rocky")),
                    "ISO_CHAIN: configuration passed",
                    "adapter-match: passed",
                    "profile: passed",
                    (
                        "memory: passed memtotal_mib=8000 memavailable_mib=6000 "
                        "run_available_bytes=8589934592"
                    ),
                    "disk: passed",
                    "artifacts: passed",
                    "kexec-load: passed",
                    "kexec-exec: started",
                    "[    1.000000] Kernel command line: inst.text rd.neednet=1 "
                    + " ".join(installer)
                    + " console=hvc0 ipv6.disable=1",
                )
            )
        )

    def write_access_with_status(self, requests):
        """Write (path, size, status[, method]) requests; the method defaults to GET."""
        self.write_access([request[:2] for request in requests])
        records = [
            dict(json.loads(line), status=request[2], method=(*request[3:], "GET")[0])
            for line, request in zip(
                self.paths["access.jsonl"].read_bytes().splitlines(), requests, strict=True
            )
        ]
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
                for record in records
            )
        )

    def test_accepts_rocky_evidence_without_media_marker(self):
        result = self.verify()
        self.assertEqual(result[2], "http-evidence: passed")
        self.assertEqual(result[-1], "intended-source: operator-reviewed")
        self.assertNotIn(
            "media: passed",
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rocky"),
        )

    def test_rejects_kickstart_or_wrong_repository_handoff(self):
        for installer, message in (
            ([self.repo, "inst.ks=cdrom:/ks.cfg"], "installer Kickstart evidence"),
            ([self.repo, '"ks=http://10.0.2.2/ks.cfg"'], "installer Kickstart evidence"),
            ([], "installer repository evidence"),
            ([self.repo, self.repo], "installer repository evidence"),
            ([self.repo + "/other"], "installer repository evidence"),
        ):
            self.write_console(installer)
            with (
                self.subTest(installer=installer),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.verify()

    def test_accepts_the_appstream_sibling_and_optional_probe_404s(self):
        self.write_access_with_status(
            [
                *((path, size, 200) for path, size in self.pins),
                (f"{self.base}/images/install.img", 20, 200),
                (f"{self.base}/images/updates.img", 7, 404),
                (f"{self.base}/images/product.img", 7, 404),
                (self.appstream, 5, 200),
            ]
        )
        self.assertEqual(self.verify()[2], "http-evidence: passed")

    def test_rejects_other_paths_failures_and_probe_only_corroboration(self):
        pins = [(path, size, 200) for path, size in self.pins]
        probes = [
            (f"{self.base}/images/updates.img", 7, 404),
            (f"{self.base}/images/product.img", 7, 404),
        ]
        install = (f"{self.base}/images/install.img", 20, 200)
        for requests, message in (
            ([*pins, install, ("/pub/rocky/9.8/extras/x", 5, 200)], "outside the selected"),
            ([*pins, install, (f"{self.base}/images/other.img", 7, 404)], "failed or reordered"),
            ([*pins, install, probes[0], probes[0]], "failed or reordered"),
            ([*pins, *probes], "lacks post-kexec repository corroboration"),
            ([probes[0], *pins, install], "failed or reordered"),
        ):
            self.write_access_with_status(requests)
            with (
                self.subTest(requests=requests),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.verify()

    def test_rejects_head_requests(self):
        self.write_access_with_status(
            [
                *((path, size, 200) for path, size in self.pins),
                (f"{self.base}/repodata/repomd.xml", 0, 200, "HEAD"),
                (f"{self.base}/images/install.img", 20, 200),
            ]
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "access log method is invalid"):
            self.verify()

    def unattended(self):
        data = rocky_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        path = iso_chain._profile_kickstart(self.manifest, "rocky")[0].path
        return f"inst.ks=cdrom:LABEL={iso_chain._volume_id(digest)}:{path}"

    def test_unattended_rocky_requires_media_kickstart_and_repository_evidence(self):
        kickstart = self.unattended()
        self.write_console([kickstart, self.repo])
        console = self.paths["console.log"].read_text()
        self.paths["console.log"].write_text(
            console.replace("disk: passed\n", "disk: passed\nmedia: passed\n")
        )
        self.assertIn(
            "media: passed",
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rocky"),
        )
        for installer, message in (
            ([self.repo], "installer Kickstart evidence"),
            ([kickstart], "installer repository evidence"),
            ([kickstart, self.repo + "/other"], "installer repository evidence"),
            ([kickstart, self.repo, self.repo], "installer repository evidence"),
        ):
            self.write_console(installer)
            console = self.paths["console.log"].read_text()
            self.paths["console.log"].write_text(
                console.replace("disk: passed\n", "disk: passed\nmedia: passed\n")
            )
            with (
                self.subTest(installer=installer),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rocky")
        self.write_console([kickstart, self.repo])
        with self.assertRaisesRegex(iso_chain.ValidationError, "reordered launcher evidence"):
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rocky")

    def test_operator_rocky_launcher_evidence_requires_the_media_marker(self):
        data = rocky_manifest_data(
            profiles={"rocky": dict(rocky_profile(), operator_kickstart="reboot\n")}
        )
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        path = iso_chain._profile_kickstart(self.manifest, "rocky")[0].path
        self.write_console(
            [f"inst.ks=cdrom:LABEL={iso_chain._volume_id(digest)}:{path}", self.repo]
        )
        console = self.paths["console.log"].read_text()
        with self.assertRaises(iso_chain.ValidationError):
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rocky")
        self.paths["console.log"].write_text(
            console.replace("disk: passed\n", "disk: passed\nmedia: passed\n")
        )
        self.assertIn(
            "media: passed",
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rocky"),
        )

    def test_rejects_kernel_caller_field(self):
        self.write_console([self.repo])
        console = self.paths["console.log"].read_text()
        self.paths["console.log"].write_text(
            console.replace("[    1.000000] Kernel", "[    1.000000][    T0] Kernel")
        )
        with self.assertRaisesRegex(
            iso_chain.ValidationError, "one contiguous installer kernel command line"
        ):
            self.verify()


class RHELEvidenceTests(unittest.TestCase):
    write_access = UbuntuEvidenceTests.write_access
    write_access_with_status = RockyEvidenceTests.write_access_with_status
    verify = UbuntuEvidenceTests.verify

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = {
            name: self.root / name
            for name in (
                "record.json",
                "manifest.json",
                "console.log",
                "access.jsonl",
                "capture.pcap",
                "disk-before.sha256",
                "disk-after.sha256",
            )
        }
        manifest, canonical, digest = iso_chain.load_manifest_bytes(
            json.dumps(rhel_manifest_data()).encode()
        )
        self.manifest = manifest
        self.profile = manifest.profile("rhel")
        self.paths["manifest.json"].write_bytes(canonical)
        self.base = self.profile.repository.path
        self.appstream_base = "/pub/rhel/9.8/AppStream/ppc64le/os"
        self.repo = f"inst.repo={manifest.source}{self.base}"
        self.addrepo = f"inst.addrepo=AppStream,{manifest.source}{self.appstream_base}"
        self.write_console([self.repo, self.addrepo])
        self.pins = [
            (self.profile.kernel.path, 6),
            (self.profile.initramfs.path, 9),
            (self.profile.repository.treeinfo.path, 10),
            (self.profile.repository.repomd.path, 11),
        ]
        self.appstream = f"{self.appstream_base}/repodata/repomd.xml"
        self.write_access(
            [*self.pins, (f"{self.base}/images/install.img", 20), (self.appstream, 5)]
        )
        self.paths["capture.pcap"].write_bytes(b"pcap")
        self.paths["disk-before.sha256"].write_text("a" * 64 + "\n")
        self.paths["disk-after.sha256"].write_text("a" * 64 + "\n")
        self.record = {
            "version": 1,
            "manifest_sha256": digest,
            "profile": "rhel",
            "qemu_memory_mib": 8192,
            "guest_memtotal_mib": 8000,
            "guest_memavailable_mib": 6000,
            "disk_label": "test-disk",
            "same_run_collection": True,
            "installer_ready": True,
            "intended_disk_visible": True,
            "intended_source_confirmed": True,
        }

    def write_console(self, installer):
        digest = hashlib.sha256(self.paths["manifest.json"].read_bytes()).hexdigest()
        self.paths["console.log"].write_text(
            "\n".join(
                (
                    "ISO_CHAIN: GRUB optical handoff",
                    "[    0.000000] Kernel command line: "
                    + " ".join(iso_chain._kernel_arguments(self.manifest, digest, "rhel")),
                    "ISO_CHAIN: configuration passed",
                    "adapter-match: passed",
                    "profile: passed",
                    (
                        "memory: passed memtotal_mib=8000 memavailable_mib=6000 "
                        "run_available_bytes=8589934592"
                    ),
                    "disk: passed",
                    "artifacts: passed",
                    "kexec-load: passed",
                    "kexec-exec: started",
                    "[    1.000000] Kernel command line: inst.text rd.neednet=1 "
                    + " ".join(installer)
                    + " console=hvc0 ipv6.disable=1",
                )
            )
        )

    def test_accepts_rhel_evidence_without_media_marker(self):
        result = self.verify()
        self.assertEqual(result[2], "http-evidence: passed")
        self.assertEqual(result[-1], "intended-source: operator-reviewed")
        self.assertNotIn(
            "media: passed",
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rhel"),
        )

    def test_rejects_kickstart_or_wrong_repository_handoff(self):
        for installer, message in (
            ([self.repo, self.addrepo, "inst.ks=cdrom:/ks.cfg"], "installer Kickstart evidence"),
            ([self.repo, self.addrepo, '"ks=http://10.0.2.2/ks.cfg"'], "installer Kickstart"),
            ([self.addrepo], "installer repository evidence"),
            ([self.repo, self.repo, self.addrepo], "installer repository evidence"),
            ([self.repo + "/other", self.addrepo], "installer repository evidence"),
        ):
            self.write_console(installer)
            with (
                self.subTest(installer=installer),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.verify()

    def keyed_console(self, installer):
        self.write_console(installer)
        console = self.paths["console.log"].read_text()
        self.paths["console.log"].write_text(
            console.replace("disk: passed\n", "disk: passed\nmedia: passed\n")
        )

    def test_keyed_rhel_requires_the_media_kickstart_beside_both_repositories(self):
        data = rhel_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        path = iso_chain._profile_kickstart(self.manifest, "rhel")[0].path
        kickstart = f"inst.ks=cdrom:LABEL={iso_chain._volume_id(digest)}:{path}"
        self.keyed_console([kickstart, self.repo, self.addrepo])
        self.assertIn(
            "media: passed",
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rhel"),
        )
        for installer, message in (
            ([self.repo, self.addrepo], "installer Kickstart evidence"),
            ([kickstart, self.repo], "installer repository evidence"),
            ([kickstart, self.addrepo], "installer repository evidence"),
            ([kickstart, self.repo, self.addrepo, self.addrepo], "installer repository evidence"),
        ):
            self.keyed_console(installer)
            with (
                self.subTest(installer=installer),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rhel")
        self.write_console([kickstart, self.repo, self.addrepo])
        with self.assertRaisesRegex(iso_chain.ValidationError, "reordered launcher evidence"):
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "rhel")

    def test_requires_exactly_the_appstream_additional_repository(self):
        for installer in (
            [self.repo],
            [self.repo, self.addrepo, self.addrepo],
            [self.repo, self.addrepo + "/other"],
            [self.repo, f"inst.addrepo=Other,{self.manifest.source}{self.appstream_base}"],
            [self.repo, self.addrepo, f"inst.addrepo=Extra,{self.manifest.source}{self.base}"],
            [self.repo, '"inst.addrepo"=' + self.addrepo.split("=", 1)[1] + "x"],
            [self.repo, '"inst.addrepo"=' + self.addrepo.split("=", 1)[1]],
        ):
            self.write_console(installer)
            with (
                self.subTest(installer=installer),
                self.assertRaisesRegex(
                    iso_chain.ValidationError,
                    "installer repository evidence is missing, repeated, or different",
                ),
            ):
                self.verify()

    def test_accepts_the_appstream_sibling_and_optional_probe_404s(self):
        self.write_access_with_status(
            [
                *((path, size, 200) for path, size in self.pins),
                (f"{self.base}/images/install.img", 20, 200),
                (f"{self.base}/images/updates.img", 7, 404),
                (f"{self.base}/images/product.img", 7, 404),
                (self.appstream, 5, 200),
            ]
        )
        self.assertEqual(self.verify()[2], "http-evidence: passed")

    def test_rejects_other_paths_failures_and_probe_only_corroboration(self):
        pins = [(path, size, 200) for path, size in self.pins]
        probes = [
            (f"{self.base}/images/updates.img", 7, 404),
            (f"{self.base}/images/product.img", 7, 404),
        ]
        install = (f"{self.base}/images/install.img", 20, 200)
        for requests, message in (
            ([*pins, install, ("/pub/rhel/9.8/extras/x", 5, 200)], "outside the selected"),
            ([*pins, install, (f"{self.base}/images/other.img", 7, 404)], "failed or reordered"),
            ([*pins, install, probes[0], probes[0]], "failed or reordered"),
            ([*pins, *probes], "lacks post-kexec repository corroboration"),
            ([probes[0], *pins, install], "failed or reordered"),
        ):
            self.write_access_with_status(requests)
            with (
                self.subTest(requests=requests),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.verify()

    def test_rejects_head_requests(self):
        self.write_access_with_status(
            [
                *((path, size, 200) for path, size in self.pins),
                (f"{self.base}/repodata/repomd.xml", 0, 200, "HEAD"),
                (f"{self.base}/images/install.img", 20, 200),
            ]
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "access log method is invalid"):
            self.verify()


class OpenSUSEEvidenceTests(unittest.TestCase):
    write_access = UbuntuEvidenceTests.write_access
    write_access_with_status = RockyEvidenceTests.write_access_with_status
    verify = UbuntuEvidenceTests.verify

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.paths = {
            name: self.root / name
            for name in (
                "record.json",
                "manifest.json",
                "console.log",
                "access.jsonl",
                "capture.pcap",
                "disk-before.sha256",
                "disk-after.sha256",
            )
        }
        manifest, canonical, digest = iso_chain.load_manifest_bytes(
            json.dumps(opensuse_manifest_data()).encode()
        )
        self.manifest = manifest
        self.profile = manifest.profile("opensuse")
        self.paths["manifest.json"].write_bytes(canonical)
        self.handoff = iso_chain._opensuse_handoff(manifest, self.profile)
        self.write_console(self.handoff)
        self.base = self.profile.repository.path
        self.pins = [
            (self.profile.kernel.path, 6, 200),
            (self.profile.initramfs.path, 9, 200),
        ]
        self.later = [
            (f"{self.base}/CHECKSUMS", 5, 200),
            (f"{self.base}/boot/ppc64le/root", 20, 200),
        ]
        self.probes = [(f"{self.base}/{path}", 7, 404) for path in iso_chain.OPENSUSE_PROBES]
        self.head = (f"{self.base}/repodata/repomd.xml", 0, 200, "HEAD")
        self.write_access_with_status([*self.pins, *self.later])
        self.paths["capture.pcap"].write_bytes(b"pcap")
        self.paths["disk-before.sha256"].write_text("a" * 64 + "\n")
        self.paths["disk-after.sha256"].write_text("a" * 64 + "\n")
        self.record = {
            "version": 1,
            "manifest_sha256": digest,
            "profile": "opensuse",
            "qemu_memory_mib": 8192,
            "guest_memtotal_mib": 8000,
            "guest_memavailable_mib": 6000,
            "disk_label": "test-disk",
            "same_run_collection": True,
            "installer_ready": True,
            "intended_disk_visible": True,
            "intended_source_confirmed": True,
        }

    def write_console(self, installer, network=("IP addresses:", "  10.0.2.15"), caller="[    T0]"):
        digest = hashlib.sha256(self.paths["manifest.json"].read_bytes()).hexdigest()
        self.paths["console.log"].write_text(
            "\r\n".join(
                (
                    "ISO_CHAIN: GRUB optical handoff",
                    "[    0.000000] Kernel command line: "
                    + " ".join(iso_chain._kernel_arguments(self.manifest, digest, "opensuse")),
                    "ISO_CHAIN: configuration passed",
                    "adapter-match: passed",
                    "profile: passed",
                    (
                        "memory: passed memtotal_mib=8000 memavailable_mib=6000 "
                        "run_available_bytes=8589934592"
                    ),
                    "disk: passed",
                    "artifacts: passed",
                    "kexec-load: passed",
                    "kexec-exec: started",
                    f"[    1.000000]{caller} Kernel command line: " + " ".join(installer),
                    *network,
                )
            )
        )

    def test_accepts_opensuse_evidence_without_media_marker(self):
        result = self.verify()
        self.assertEqual(result[2], "http-evidence: passed")
        self.assertEqual(result[-1], "intended-source: operator-reviewed")
        self.assertNotIn(
            "media: passed",
            iso_chain.verify_launcher_log(self.paths["console.log"], self.manifest, "opensuse"),
        )

    def test_accepts_kernel_caller_field(self):
        for caller in ("[    T0]", "[  T123]", "[    C1]", ""):
            self.write_console(self.handoff, caller=caller)
            with self.subTest(caller=caller):
                self.assertEqual(self.verify()[2], "http-evidence: passed")

    def test_accepts_http_head_and_each_probe_404_once(self):
        self.write_access_with_status([*self.pins, self.head, *self.probes, *self.later])
        self.assertEqual(self.verify()[2], "http-evidence: passed")

    def test_rejects_other_http_evidence(self):
        pins, later, probes, head = self.pins, self.later, self.probes, self.head
        kernel = (self.profile.kernel.path, 6, 200)
        for requests, message in (
            ([*pins, *later, (f"{self.base}/other", 7, 404)], "failed or reordered"),
            ([*pins, *later, probes[0], probes[0]], "failed or reordered"),
            ([*pins, *later, (f"{self.base}/autoinst.xml", 7, 200)], "installer probe"),
            ([*pins, *later, kernel], "repeats a launcher artifact"),
            ([*pins, *later, ("/distribution/leap/other", 5, 200)], "outside the selected"),
            ([*pins, *probes], "lacks post-kexec repository corroboration"),
            ([*pins, head, *probes], "lacks post-kexec repository corroboration"),
            ([head, *pins, *later], "invalid launcher request order"),
            ([probes[0], *pins, *later], "invalid launcher request order"),
            ([pins[1], pins[0], *later], "invalid launcher request order"),
            ([(pins[0][0], 5, 200), pins[1], *later], "invalid launcher request order"),
            ([*pins, (*head[:2], 404, "HEAD"), *later], "invalid HEAD response"),
            ([*pins, (head[0], 4, 200, "HEAD"), *later], "invalid HEAD response"),
            ([*pins, (head[0], 0, 200), *later], "empty response"),
        ):
            self.write_access_with_status(requests)
            with (
                self.subTest(requests=requests),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.verify()

    def test_rejects_wrong_handoff(self):
        ifcfg, hostname, install, *rest = self.handoff
        handoff = "installer handoff evidence"
        network = "installer network evidence"
        for installer, lines, message in (
            ([ifcfg.replace("10.0.2.3", "10.0.2.4"), hostname, install, *rest], None, handoff),
            ([ifcfg.removesuffix(",10.0.2.3"), hostname, install, *rest], None, handoff),
            ([ifcfg, hostname, *rest], None, handoff),
            ([*self.handoff, "repo=http://x/y"], None, handoff),
            ([*self.handoff, "insecure=1"], None, handoff),
            ([*self.handoff, "Self-Update=1"], None, handoff),
            ([*self.handoff, *rest], None, handoff),
            ([ifcfg, hostname, install + "/other", *rest], None, handoff),
            (self.handoff, (), network),
            (self.handoff, ("IP addresses:",), network),
            (self.handoff, ("IP addresses:", "  10.0.2.16"), network),
            (self.handoff, ("IP addresses:", "  10.0.2.15", "IP addresses:", "10.0.2.15"), network),
        ):
            self.write_console(installer, *(() if lines is None else (lines,)))
            with (
                self.subTest(installer=installer, lines=lines),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                self.verify()

    def test_accepts_quoted_handoff_arguments(self):
        self.write_console([f'"{argument}"' for argument in self.handoff])
        self.assertEqual(self.verify()[2], "http-evidence: passed")


class FedoraInstallEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        names = (
            "record.json",
            "manifest.json",
            "ks.cfg",
            "install-console.log",
            "boot-console.log",
            "access.jsonl",
            "result.json",
            "install.pcap",
            "boot.pcap",
            "disk-before.sha256",
            "disk-after.sha256",
        )
        self.operator = False
        self.paths = {name: self.root / name for name in names}
        kickstart = b"text\npoweroff\n"
        data = manifest_data()
        artifact = {
            "path": "/profiles/fedora-44/ks.cfg",
            "size": len(kickstart),
            "sha256": hashlib.sha256(kickstart).hexdigest(),
        }
        for profile in data["profiles"].values():
            profile["kickstart"] = artifact
        self.manifest, canonical, self.manifest_digest = iso_chain.load_manifest_bytes(
            json.dumps(data).encode()
        )
        self.paths["manifest.json"].write_bytes(canonical)
        self.paths["ks.cfg"].write_bytes(kickstart)
        self.paths["install-console.log"].write_text(
            "\n".join(
                (
                    "ISO_CHAIN: GRUB optical handoff",
                    "[    0.000000] Kernel command line: "
                    + " ".join(
                        iso_chain._kernel_arguments(self.manifest, self.manifest_digest, "fedora")
                    ),
                    "ISO_CHAIN: configuration passed",
                    "adapter-match: passed",
                    "profile: passed",
                    (
                        "memory: passed memtotal_mib=8000 memavailable_mib=6000 "
                        "run_available_bytes=8589934592"
                    ),
                    "disk: passed",
                    "media: passed",
                    "artifacts: passed",
                    "kexec-load: passed",
                    "kexec-exec: started",
                    installer_command_line(self.manifest, self.manifest_digest),
                    "Anaconda installation complete",
                )
            )
        )
        self.paths["boot-console.log"].write_text(f"installed-boot: passed boot_id={SECOND_ID}\n")
        profile = self.manifest.profile("fedora")
        request_paths = (
            profile.kernel.path,
            profile.initramfs.path,
            profile.repository.treeinfo.path,
            profile.repository.repomd.path,
            "/repository/repodata/primary.xml.gz",
        )
        response_sizes = (
            profile.kernel.size,
            profile.initramfs.size,
            profile.repository.treeinfo.size,
            profile.repository.repomd.size,
            20,
        )
        self.write_access(request_paths, response_sizes)
        self.paths["install.pcap"].write_bytes(b"pcap")
        self.paths["disk-before.sha256"].write_text("a" * 64 + "\n")
        self.paths["disk-after.sha256"].write_text("b" * 64 + "\n")
        self.result = {
            "version": 1,
            "qemu_memory_mib": 4096,
            "disk_size_gib": 20,
            "install_timeout_seconds": 7200,
            "boot_timeout_seconds": 600,
            "install_exit_status": 0,
            "boot_exit_status": 0,
            "disk_sha256_before": "a" * 64,
            "disk_sha256_after": "b" * 64,
            "disk_bytes_after": 1234,
        }
        self.write_result()
        self.record = {
            "version": 1,
            "manifest_sha256": self.manifest_digest,
            "profile": "fedora",
            "qemu_memory_mib": 4096,
            "disk_label": "fresh-fedora-disk",
            "evidence_sha256": {},
            "same_run_collection": True,
        }
        self.refresh_record_digests()

    def write_access(self, paths, sizes):
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(
                    {
                        "method": "GET",
                        "path": path,
                        "status": 200,
                        "bytes": sizes[index - 1],
                        "index": index,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
                + b"\n"
                for index, path in enumerate(paths, 1)
            )
        )

    def write_result(self):
        self.paths["result.json"].write_bytes(
            json.dumps(self.result, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )

    def refresh_record_digests(self):
        mapping = {
            "manifest": "manifest.json",
            "install_console": "install-console.log",
            "boot_console": "boot-console.log",
            "access_log": "access.jsonl",
            "result": "result.json",
            "install_pcap": "install.pcap",
            "disk_before": "disk-before.sha256",
            "disk_after": "disk-after.sha256",
        }
        mapping["boot_pcap" if self.operator else "kickstart"] = (
            "boot.pcap" if self.operator else "ks.cfg"
        )
        self.record["evidence_sha256"] = {
            key: hashlib.sha256(self.paths[name].read_bytes()).hexdigest()
            for key, name in mapping.items()
        }
        self.paths["record.json"].write_bytes(
            json.dumps(self.record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )

    def args(self):
        carried = {"boot_pcap": "boot.pcap"} if self.operator else {"kickstart": "ks.cfg"}
        return SimpleNamespace(
            record=self.paths["record.json"],
            config=self.paths["manifest.json"],
            **{name: self.paths[path] for name, path in carried.items()},
            install_console_log=self.paths["install-console.log"],
            boot_console_log=self.paths["boot-console.log"],
            access_log=self.paths["access.jsonl"],
            result=self.paths["result.json"],
            install_pcap=self.paths["install.pcap"],
            disk_hash_before=self.paths["disk-before.sha256"],
            disk_hash_after=self.paths["disk-after.sha256"],
        )

    def verify(self, packet_output=b""):
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, packet_output, b"")
            return iso_chain.verify_fedora_install_evidence(self.parsed_args())

    def parsed_args(self):
        """The namespace the parser builds: the option for the other media shape is None."""
        return SimpleNamespace(**{"kickstart": None, "boot_pcap": None, **vars(self.args())})

    def make_operator(self, boot_stop="disk-firmware-load"):
        """Rewrite the fixture as operator media: composed bytes, handoff stop, boot capture."""
        self.operator = True
        data = manifest_data()
        profile = dict(data["profiles"]["fedora"], operator_kickstart="reboot\n")
        del profile["kickstart"]
        data["profiles"] = {"fedora": profile}
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        path = iso_chain._profile_kickstart(self.manifest, "fedora")[0].path
        lines = self.paths["install-console.log"].read_text().splitlines()
        lines[1] = "[    0.000000] Kernel command line: " + " ".join(
            iso_chain._kernel_arguments(self.manifest, digest, "fedora")
        )
        lines[-2:] = [
            installer_command_line(
                self.manifest,
                digest,
                f"inst.ks=cdrom:LABEL={iso_chain._volume_id(digest)}:{path}",
            ),
            "[ 4000.000000] reboot: Restarting system",
        ]
        self.paths["install-console.log"].write_text("\n".join(lines) + "\n")
        self.paths["boot-console.log"].write_text(
            "Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded\n[    0.000000] Linux version 6.0\n"
        )
        self.paths["boot.pcap"].write_bytes(b"boot pcap")
        self.result.pop("boot_exit_status")
        self.result["boot_stop"] = boot_stop
        self.write_result()
        self.record["manifest_sha256"] = digest
        self.refresh_record_digests()

    def test_accepts_operator_media_without_a_kickstart_or_login_prompt(self):
        self.make_operator()
        lines = self.verify()
        self.assertIn("disk-firmware-load: passed", lines)
        self.assertNotIn("installation: passed", lines)
        self.assertNotIn("disk-only-boot: passed", lines)

    def test_operator_media_requires_the_handoff_result_and_one_handoff(self):
        for boot_stop in ("login-prompt", "timeout"):
            self.setUp()
            self.make_operator(boot_stop)
            with (
                self.subTest(boot_stop=boot_stop),
                self.assertRaisesRegex(iso_chain.ValidationError, "process result"),
            ):
                self.verify()
        self.setUp()
        self.make_operator()
        self.paths["boot-console.log"].write_text("[    0.000000] Linux version 6.0\n")
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "one disk firmware load"):
            self.verify()

    def test_fedora_evidence_takes_exactly_one_of_kickstart_and_boot_capture(self):
        self.make_operator()
        for kickstart, boot_pcap in ((self.paths["ks.cfg"], self.paths["boot.pcap"]), (None, None)):
            arguments = self.parsed_args()
            arguments.kickstart, arguments.boot_pcap = kickstart, boot_pcap
            with (
                self.subTest(kickstart=kickstart),
                self.assertRaisesRegex(iso_chain.ValidationError, "exactly one of --kickstart"),
            ):
                iso_chain.verify_fedora_install_evidence(arguments)

    def test_a_boot_capture_is_refused_for_media_that_carries_a_kickstart(self):
        self.operator = True
        self.paths["boot.pcap"].write_bytes(b"boot pcap")
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "applies only to Fedora operator"):
            self.verify()

    def test_parser_takes_a_kickstart_or_a_boot_capture(self):
        options = ["record", "config", "install-console-log", "boot-console-log", "access-log"]
        options += ["result", "install-pcap", "disk-hash-before", "disk-hash-after"]
        base = ["verify-fedora-install-evidence"]
        for option in options:
            base.extend((f"--{option}", "x"))
        for extra in ("--kickstart", "--boot-pcap"):
            arguments = iso_chain.parser().parse_args([*base, extra, "x"])
            self.assertEqual(arguments.kickstart is None, extra == "--boot-pcap")
            self.assertEqual(arguments.boot_pcap is None, extra == "--kickstart")

    def test_operator_media_refuses_the_derived_result_shape(self):
        self.make_operator()
        self.result.pop("boot_stop")
        self.result["boot_exit_status"] = 0
        self.write_result()
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "process result"):
            self.verify()

    def test_operator_media_refuses_a_kickstart_input(self):
        self.make_operator()
        self.operator = False
        self.refresh_record_digests()
        arguments = self.parsed_args()
        arguments.kickstart = self.paths["ks.cfg"]
        arguments.boot_pcap = None
        with self.assertRaisesRegex(iso_chain.ValidationError, "carried Kickstart"):
            iso_chain.verify_fedora_install_evidence(arguments)

    def test_a_derived_result_shape_is_refused_for_operator_media(self):
        self.result.pop("boot_exit_status")
        self.result["boot_stop"] = "disk-firmware-load"
        self.write_result()
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "process result"):
            self.verify()

    def write_access_with_failures(self, failed_paths):
        records = self.paths["access.jsonl"].read_bytes().splitlines()
        for path in failed_paths:
            failed = dict(json.loads(records[-1]), path=path, status=404, bytes=7)
            failed["index"] = len(records) + 1
            records.append(json.dumps(failed, sort_keys=True, separators=(",", ":")).encode())
        self.paths["access.jsonl"].write_bytes(b"\n".join(records) + b"\n")
        self.refresh_record_digests()

    def test_accepts_each_anaconda_probe_404_once(self):
        # Fedora's stage1 probes these beside install.img, which v4 takes from the repository.
        self.write_access_with_failures(
            ["/repository/images/updates.img", "/repository/images/product.img"]
        )
        self.assertIn("http-evidence: passed", self.verify())

    def test_rejects_probe_404s_as_the_only_repository_traffic(self):
        profile = self.manifest.profile("fedora")
        pins = (profile.kernel, profile.initramfs)
        pins += (profile.repository.treeinfo, profile.repository.repomd)
        self.write_access([pin.path for pin in pins], [pin.size for pin in pins])
        self.write_access_with_failures(
            ["/repository/images/updates.img", "/repository/images/product.img"]
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "lacks post-kexec repository"):
            self.verify()

    def test_rejects_a_probe_404_before_the_launcher_requests(self):
        self.write_access_with_failures(["/repository/images/updates.img"])
        records = self.paths["access.jsonl"].read_bytes().splitlines()
        records.insert(0, records.pop())
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(
                    dict(json.loads(line), index=index), sort_keys=True, separators=(",", ":")
                ).encode()
                + b"\n"
                for index, line in enumerate(records, 1)
            )
        )
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "failed or reordered"):
            self.verify()

    def test_rejects_a_repeated_probe_or_other_repository_404(self):
        for failed in (
            ["/repository/images/product.img", "/repository/images/product.img"],
            ["/repository/Packages/missing.rpm"],
        ):
            with self.subTest(failed=failed):
                self.setUp()
                self.write_access_with_failures(failed)
                with self.assertRaisesRegex(iso_chain.ValidationError, "failed or reordered"):
                    self.verify()

    def test_rejects_a_non_fedora_profile(self):
        _, canonical, digest = iso_chain.load_manifest_bytes(
            json.dumps(ubuntu_manifest_data()).encode()
        )
        self.paths["manifest.json"].write_bytes(canonical)
        self.record["manifest_sha256"] = digest
        self.record["profile"] = "ubuntu"
        self.refresh_record_digests()
        with self.assertRaisesRegex(
            iso_chain.ValidationError, "installation evidence requires a Fedora profile"
        ):
            self.verify()

    def test_accepts_bound_installation_evidence(self):
        self.assertEqual(
            self.verify(),
            (
                "manifest: passed",
                "kickstart: passed",
                "network-config: passed",
                "http-evidence: passed",
                "installation: passed",
                "disk-mutation: passed",
                "disk-only-boot: passed",
                "dhcp-ipv6-filter: absent",
                "same-run: operator-reviewed",
            ),
        )

    def test_rejects_an_installer_failure_marker_in_either_console(self):
        marker = "ISO_CHAIN: failed stage=installer"
        for name in ("install-console.log", "boot-console.log"):
            original = self.paths[name].read_text()
            self.paths[name].write_text(original + f"{marker}\n")
            self.refresh_record_digests()
            with (
                self.subTest(console=name),
                self.assertRaisesRegex(
                    iso_chain.ValidationError, "^console log contains failure evidence$"
                ),
            ):
                self.verify()
            self.paths[name].write_text(original)

    def test_rejects_installer_kickstart_from_another_label(self):
        console = self.paths["install-console.log"].read_text()
        label = iso_chain._volume_id(self.manifest_digest)
        self.paths["install-console.log"].write_text(
            console.replace(label, "ISO_CHAIN_0000000000000000")
        )
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "installer Kickstart evidence"):
            self.verify()

    def test_rejects_replaced_inputs_noncanonical_records_and_false_same_run(self):
        self.paths["ks.cfg"].write_bytes(b"replacement")
        with self.assertRaisesRegex(iso_chain.ValidationError, "replaced"):
            self.verify()
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "Kickstart"):
            self.verify()
        self.setUp()
        self.record["unknown"] = True
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "unknown"):
            self.verify()
        self.setUp()
        self.record["same_run_collection"] = False
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "same-run"):
            self.verify()
        self.setUp()
        self.record["disk_label"] = "private value"
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "disk label") as caught:
            self.verify()
        self.assertNotIn("private value", str(caught.exception))
        self.setUp()
        self.record["version"] = True
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "identity"):
            self.verify()

    def test_rejects_boolean_values_for_integer_result_fields(self):
        for field, value in (
            ("install_exit_status", False),
            ("boot_exit_status", False),
            ("disk_bytes_after", True),
            ("version", True),
        ):
            self.setUp()
            self.result[field] = value
            self.write_result()
            self.refresh_record_digests()
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(iso_chain.ValidationError, "process result"),
            ):
                self.verify()

    def test_rejects_http_result_boot_disk_and_network_false_positives(self):
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ]
        records.insert(0, records.pop(2))
        for index, record in enumerate(records, 1):
            record["index"] = index
        self.write_access(
            [record["path"] for record in records], [record["bytes"] for record in records]
        )
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "order"):
            self.verify()

        self.setUp()
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ]
        records.append(
            {**records[-1], "path": "/profiles/fedora-44/ks.cfg", "index": len(records) + 1}
        )
        self.write_access(
            [record["path"] for record in records], [record["bytes"] for record in records]
        )
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "outside the repository"):
            self.verify()

        self.setUp()
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ]
        records.append({**records[0], "index": len(records) + 1})
        self.write_access(
            [record["path"] for record in records], [record["bytes"] for record in records]
        )
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "exactly one kernel"):
            self.verify()

        self.setUp()
        records = [
            json.loads(line) for line in self.paths["access.jsonl"].read_bytes().splitlines()
        ][:-1]
        self.write_access(
            [record["path"] for record in records], [record["bytes"] for record in records]
        )
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "post-kexec"):
            self.verify()

        self.setUp()
        self.result["install_exit_status"] = 1
        self.write_result()
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "process result"):
            self.verify()

        self.setUp()
        opaque = "untrusted-boot-value"
        self.paths["boot-console.log"].write_text(opaque)
        self.paths["install-console.log"].write_text(
            self.paths["install-console.log"].read_text()
            + f"\ninstalled-boot: passed boot_id={SECOND_ID}\n"
        )
        self.refresh_record_digests()
        with self.assertRaises(iso_chain.ValidationError) as caught:
            self.verify()
        self.assertNotIn(opaque, str(caught.exception))

        self.setUp()
        self.paths["disk-after.sha256"].write_text("a" * 64 + "\n")
        self.result["disk_sha256_after"] = "a" * 64
        self.write_result()
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "disk"):
            self.verify()

        self.setUp()
        with self.assertRaisesRegex(iso_chain.ValidationError, "DHCP or IPv6"):
            self.verify(packet_output=b"forbidden packet")

    def test_parser_exposes_complete_install_evidence_contract(self):
        arguments = ["verify-fedora-install-evidence"]
        for option, name in (
            ("record", "record.json"),
            ("config", "manifest.json"),
            ("kickstart", "ks.cfg"),
            ("install-console-log", "install-console.log"),
            ("boot-console-log", "boot-console.log"),
            ("access-log", "access.jsonl"),
            ("result", "result.json"),
            ("install-pcap", "install.pcap"),
            ("disk-hash-before", "disk-before.sha256"),
            ("disk-hash-after", "disk-after.sha256"),
        ):
            arguments.extend((f"--{option}", str(self.paths[name])))
        self.assertEqual(
            iso_chain.parser().parse_args(arguments).command,
            "verify-fedora-install-evidence",
        )


class RockyInstallEvidenceTests(unittest.TestCase):
    write_access = FedoraInstallEvidenceTests.write_access
    write_result = FedoraInstallEvidenceTests.write_result

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        names = (
            "record.json",
            "manifest.json",
            "install-console.log",
            "boot-console.log",
            "access.jsonl",
            "result.json",
            "install.pcap",
            "boot.pcap",
            "disk-before.sha256",
            "disk-after.sha256",
        )
        self.paths = {name: self.root / name for name in names}
        data = rocky_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        profile = self.manifest.profile("rocky")
        path = iso_chain._profile_kickstart(self.manifest, "rocky")[0].path
        repo = f"inst.repo={self.manifest.source}{profile.repository.path}"
        self.install_lines = [
            "ISO_CHAIN: GRUB optical handoff",
            "[    0.000000] Kernel command line: "
            + " ".join(iso_chain._kernel_arguments(self.manifest, digest, "rocky")),
            "ISO_CHAIN: configuration passed",
            "adapter-match: passed",
            "profile: passed",
            "memory: passed memtotal_mib=8000 memavailable_mib=6000 run_available_bytes=8589934592",
            "disk: passed",
            "media: passed",
            "artifacts: passed",
            "kexec-load: passed",
            "kexec-exec: started",
            (
                "[    1.000000] Kernel command line: inst.text rd.neednet=1 "
                f"inst.ks=cdrom:LABEL={iso_chain._volume_id(digest)}:{path} {repo} console=hvc0"
            ),
            "[ 4000.000000] reboot: Restarting system",
        ]
        self.paths["install-console.log"].write_text("\n".join(self.install_lines) + "\n")
        self.boot_lines = [
            "\x1b[1;1HSLOF booting",
            "Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded",
            "[    0.000000] Linux version 5.14.0",
            "",
            "sys-r1 login: ",
        ]
        self.paths["boot-console.log"].write_text("\n".join(self.boot_lines))
        base = profile.repository.path
        self.requests = [
            (profile.kernel.path, profile.kernel.size, 200),
            (profile.initramfs.path, profile.initramfs.size, 200),
            (profile.repository.treeinfo.path, profile.repository.treeinfo.size, 200),
            (profile.repository.repomd.path, profile.repository.repomd.size, 200),
            (f"{base}/images/install.img", 20, 200),
            (f"{base}/images/updates.img", 7, 404),
            (f"{base}/images/product.img", 7, 404),
            ("/pub/rocky/9.8/AppStream/ppc64le/os/repodata/repomd.xml", 5, 200),
            (f"{base}/Packages/b/bash.rpm", 30, 200),
        ]
        self.write_requests(self.requests)
        self.paths["install.pcap"].write_bytes(b"pcap")
        self.paths["boot.pcap"].write_bytes(b"boot pcap")
        self.paths["disk-before.sha256"].write_text("a" * 64 + "\n")
        self.paths["disk-after.sha256"].write_text("b" * 64 + "\n")
        self.result = {
            "version": 1,
            "qemu_memory_mib": 8192,
            "disk_size_gib": 20,
            "install_timeout_seconds": 14400,
            "boot_timeout_seconds": 3600,
            "install_exit_status": 0,
            "boot_stop": "login-prompt",
            "disk_sha256_before": "a" * 64,
            "disk_sha256_after": "b" * 64,
            "disk_bytes_after": 1234,
        }
        self.write_result()
        self.record = {
            "version": 1,
            "manifest_sha256": digest,
            "profile": "rocky",
            "qemu_memory_mib": 8192,
            "disk_label": "fresh-rocky-disk",
            "evidence_sha256": {},
            "same_run_collection": True,
        }
        self.refresh_record_digests()

    def write_requests(self, requests):
        self.write_access([path for path, _, _ in requests], [size for _, size, _ in requests])
        records = [
            dict(json.loads(line), status=status)
            for line, (_, _, status) in zip(
                self.paths["access.jsonl"].read_bytes().splitlines(), requests, strict=True
            )
        ]
        self.paths["access.jsonl"].write_bytes(
            b"".join(
                json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
                for record in records
            )
        )

    def refresh_record_digests(self):
        mapping = {
            "manifest": "manifest.json",
            "install_console": "install-console.log",
            "boot_console": "boot-console.log",
            "access_log": "access.jsonl",
            "result": "result.json",
            "install_pcap": "install.pcap",
            "boot_pcap": "boot.pcap",
            "disk_before": "disk-before.sha256",
            "disk_after": "disk-after.sha256",
        }
        self.record["evidence_sha256"] = {
            key: hashlib.sha256(self.paths[name].read_bytes()).hexdigest()
            for key, name in mapping.items()
        }
        self.paths["record.json"].write_bytes(
            json.dumps(self.record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )

    def verify(self, packet_output=b""):
        args = SimpleNamespace(
            record=self.paths["record.json"],
            config=self.paths["manifest.json"],
            install_console_log=self.paths["install-console.log"],
            boot_console_log=self.paths["boot-console.log"],
            access_log=self.paths["access.jsonl"],
            result=self.paths["result.json"],
            install_pcap=self.paths["install.pcap"],
            boot_pcap=self.paths["boot.pcap"],
            disk_hash_before=self.paths["disk-before.sha256"],
            disk_hash_after=self.paths["disk-after.sha256"],
        )
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, packet_output, b"")
            return iso_chain.verify_rocky_install_evidence(args)

    def rejects(self, message):
        self.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, message):
            self.verify()
        self.setUp()

    def make_operator(self):
        """Rewrite the fixture as operator media: composed bytes, no login, handoff stop."""
        data = rocky_manifest_data(
            profiles={"rocky": dict(rocky_profile(), operator_kickstart="reboot\n")}
        )
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        path = iso_chain._profile_kickstart(self.manifest, "rocky")[0].path
        lines = list(self.install_lines)
        lines[1] = "[    0.000000] Kernel command line: " + " ".join(
            iso_chain._kernel_arguments(self.manifest, digest, "rocky")
        )
        repo = re.search(r"inst\.repo=\S+", lines[11]).group()
        lines[11] = (
            "[    1.000000] Kernel command line: inst.text rd.neednet=1 "
            f"inst.ks=cdrom:LABEL={iso_chain._volume_id(digest)}:{path} {repo} console=hvc0"
        )
        self.paths["install-console.log"].write_text("\n".join(lines) + "\n")
        self.paths["boot-console.log"].write_text("\n".join(self.boot_lines[:-1]))
        self.result["boot_stop"] = "disk-firmware-load"
        self.write_result()
        self.record["manifest_sha256"] = digest
        self.refresh_record_digests()

    def test_accepts_operator_media_without_login_values_or_a_login_prompt(self):
        self.make_operator()
        lines = self.verify()
        self.assertNotIn("installation: passed", lines)
        self.assertEqual(lines[6], "disk-firmware-load: passed")

    def test_operator_media_keeps_the_handoff_reboot_and_result_requirements(self):
        self.make_operator()
        self.paths["boot-console.log"].write_text("[    0.000000] Linux version 5.14.0\n")
        self.rejects("one disk firmware load")
        self.make_operator()
        self.result["boot_stop"] = "login-prompt"
        self.write_result()
        self.rejects("process result")
        self.make_operator()
        self.paths["install-console.log"].write_text("\n".join(self.install_lines[:-1]) + "\n")
        self.rejects("one reboot")

    def test_derived_media_still_requires_the_login_prompt_and_its_result(self):
        self.paths["boot-console.log"].write_text("\n".join(self.boot_lines[:-1]))
        self.rejects("login prompt")
        self.result["boot_stop"] = "disk-firmware-load"
        self.write_result()
        self.rejects("process result")

    def test_rejects_partial_launcher_records_in_both_boot_modes(self):
        for operator in (False, True):
            for fragment in (slice(1, 2), slice(3, 7)):
                self.setUp()
                if operator:
                    self.make_operator()
                lines = [iso_chain.DISK_FIRMWARE_LOAD, *self.install_lines[fragment]]
                if not operator:
                    lines.append("sys-r1 login: ")
                self.paths["boot-console.log"].write_text("\n".join(lines))
                with self.subTest(operator=operator, fragment=fragment):
                    self.rejects("one disk firmware load")

    def test_rejects_launcher_failures_and_returns_in_all_boot_modes(self):
        for operator in (False, True):
            for poweroff in (False, True):
                with self.subTest(operator=operator, failure_poweroff=poweroff):
                    self.setUp()
                    if operator:
                        self.make_operator()
                    if poweroff:
                        data = json.loads(self.paths["manifest.json"].read_bytes())
                        data["failure_poweroff"] = True
                        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(
                            json.dumps(data).encode()
                        )
                        self.paths["manifest.json"].write_bytes(canonical)
                        install = self.paths["install-console.log"].read_text().splitlines()
                        install[1] = "[    0.000000] Kernel command line: " + " ".join(
                            iso_chain._kernel_arguments(self.manifest, digest, "rocky")
                        )
                        install[11] = "[    1.000000] Kernel command line: " + (
                            iso_chain._installer_command_line(self.manifest, digest, "rocky")
                        )
                        self.paths["install-console.log"].write_text("\n".join(install) + "\n")
                        self.record["manifest_sha256"] = digest
                    positive = self.paths["boot-console.log"].read_text()
                    self.paths["boot-console.log"].write_text(
                        positive + "\nnetwork: guest diagnostic\nkernel-http: failed (guest note)\n"
                    )
                    self.refresh_record_digests()
                    self.verify()
                    for failure in LAUNCHER_FAILURE_RECORDS:
                        for prefix in ("", "[    1.00] iso-chain-launch.sh[123]: "):
                            fragment = "\n".join(prefix + line for line in failure.splitlines())
                            boot = iso_chain.DISK_FIRMWARE_LOAD + "\n" + fragment
                            if not operator:
                                boot += "\nsys-r1 login: "
                            self.paths["boot-console.log"].write_text(boot)
                            self.refresh_record_digests()
                            with self.assertRaisesRegex(
                                iso_chain.ValidationError, "boot console|failure evidence"
                            ):
                                self.verify()

    def test_accepts_bound_unattended_installation_evidence(self):
        self.assertEqual(
            self.verify(),
            (
                "manifest: passed",
                "kickstart: passed",
                "network-config: passed",
                "http-evidence: passed",
                "installation: passed",
                "reboot: passed",
                "disk-mutation: passed",
                "installed-disk-boot: passed",
                "install-dhcp-ipv6-filter: absent",
                "boot-dhcp-ipv6-filter: absent",
                "same-run: operator-reviewed",
            ),
        )

    def test_rejects_keyless_or_non_rocky_manifests(self):
        for data, profile in (
            (rocky_manifest_data(), "rocky"),
            (manifest_data(), "fedora"),
        ):
            _, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
            self.paths["manifest.json"].write_bytes(canonical)
            self.record.update(manifest_sha256=digest, profile=profile)
            with self.subTest(profile=profile):
                self.rejects("requires an unattended Rocky profile")

    def test_rejects_replaced_inputs_and_unchanged_disks(self):
        self.paths["boot.pcap"].write_bytes(b"replacement")
        with self.assertRaisesRegex(iso_chain.ValidationError, "replaced"):
            self.verify()
        self.setUp()
        self.paths["disk-after.sha256"].write_text("a" * 64 + "\n")
        self.result["disk_sha256_after"] = "a" * 64
        self.write_result()
        self.rejects("installation mutation")
        for field, value in (("boot_stop", "timeout"), ("boot_exit_status", 0)):
            self.result.pop("boot_stop")
            self.result[field] = value
            self.write_result()
            with self.subTest(field=field):
                self.rejects("process result")

    def test_rejects_an_installer_failure_marker_in_either_console(self):
        marker = "ISO_CHAIN: failed stage=installer"
        for name, lines in (
            ("install-console.log", [*self.install_lines[:-1], marker, self.install_lines[-1]]),
            ("boot-console.log", [*self.boot_lines[:2], marker, *self.boot_lines[2:]]),
        ):
            self.paths[name].write_text("\n".join(lines) + "\n")
            with self.subTest(console=name):
                self.rejects("console log contains failure evidence")

    def test_rejects_a_marker_that_ends_in_a_power_off(self):
        lines = [*self.install_lines[:-1], "ISO_CHAIN: failed stage=installer"]
        lines.append("[ 4000.000000] reboot: Power down")
        self.paths["install-console.log"].write_text("\n".join(lines) + "\n")
        self.rejects("failure evidence")

    def test_rejects_a_power_off_or_missing_reboot(self):
        restart = self.install_lines[-1]
        for tail in (
            [],
            [restart, restart],
            [restart, "[ 4001.000000] reboot: Power down"],
            ["[ 4000.000000] reboot: Power down"],
        ):
            self.paths["install-console.log"].write_text(
                "\n".join(self.install_lines[:-1] + tail) + "\n"
            )
            with self.subTest(tail=tail):
                self.rejects("one reboot")

    def test_rejects_traffic_outside_baseos_and_appstream_and_repeated_probes(self):
        base = self.manifest.profile("rocky").repository.path
        for extra, message in (
            [("/pub/rocky/9.8/extras/x", 5, 200), "outside the repository"],
            [(f"{base}/images/updates.img", 7, 404), "failed or reordered"],
            [(f"{base}/images/other.img", 7, 404), "failed or reordered"],
        ):
            self.write_requests([*self.requests, extra])
            with self.subTest(extra=extra):
                self.rejects(message)

    def test_rejects_probe_404s_as_the_only_repository_traffic(self):
        self.write_requests(self.requests[:4] + self.requests[5:7])
        self.rejects("lacks post-kexec repository traffic")

    def test_rejects_a_probe_404_before_the_launcher_requests(self):
        self.write_requests([self.requests[5], *self.requests[:5], *self.requests[6:]])
        self.rejects("failed or reordered")

    def test_rejects_launcher_evidence_without_the_unattended_kickstart(self):
        lines = [line for line in self.install_lines if not line.startswith("[    1.0")]
        lines.insert(-1, "[    1.000000] Kernel command line: inst.text console=hvc0")
        self.paths["install-console.log"].write_text("\n".join(lines) + "\n")
        self.rejects("installer Kickstart evidence")

    def test_accepts_kernel_messages_after_the_login_prompt(self):
        self.paths["boot-console.log"].write_text(
            "\n".join(self.boot_lines[:-1])
            + "\r\nsys-r1 login: [   86.426247] block dm-0: the capability attribute"
        )
        self.refresh_record_digests()
        self.assertEqual(self.verify()[7], "installed-disk-boot: passed")

    def test_rejects_a_boot_that_did_not_reach_the_installed_login_from_disk(self):
        handoff = "Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded"
        for lines in (
            [line for line in self.boot_lines if line != handoff],
            [handoff, *self.boot_lines],
            ["ISO_CHAIN: GRUB optical handoff", *self.boot_lines],
            [*self.boot_lines[:-1], "ISO_CHAIN: configuration passed", "sys-r1 login: "],
            self.boot_lines[:-1],
            ["sys-r1 login: ", *self.boot_lines[:-1]],
            [*self.boot_lines[:-1], "other login: "],
        ):
            self.paths["boot-console.log"].write_text("\n".join(lines))
            with self.subTest(lines=lines):
                self.rejects("boot console")

    def test_rejects_dhcp_or_ipv6_in_either_capture(self):
        with self.assertRaisesRegex(iso_chain.ValidationError, "DHCP or IPv6"):
            self.verify(packet_output=b"forbidden packet")

    def test_parser_exposes_the_rocky_install_evidence_contract(self):
        arguments = ["verify-rocky-install-evidence"]
        for option in (
            "record",
            "config",
            "install-console-log",
            "boot-console-log",
            "access-log",
            "result",
            "install-pcap",
            "boot-pcap",
            "disk-hash-before",
            "disk-hash-after",
        ):
            arguments.extend((f"--{option}", "x"))
        self.assertEqual(
            iso_chain.parser().parse_args(arguments).command, "verify-rocky-install-evidence"
        )

    def test_install_manifest_evidence(self):
        factory = rocky_manifest_data

        def effective(**changes):
            return factory(
                **{
                    "install": install_data(
                        timezone="Europe/London",
                        locale="en_GB.UTF-8",
                        keyboard="gb",
                        packages=["tmux"],
                    ),
                    **changes,
                }
            )

        with mock.patch(__name__ + ".rocky_manifest_data", side_effect=effective):
            self.setUp()
        self.assertIsNotNone(self.manifest.install)
        self.assertIn("kickstart: passed", self.verify())
        changed = dataclasses.replace(
            self.manifest,
            install=dataclasses.replace(self.manifest.install, timezone="Asia/Tokyo"),
        )
        with self.assertRaisesRegex(iso_chain.ValidationError, "profile evidence does not match"):
            iso_chain.verify_launcher_log(self.paths["install-console.log"], changed, "rocky")


class UbuntuInstallEvidenceTests(unittest.TestCase):
    write_access = FedoraInstallEvidenceTests.write_access
    write_result = FedoraInstallEvidenceTests.write_result
    write_requests = RockyInstallEvidenceTests.write_requests
    refresh_record_digests = RockyInstallEvidenceTests.refresh_record_digests
    rejects = RockyInstallEvidenceTests.rejects

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        names = (
            "record.json",
            "manifest.json",
            "install-console.log",
            "boot-console.log",
            "access.jsonl",
            "result.json",
            "install.pcap",
            "boot.pcap",
            "disk-before.sha256",
            "disk-after.sha256",
        )
        self.paths = {name: self.root / name for name in names}
        data = ubuntu_manifest_data(ssh_authorized_keys=[KEY], login_user="core")
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        profile = self.manifest.profile("ubuntu")
        handoff = iso_chain._ubuntu_handoff(self.manifest, profile, iso_chain._volume_id(digest))
        self.install_lines = [
            "ISO_CHAIN: GRUB optical handoff",
            "[    0.000000] Kernel command line: "
            + " ".join(iso_chain._kernel_arguments(self.manifest, digest, "ubuntu")),
            "ISO_CHAIN: configuration passed",
            "adapter-match: passed",
            "profile: passed",
            "memory: passed memtotal_mib=8000 memavailable_mib=6000 run_available_bytes=8589934592",
            "disk: passed",
            "media: passed",
            "artifacts: passed",
            "kexec-load: passed",
            "kexec-exec: started",
            "[    0.000000] Kernel command line: " + " ".join(handoff),
            'echo "autoinstall-disk: passed $disk"',
            "autoinstall-disk: passed vda",
            "[  900.000000] reboot: Restarting system",
        ]
        self.paths["install-console.log"].write_text("\n".join(self.install_lines) + "\n")
        self.boot_lines = [
            "Trying to load:  from: /pci@800000020000000/scsi@3 ...   Successfully loaded",
            "[    0.000000] Linux version 7.0.0",
            "sys-r1 login: ",
        ]
        self.paths["boot-console.log"].write_text("\n".join(self.boot_lines))
        self.requests = [
            (profile.kernel.path, profile.kernel.size, 200),
            (profile.initramfs.path, profile.initramfs.size, 200),
            (profile.live_iso.path, profile.live_iso.size, 200),
        ]
        self.write_requests(self.requests)
        self.paths["install.pcap"].write_bytes(b"pcap")
        self.paths["boot.pcap"].write_bytes(b"boot pcap")
        self.paths["disk-before.sha256"].write_text("a" * 64 + "\n")
        self.paths["disk-after.sha256"].write_text("b" * 64 + "\n")
        self.result = {
            "version": 1,
            "qemu_memory_mib": 8192,
            "disk_size_gib": 20,
            "install_timeout_seconds": 14400,
            "boot_timeout_seconds": 3600,
            "install_exit_status": 0,
            "boot_stop": "login-prompt",
            "disk_sha256_before": "a" * 64,
            "disk_sha256_after": "b" * 64,
            "disk_bytes_after": 1234,
        }
        self.write_result()
        self.record = {
            "version": 1,
            "manifest_sha256": digest,
            "profile": "ubuntu",
            "qemu_memory_mib": 8192,
            "disk_label": "fresh-ubuntu-disk",
            "evidence_sha256": {},
            "same_run_collection": True,
        }
        self.refresh_record_digests()

    def verify(self, packet_output=b""):
        args = SimpleNamespace(
            record=self.paths["record.json"],
            config=self.paths["manifest.json"],
            install_console_log=self.paths["install-console.log"],
            boot_console_log=self.paths["boot-console.log"],
            access_log=self.paths["access.jsonl"],
            result=self.paths["result.json"],
            install_pcap=self.paths["install.pcap"],
            boot_pcap=self.paths["boot.pcap"],
            disk_hash_before=self.paths["disk-before.sha256"],
            disk_hash_after=self.paths["disk-after.sha256"],
        )
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, packet_output, b"")
            return iso_chain.verify_ubuntu_install_evidence(args)

    def make_operator(self):
        """Rewrite the fixture as operator media: composed user data, no login, handoff stop."""
        text = "#cloud-config\n" + json.dumps({"autoinstall": {"version": 1}}) + "\n"
        data = ubuntu_manifest_data(
            profiles={"ubuntu": dict(ubuntu_profile(), operator_user_data=text)}
        )
        self.manifest, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        self.paths["manifest.json"].write_bytes(canonical)
        profile = self.manifest.profile("ubuntu")
        handoff = iso_chain._ubuntu_handoff(self.manifest, profile, iso_chain._volume_id(digest))
        lines = list(self.install_lines)
        lines[1] = "[    0.000000] Kernel command line: " + " ".join(
            iso_chain._kernel_arguments(self.manifest, digest, "ubuntu")
        )
        lines[11] = "[    0.000000] Kernel command line: " + " ".join(handoff)
        self.paths["install-console.log"].write_text("\n".join(lines) + "\n")
        self.paths["boot-console.log"].write_text("\n".join(self.boot_lines[:-1]))
        self.result["boot_stop"] = "disk-firmware-load"
        self.write_result()
        self.record["manifest_sha256"] = digest
        self.refresh_record_digests()

    def test_accepts_operator_media_without_login_values_or_a_login_prompt(self):
        self.make_operator()
        lines = self.verify()
        self.assertEqual(lines[1], "user-data: passed")
        self.assertNotIn("installation: passed", lines)
        self.assertEqual(lines[6], "disk-firmware-load: passed")

    def test_operator_media_keeps_the_autoinstall_marker_and_the_handoff(self):
        self.make_operator()
        console = self.paths["install-console.log"].read_text().splitlines()
        self.paths["install-console.log"].write_text(
            "\n".join(line for line in console if "passed vda" not in line) + "\n"
        )
        self.rejects("autoinstall")
        self.make_operator()
        self.paths["boot-console.log"].write_text("[    0.000000] Linux version 7.0.0\n")
        self.rejects("one disk firmware load")

    def test_derived_media_still_requires_the_login_prompt_and_its_result(self):
        self.paths["boot-console.log"].write_text("\n".join(self.boot_lines[:-1]))
        self.rejects("login prompt")
        self.result["boot_stop"] = "disk-firmware-load"
        self.write_result()
        self.rejects("process result")

    def test_accepts_bound_unattended_installation_evidence(self):
        self.assertEqual(
            self.verify(),
            (
                "manifest: passed",
                "user-data: passed",
                "network-config: passed",
                "http-evidence: passed",
                "installation: passed",
                "reboot: passed",
                "disk-mutation: passed",
                "installed-disk-boot: passed",
                "install-dhcp-ipv6-filter: absent",
                "boot-dhcp-ipv6-filter: absent",
                "same-run: operator-reviewed",
            ),
        )

    def test_rejects_keyless_or_non_ubuntu_manifests(self):
        for data, profile in (
            (ubuntu_manifest_data(), "ubuntu"),
            (rocky_manifest_data(ssh_authorized_keys=[KEY], login_user="core"), "rocky"),
        ):
            _, canonical, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
            self.paths["manifest.json"].write_bytes(canonical)
            self.record.update(manifest_sha256=digest, profile=profile)
            with self.subTest(profile=profile):
                self.rejects("requires an unattended Ubuntu profile")

    def test_rejects_traffic_beyond_the_three_pinned_requests(self):
        profile = self.manifest.profile("ubuntu")
        for requests in (
            [*self.requests, ("/ubuntu/dists/resolute/Release", 5, 200)],
            [*self.requests, (profile.live_iso.path, profile.live_iso.size, 200)],
            self.requests[:2],
        ):
            self.write_requests(requests)
            with self.subTest(requests=len(requests)):
                self.rejects("HTTP evidence must be exactly")

    def test_rejects_an_installer_failure_marker_in_either_console(self):
        marker = "ISO_CHAIN: failed stage=installer"
        for name, lines in (
            ("install-console.log", [*self.install_lines[:-1], marker, self.install_lines[-1]]),
            ("boot-console.log", [marker, *self.boot_lines]),
        ):
            self.paths[name].write_text("\n".join(lines) + "\n")
            with self.subTest(console=name):
                self.rejects("console log contains failure evidence")
            self.paths[name].write_text(
                "\n".join(self.install_lines if "install" in name else self.boot_lines) + "\n"
            )

    def test_requires_autoinstall_markers_for_one_disk_after_the_handoff(self):
        marker = "autoinstall-disk: passed vda"
        lines = self.install_lines
        replayed = [*lines[:-1], marker, lines[-1]]
        self.paths["install-console.log"].write_text("\n".join(replayed) + "\n")
        self.refresh_record_digests()
        self.assertEqual(self.verify()[1], "user-data: passed")
        for changed in (
            [line for line in lines if line != marker],
            [*lines[:-1], "autoinstall-disk: passed vdb", lines[-1]],
            [*lines[:10], marker, *[line for line in lines[10:] if line != marker]],
            [line if line != marker else "autoinstall-disk: passed $disk" for line in lines],
        ):
            self.paths["install-console.log"].write_text("\n".join(changed) + "\n")
            with self.subTest(changed=changed):
                self.rejects("autoinstall")

    def test_rejects_a_missing_reboot_unchanged_disk_or_direct_boot(self):
        self.paths["install-console.log"].write_text("\n".join(self.install_lines[:-1]) + "\n")
        self.rejects("one reboot")
        self.paths["disk-after.sha256"].write_text("a" * 64 + "\n")
        self.result["disk_sha256_after"] = "a" * 64
        self.write_result()
        self.rejects("installation mutation")
        self.paths["boot-console.log"].write_text("\n".join(self.boot_lines[1:]))
        self.rejects("boot console")

    def test_rejects_a_keyless_casper_line(self):
        profile = self.manifest.profile("ubuntu")
        lines = list(self.install_lines)
        lines[11] = "[    0.000000] Kernel command line: " + " ".join(
            iso_chain._ubuntu_handoff(self.manifest, profile, None)
        )
        self.paths["install-console.log"].write_text("\n".join(lines) + "\n")
        self.rejects("installer handoff evidence")

    def test_parser_exposes_the_ubuntu_install_evidence_contract(self):
        arguments = ["verify-ubuntu-install-evidence"]
        for option in (
            "record",
            "config",
            "install-console-log",
            "boot-console-log",
            "access-log",
            "result",
            "install-pcap",
            "boot-pcap",
            "disk-hash-before",
            "disk-hash-after",
        ):
            arguments.extend((f"--{option}", "x"))
        self.assertEqual(
            iso_chain.parser().parse_args(arguments).command, "verify-ubuntu-install-evidence"
        )

    def test_install_manifest_evidence(self):
        factory = ubuntu_manifest_data

        def effective(**changes):
            return factory(
                **{
                    "install": install_data(
                        "ubuntu", timezone="Europe/London", locale="en_GB.UTF-8", keyboard="gb"
                    ),
                    **changes,
                }
            )

        with mock.patch(__name__ + ".ubuntu_manifest_data", side_effect=effective):
            self.setUp()
        self.assertIsNotNone(self.manifest.install)
        self.assertIn("user-data: passed", self.verify())
        for field, value in (
            ("timezone", "Asia/Tokyo"),
            ("locale", "en_US.UTF-8"),
            ("keyboard", "us"),
        ):
            changed = dataclasses.replace(
                self.manifest, install=dataclasses.replace(self.manifest.install, **{field: value})
            )
            with self.subTest(field=field), self.assertRaises(iso_chain.ValidationError):
                iso_chain.verify_launcher_log(self.paths["install-console.log"], changed, "ubuntu")


class FTPEvidenceSource:
    """Re-run an evidence class with an FTP source; no refusal names its credential."""

    def setUp(self):
        self.enterContext(mock.patch(f"{__name__}.DEFAULT_SOURCE", FTP_EVIDENCE_SOURCE))
        super().setUp()

    def test_runs_with_an_ftp_source(self):
        self.assertEqual(manifest_data()["source"], FTP_EVIDENCE_SOURCE)

    def assertRaises(self, *args, **kwargs):
        return self._without_credential(super().assertRaises(*args, **kwargs))

    def assertRaisesRegex(self, *args, **kwargs):
        return self._without_credential(super().assertRaisesRegex(*args, **kwargs))

    @contextlib.contextmanager
    def _without_credential(self, context):
        with context as caught:
            yield caught
        for part in FTP_USERINFO.split(":"):
            self.assertNotIn(part, str(caught.exception))


class FTPEvidenceTests(FTPEvidenceSource, EvidenceTests):
    pass


class FTPInstallerEvidenceTests(FTPEvidenceSource, InstallerEvidenceTests):
    pass


class FTPUbuntuEvidenceTests(FTPEvidenceSource, UbuntuEvidenceTests):
    pass


class FTPRockyEvidenceTests(FTPEvidenceSource, RockyEvidenceTests):
    pass


class FTPRHELEvidenceTests(FTPEvidenceSource, RHELEvidenceTests):
    pass


class FTPOpenSUSEEvidenceTests(FTPEvidenceSource, OpenSUSEEvidenceTests):
    pass


class FTPInstallEvidenceTests(unittest.TestCase):
    def case(self, distribution="fedora", source=FTP_EVIDENCE_SOURCE):
        case_type = {
            "fedora": FedoraInstallEvidenceTests,
            "rocky": RockyInstallEvidenceTests,
            "ubuntu": UbuntuInstallEvidenceTests,
        }[distribution]
        case = case_type()
        self.addCleanup(case.doCleanups)
        with mock.patch(f"{__name__}.DEFAULT_SOURCE", source):
            case.setUp()
        requests = [
            json.loads(line) for line in case.paths["access.jsonl"].read_bytes().splitlines()
        ]
        origin = urllib.parse.urlsplit(source)
        username = urllib.parse.unquote_to_bytes(origin.username or "fake-user")
        case.paths["access.jsonl"].write_bytes(
            b"".join(
                b"Tue Oct 27 12:00:00 2026 1 127.0.0.1 "
                + str(record["bytes"]).encode()
                + b" "
                + (origin.path + record["path"]).encode()
                + b" b _ o r "
                + username
                + b" ftp 0 * c\n"
                for record in requests
                if record["status"] == 200
            )
        )
        case.refresh_record_digests()
        return case

    def reject(self, encoded, message="FTP", source=FTP_EVIDENCE_SOURCE):
        case = self.case(source=source)
        case.paths["access.jsonl"].write_bytes(encoded)
        case.refresh_record_digests()
        with (
            mock.patch("scripts.iso_chain.verify_launcher_log") as launcher,
            mock.patch("scripts.iso_chain._verify_capture") as capture,
            self.assertRaisesRegex(iso_chain.ValidationError, message) as caught,
        ):
            case.verify()
        launcher.assert_not_called()
        capture.assert_not_called()
        for secret in ("fake-user", "fake-pass", "private-marker", "127.0.0.1"):
            self.assertNotIn(secret, str(caught.exception))

    def test_accepts_all_three_installation_profiles(self):
        for distribution in ("fedora", "rocky", "ubuntu"):
            with self.subTest(distribution=distribution):
                result = self.case(distribution).verify()
                self.assertIn("ftp-evidence: passed", result)
                self.assertNotIn("http-evidence: passed", result)

    def test_accepts_decoded_printable_account_and_empty_source_path(self):
        source = ftp_source(userinfo="fake%2Buser:fake%2Fpass")
        self.assertIn("ftp-evidence: passed", self.case(source=source).verify())

    def test_refuses_http_records_for_ftp(self):
        self.reject(b'{"method":"GET","path":"/private-marker"}\n')

    def test_refuses_incomplete_upload_ascii_anonymous_and_transformed_transfers(self):
        raw = self.case().paths["access.jsonl"].read_bytes()
        for old, new in (
            (b" * c\n", b" * i\n"),
            (b" b _ o r ", b" a _ o r "),
            (b" b _ o r ", b" b _ i r "),
            (b" b _ o r ", b" b _ o a "),
            (b" b _ o r ", b" b C o r "),
            (b" ftp 0 * ", b" ftp 1 * "),
            (b"fake-user", b"private-marker"),
        ):
            with self.subTest(replacement=new):
                self.reject(raw.replace(old, new, 1))

    def test_refuses_malformed_records_and_private_paths_without_echo(self):
        raw = self.case().paths["access.jsonl"].read_bytes()
        first = raw.splitlines()[0].split()
        mutations = (
            (0, b"Bad"),
            (5, b"-1"),
            (6, b"private-marker"),
            (7, b"0"),
            (7, b"4294967297"),
            (7, b"9" * 5000),
            (8, b"/pub/../private-marker"),
            (8, b"/pub/%2Fprivate-marker"),
            (8, b"/pub/private-marker?secret"),
            (8, ftp_source(location="private-marker/x").encode()),
        )
        for field, value in mutations:
            with self.subTest(field=field, value=value[:20]):
                fields = first.copy()
                fields[field] = value
                self.reject(b" ".join(fields) + b"\n")
        for encoded in (raw[:-1], raw + b"\n", raw.replace(b"\n", b"\r\n"), b"\xff\n"):
            with self.subTest(encoded=encoded[:20]):
                self.reject(encoded)

    def test_refuses_unsupported_decoded_account_bytes(self):
        for username in ("fake%20user", "%C3%A9"):
            with self.subTest(username=username):
                case = self.case(source=ftp_source(userinfo=username + ":fake-pass"))
                self.reject(
                    case.paths["access.jsonl"].read_bytes(),
                    source=case.manifest.source,
                )

    def test_refuses_wrong_prefix_order_size_and_repository(self):
        raw = self.case().paths["access.jsonl"].read_bytes()
        lines = raw.splitlines(keepends=True)
        for encoded in (
            raw.replace(b" /pub/", b" /other/", 1),
            raw.replace(b" /pub/", b" /pub-sibling/", 1),
            b"".join([lines[1], lines[0], *lines[2:]]),
            b"".join(lines[:4]),
            b"".join([*lines[:4], lines[0]]),
            raw.replace(b" 6 ", b" 7 ", 1),
            raw.replace(b"/pub/repository/repodata/primary.xml.gz", b"/pub/private-marker"),
        ):
            with self.subTest(encoded=encoded[:40]):
                self.reject(encoded)

    def test_refuses_extra_ubuntu_transfer(self):
        case = self.case("ubuntu")
        raw = case.paths["access.jsonl"].read_bytes()
        case.paths["access.jsonl"].write_bytes(raw + raw.splitlines(keepends=True)[-1])
        case.refresh_record_digests()
        with self.assertRaisesRegex(iso_chain.ValidationError, "exactly"):
            case.verify()

    def test_accepts_repository_package_filename_characters(self):
        case = self.case()
        path = case.paths["access.jsonl"]
        path.write_bytes(path.read_bytes().replace(b"primary.xml.gz", b"gcc-c++-1^git.ppc64le.rpm"))
        case.refresh_record_digests()
        self.assertIn("ftp-evidence: passed", case.verify())

    def test_cli_refusal_does_not_echo_private_log_fields(self):
        case = self.case()
        case.paths["access.jsonl"].write_bytes(b"fake-user fake-pass private-marker\n")
        case.refresh_record_digests()
        arguments = ["iso-chain", "verify-fedora-install-evidence"]
        for name, path in vars(case.args()).items():
            arguments.extend(("--" + name.replace("_", "-"), str(path)))
        output, errors = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", arguments),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
        ):
            self.assertEqual(iso_chain.main(), 2)
        run.assert_not_called()
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(errors.getvalue(), "error: FTP transfer log has invalid record grammar\n")

    def test_install_help_describes_the_manifest_selected_log(self):
        for distribution in ("fedora", "rocky", "ubuntu"):
            output = io.StringIO()
            with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as caught:
                iso_chain.parser().parse_args([f"verify-{distribution}-install-evidence", "--help"])
            self.assertEqual(caught.exception.code, 0)
            self.assertIn("FTP xferlog", output.getvalue())

    def test_binds_exact_raw_log_bytes(self):
        case = self.case()
        path = case.paths["access.jsonl"]
        path.write_bytes(path.read_bytes().replace(b"12:00:00", b"12:00:01"))
        with self.assertRaisesRegex(iso_chain.ValidationError, "replaced after review"):
            case.verify()

    def test_refuses_xferlog_for_http_manifest(self):
        case = self.case(source=DEFAULT_SOURCE)
        with self.assertRaisesRegex(iso_chain.ValidationError, "invalid JSON"):
            case.verify()


class InspectTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        self.iso = self.root / "result.iso"
        self.iso.write_bytes(b"iso")

    def test_extracts_and_returns_canonical_manifest(self):
        def fake_run(command, check, stdout):
            self.assertTrue(check)
            self.assertIs(stdout, sys.stderr)
            self.assertEqual(
                command[:5], ["xorriso", "-osirrox", "on", "-indev", str(self.iso.resolve())]
            )
            self.assertEqual(command[-2], "/iso-chain/config.json")
            Path(command[-1]).write_text(json.dumps(manifest_data(), indent=2))

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            embedded = iso_chain.inspect_iso(self.iso)
        self.assertEqual(
            embedded, iso_chain.load_manifest_bytes(json.dumps(manifest_data()).encode())[1]
        )

    def test_result_reports_prepared_and_refuses_bound_media(self):
        single = manifest_data(profiles={"fedora": manifest_data()["profiles"]["fedora"]})
        embedded = single

        def fake_run(command, check, stdout):
            Path(command[-1]).write_text(json.dumps(embedded))

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            result = json.loads(iso_chain.inspect_result(self.iso))
            embedded = dict(single, operation_binding="0" * 32)
            with self.assertRaisesRegex(iso_chain.ValidationError, "operation_binding"):
                iso_chain.inspect_result(self.iso)
            embedded = manifest_data(profiles=base_manifest()["profiles"], selected_profile="rocky")
            with self.assertRaisesRegex(iso_chain.ValidationError, "exactly one profile"):
                iso_chain.inspect_result(self.iso)
        self.assertEqual(result["format"], "iso-chain-media-v1")
        self.assertEqual(result["iso_sha256"], hashlib.sha256(b"iso").hexdigest())
        self.assertEqual(result["iso_size"], 3)
        self.assertEqual(
            result["manifest_sha256"],
            iso_chain.load_manifest_bytes(json.dumps(single).encode())[2],
        )
        self.assertNotIn("url", result)
        self.assertNotIn("operation_binding", result)

    def test_rejects_invalid_iso_and_invalid_extraction_without_echoing_input(self):
        with self.assertRaisesRegex(iso_chain.ValidationError, "ISO"):
            iso_chain.inspect_iso(self.root / "missing.iso")

        opaque_value = "untrusted-input"

        def fake_run(command, check, stdout):
            Path(command[-1]).write_text('{"source":"' + opaque_value + '"}')

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run),
            self.assertRaises(iso_chain.ValidationError) as caught,
        ):
            iso_chain.inspect_iso(self.iso)
        self.assertNotIn(opaque_value, str(caught.exception))

    def test_bounds_extracted_manifest_before_revalidation(self):
        def fake_run(command, check, stdout):
            Path(command[-1]).write_bytes(b" " * (iso_chain.MAX_MANIFEST_BYTES + 1))

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run),
            self.assertRaisesRegex(iso_chain.ValidationError, "exceeds 2 MiB"),
        ):
            iso_chain.inspect_iso(self.iso)

    def test_install_digest(self):
        data = rocky_manifest_data(
            login_user="example_user",
            ssh_authorized_keys=[KEY],
            install=install_data(timezone="Europe/London"),
        )

        def fake_run(command, check, stdout):
            Path(command[-1]).write_text(json.dumps(data))

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run):
            canonical = iso_chain.inspect_iso(self.iso)
            result = json.loads(iso_chain.inspect_result(self.iso))
        self.assertEqual(canonical, iso_chain._canonical_bytes(data))
        self.assertEqual(result["manifest_sha256"], hashlib.sha256(canonical).hexdigest())


NETINST_IMAGES = {
    "ppc/ppc64/vmlinuz": b"kernel",
    "ppc/ppc64/initrd.img": b"\xfd7zXZ\x00initramfs",
}


class FedoraSourceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.iso = self.root / "Fedora-Everything-netinst-ppc64le-44.iso"
        self.iso.write_bytes(b"verified Fedora image")
        self.digest = hashlib.sha256(self.iso.read_bytes()).hexdigest()
        self.tree = self.root / "tree"
        (self.tree / "repodata").mkdir(parents=True)
        (self.tree / "repodata/repomd.xml").write_bytes(b"metadata")
        self.write_treeinfo()
        self.output = self.root / "source"
        self.kickstart = self.root / "ks.cfg"
        self.kickstart.write_bytes(b"text\npoweroff\n")
        self.commands = []
        self.images = dict(NETINST_IMAGES)

    def write_treeinfo(self, variant="Everything", omit=None, boot_digest=None):
        checksums = {"images/boot.iso": boot_digest or self.digest}
        checksums.update(
            {path: hashlib.sha256(content).hexdigest() for path, content in NETINST_IMAGES.items()}
        )
        lines = ["[checksums]"]
        lines += [f"{path} = sha256:{digest}" for path, digest in checksums.items() if path != omit]
        lines += [
            "[general]",
            "family = Fedora",
            "version = 44",
            "arch = ppc64le",
            f"variant = {variant}",
            "[images-ppc64le]",
            "kernel = ppc/ppc64/vmlinuz",
            "initrd = ppc/ppc64/initrd.img",
            "[stage2]",
            "mainimage = images/install.img",
        ]
        (self.tree / ".treeinfo").write_text("\n".join(lines) + "\n")

    def args(self, **changes):
        values = {
            "iso": self.iso,
            "iso_sha256": self.digest,
            "tree": self.tree,
            "repository_path": "/pub/fedora-secondary/releases/44/Everything/ppc64le/os",
            "minimum_memory_mib": 4096,
            "kickstart": self.kickstart,
            "output": self.output,
            "json": False,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def fake_run(self, command, **kwargs):
        self.commands.append(command)
        if command[0] == "xorriso":
            Path(command[-1]).write_bytes(self.images[command[-2].lstrip("/")])
        return subprocess.CompletedProcess(command, 0)

    def test_verifies_digest_before_fixed_extraction_and_writes_canonical_profile(self):
        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run):
            iso_chain.prepare_fedora_source(self.args())

        self.assertEqual(
            [command[6] for command in self.commands],
            ["/ppc/ppc64/vmlinuz", "/ppc/ppc64/initrd.img"],
        )
        for command in self.commands:
            self.assertEqual(
                command,
                ["xorriso", "-osirrox", "on", "-indev", mock.ANY, "-extract", mock.ANY, mock.ANY],
            )
            self.assertNotEqual(Path(command[4]), self.iso.resolve())
            self.assertEqual(Path(command[-1]).parent, Path(command[4]).parent)
        profile_bytes = (self.output / "profile.json").read_bytes()
        profile = json.loads(profile_bytes)
        self.assertEqual(
            profile_bytes,
            json.dumps(profile, sort_keys=True, separators=(",", ":")).encode() + b"\n",
        )
        manifest = manifest_data(profiles={"fedora": profile})
        parsed = iso_chain.load_manifest_bytes(json.dumps(manifest).encode())[0].profile("fedora")
        repository = "/pub/fedora-secondary/releases/44/Everything/ppc64le/os"
        for artifact, path in (
            (parsed.kernel, "ppc/ppc64/vmlinuz"),
            (parsed.initramfs, "ppc/ppc64/initrd.img"),
        ):
            self.assertEqual(artifact.path, f"{repository}/{path}")
            self.assertEqual(artifact.size, len(NETINST_IMAGES[path]))
            self.assertEqual(artifact.sha256, hashlib.sha256(NETINST_IMAGES[path]).hexdigest())
        self.assertEqual(
            parsed.repository.path, "/pub/fedora-secondary/releases/44/Everything/ppc64le/os"
        )
        self.assertEqual(
            parsed.repository.treeinfo.sha256,
            hashlib.sha256((self.tree / ".treeinfo").read_bytes()).hexdigest(),
        )
        self.assertEqual(parsed.repository.repomd.sha256, hashlib.sha256(b"metadata").hexdigest())
        self.assertEqual(
            parsed.kickstart.sha256, hashlib.sha256(self.kickstart.read_bytes()).hexdigest()
        )
        self.assertEqual(parsed.minimum_memory_mib, 4096)
        self.assertEqual(
            sorted(path.name for path in self.output.iterdir()), ["profile.json", "profiles"]
        )
        self.assertEqual(
            sorted(path.name for path in (self.output / "profiles/fedora-44").iterdir()),
            ["ks.cfg"],
        )

    def test_accepts_a_server_tree(self):
        self.write_treeinfo(variant="Server")
        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run):
            iso_chain.prepare_fedora_source(self.args())
        self.assertTrue((self.output / "profile.json").is_file())

    def test_rejects_untrusted_tree_metadata_before_extraction(self):
        cases = (
            ({"variant": "Workstation"}, "Everything or Server"),
            ({"omit": "images/boot.iso"}, "metadata"),
            ({"omit": "ppc/ppc64/vmlinuz"}, "metadata"),
            ({"omit": "ppc/ppc64/initrd.img"}, "metadata"),
            ({"boot_digest": "0" * 64}, "boot.iso does not match the netinst ISO"),
        )
        for changes, message in cases:
            self.write_treeinfo(**changes)
            with (
                self.subTest(changes=changes),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                iso_chain.prepare_fedora_source(self.args())
            run.assert_not_called()
            self.assertFalse(self.output.exists())

    def test_rejects_non_sha256_checksum_entries(self):
        treeinfo = self.tree / ".treeinfo"
        treeinfo.write_text(
            treeinfo.read_text().replace(
                "ppc/ppc64/initrd.img = sha256:", "ppc/ppc64/initrd.img = md5:"
            )
        )
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "must be SHA-256"),
        ):
            iso_chain.prepare_fedora_source(self.args())
        run.assert_not_called()

    def test_rejects_an_extracted_image_that_differs_from_treeinfo(self):
        self.images["ppc/ppc64/initrd.img"] = b"tampered"
        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run),
            self.assertRaisesRegex(iso_chain.ValidationError, "does not match .treeinfo"),
        ):
            iso_chain.prepare_fedora_source(self.args())
        self.assertFalse(self.output.exists())

    def test_rejects_unsafe_kickstart_without_publication(self):
        cases = []
        empty = self.root / "empty.ks"
        empty.write_bytes(b"")
        cases.append(empty)
        oversized = self.root / "oversized.ks"
        oversized.write_bytes(b"x" * (1024 * 1024 + 1))
        cases.append(oversized)
        symlink = self.root / "symlink.ks"
        symlink.symlink_to(self.kickstart)
        cases.append(symlink)
        cases.append(self.root / "missing.ks")
        for kickstart in cases:
            with (
                self.subTest(kickstart=kickstart.name),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                self.assertRaises(iso_chain.ValidationError),
            ):
                iso_chain.prepare_fedora_source(self.args(kickstart=kickstart))
            run.assert_not_called()
            self.assertFalse(self.output.exists())

    def test_kickstart_descriptor_survives_path_replacement(self):
        replacement = self.root / "replacement.ks"
        replacement.write_bytes(b"replacement\n")
        original_open = os.open

        def open_and_replace(path, flags, **kwargs):
            descriptor = original_open(path, flags, **kwargs)
            if Path(path) == self.kickstart:
                self.kickstart.unlink()
                self.kickstart.symlink_to(replacement)
            return descriptor

        with (
            mock.patch("scripts.iso_chain.os.open", side_effect=open_and_replace),
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run),
        ):
            iso_chain.prepare_fedora_source(self.args())
        self.assertEqual(
            (self.output / "profiles/fedora-44/ks.cfg").read_bytes(), b"text\npoweroff\n"
        )

    def test_wrong_digest_and_bad_metadata_do_not_extract_or_publish(self):
        self.write_treeinfo(boot_digest="0" * 64)
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "digest"),
        ):
            iso_chain.prepare_fedora_source(self.args(iso_sha256="0" * 64))
        run.assert_not_called()
        self.assertFalse(self.output.exists())
        self.write_treeinfo()

        oversized = b"x" * (len(self.iso.read_bytes()) + 1)
        self.iso.write_bytes(oversized)
        self.write_treeinfo(boot_digest=hashlib.sha256(oversized).hexdigest())
        with (
            mock.patch.object(iso_chain, "MAX_INSTALLER_ISO_BYTES", len(oversized) - 1),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "size"),
        ):
            iso_chain.prepare_fedora_source(
                self.args(iso_sha256=hashlib.sha256(oversized).hexdigest())
            )
        run.assert_not_called()
        self.assertFalse(self.output.exists())
        self.iso.write_bytes(b"verified Fedora image")
        self.write_treeinfo()

        (self.tree / ".treeinfo").write_bytes(b"x" * (64 * 1024 + 1))
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "treeinfo"),
        ):
            iso_chain.prepare_fedora_source(self.args())
        run.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_extracts_the_private_verified_copy_if_the_source_path_changes(self):
        verified = self.iso.read_bytes()

        def replace_source(command, **kwargs):
            if command[0] == "xorriso":
                self.iso.write_bytes(b"replacement")
                extracted = Path(command[4])
                self.assertNotEqual(extracted, self.iso.resolve())
                self.assertEqual(extracted.read_bytes(), verified)
            return self.fake_run(command, **kwargs)

        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=replace_source):
            iso_chain.prepare_fedora_source(self.args())

        self.assertTrue((self.output / "profile.json").is_file())

    def test_publication_race_does_not_replace_destination(self):
        def race(command, **kwargs):
            result = self.fake_run(command, **kwargs)
            if command[-2] == "/ppc/ppc64/initrd.img":
                self.output.mkdir()
                (self.output / "retain").write_text("operator-owned")
            return result

        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=race),
            self.assertRaisesRegex(iso_chain.ValidationError, "appeared"),
        ):
            iso_chain.prepare_fedora_source(self.args())
        self.assertEqual((self.output / "retain").read_text(), "operator-owned")

    def test_parser_exposes_complete_command_contract(self):
        args = iso_chain.parser().parse_args(
            [
                "prepare-fedora-source",
                "--iso",
                str(self.iso),
                "--iso-sha256",
                self.digest,
                "--tree",
                str(self.tree),
                "--repository-path",
                "/pub/fedora/44",
                "--minimum-memory-mib",
                "4096",
                "--kickstart",
                str(self.kickstart),
                "--output",
                str(self.output),
            ]
        )
        self.assertEqual(args.command, "prepare-fedora-source")
        self.assertEqual(args.tree, self.tree)
        self.assertEqual(args.repository_path, "/pub/fedora/44")
        self.assertEqual(args.minimum_memory_mib, 4096)
        self.assertEqual(args.kickstart, self.kickstart)


class RockySourceTests(unittest.TestCase):
    fake_run = FedoraSourceTests.fake_run
    repository = "/pub/rocky/9.8/BaseOS/ppc64le/os"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.iso = self.root / "Rocky-9.8-ppc64le-boot.iso"
        self.iso.write_bytes(b"verified Rocky image")
        self.digest = hashlib.sha256(self.iso.read_bytes()).hexdigest()
        self.tree = self.root / "tree"
        (self.tree / "repodata").mkdir(parents=True)
        (self.tree / "repodata/repomd.xml").write_bytes(b"metadata")
        self.write_treeinfo()
        self.output = self.root / "source"
        self.commands = []
        self.images = dict(NETINST_IMAGES)

    def write_treeinfo(self, family="Rocky Linux", appstream="../../../AppStream/ppc64le/os/"):
        checksums = {"images/boot.iso": self.digest}
        checksums.update(
            {path: hashlib.sha256(content).hexdigest() for path, content in NETINST_IMAGES.items()}
        )
        lines = ["[checksums]", *(f"{path} = sha256:{value}" for path, value in checksums.items())]
        lines += [
            "[general]",
            f"family = {family}",
            "version = 9.8",
            "arch = ppc64le",
            "variant = BaseOS",
            "[images-ppc64le]",
            "kernel = ppc/ppc64/vmlinuz",
            "initrd = ppc/ppc64/initrd.img",
        ]
        if appstream is not None:
            lines += ["[variant-AppStream]", f"repository = {appstream}"]
        (self.tree / ".treeinfo").write_text("\n".join(lines) + "\n")

    def args(self, **changes):
        values = {
            "iso": self.iso,
            "iso_sha256": self.digest,
            "tree": self.tree,
            "repository_path": self.repository,
            "minimum_memory_mib": 3072,
            "output": self.output,
            "json": False,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def test_writes_a_kickstart_free_rocky_profile(self):
        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run):
            iso_chain.prepare_rocky_source(self.args())
        self.assertEqual(
            [command[6] for command in self.commands],
            ["/ppc/ppc64/vmlinuz", "/ppc/ppc64/initrd.img"],
        )
        self.assertEqual([path.name for path in self.output.iterdir()], ["profile.json"])
        profile = json.loads((self.output / "profile.json").read_bytes())
        self.assertNotIn("kickstart", profile)
        manifest = rocky_manifest_data(profiles={"rocky": profile})
        parsed = iso_chain.load_manifest_bytes(json.dumps(manifest).encode())[0].profile("rocky")
        self.assertEqual(parsed.kernel.path, f"{self.repository}/ppc/ppc64/vmlinuz")
        self.assertEqual(
            parsed.initramfs.sha256,
            hashlib.sha256(NETINST_IMAGES["ppc/ppc64/initrd.img"]).hexdigest(),
        )
        self.assertEqual(parsed.repository.repomd.sha256, hashlib.sha256(b"metadata").hexdigest())
        self.assertEqual(parsed.minimum_memory_mib, 3072)

    def test_accepts_the_appstream_path_without_its_trailing_slash(self):
        self.write_treeinfo(appstream="../../../AppStream/ppc64le/os")
        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run):
            iso_chain.prepare_rocky_source(self.args())
        self.assertTrue((self.output / "profile.json").is_file())

    def test_rejects_untrusted_inputs_before_extraction(self):
        cases = (
            ({"family": "Fedora"}, {}, "Rocky treeinfo: expected Rocky Linux 9.8 ppc64le BaseOS"),
            ({"appstream": "../AppStream/"}, {}, "AppStream is not the sibling repository"),
            ({"appstream": "../../../AppStream/ppc64le/os//"}, {}, "AppStream is not the sibling"),
            ({"appstream": None}, {}, "AppStream is not the sibling repository"),
            ({}, {"iso_sha256": "0" * 64}, "boot.iso does not match"),
            ({}, {"repository_path": "/secret/os"}, "must end in /BaseOS/ppc64le/os"),
        )
        for treeinfo, changes, message in cases:
            self.write_treeinfo(**treeinfo)
            with (
                self.subTest(treeinfo=treeinfo, changes=changes),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                self.assertRaisesRegex(iso_chain.ValidationError, message) as error,
            ):
                iso_chain.prepare_rocky_source(self.args(**changes))
            run.assert_not_called()
            self.assertNotIn("secret", str(error.exception))
            self.assertFalse(self.output.exists())

    def test_rejects_an_iso_digest_mismatch_and_an_existing_output(self):
        self.iso.write_bytes(b"other image")
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "Rocky ISO digest does not match"),
        ):
            iso_chain.prepare_rocky_source(self.args())
        run.assert_not_called()
        self.output.mkdir()
        with self.assertRaisesRegex(iso_chain.ValidationError, "output already exists"):
            iso_chain.prepare_rocky_source(self.args())

    def test_parser_accepts_the_command(self):
        args = iso_chain.parser().parse_args(
            [
                "prepare-rocky-source",
                *("--iso", "a.iso", "--iso-sha256", "0" * 64, "--tree", "t"),
                *("--repository-path", self.repository, "--minimum-memory-mib", "3072"),
                *("--output", "out"),
            ]
        )
        self.assertEqual(args.command, "prepare-rocky-source")
        self.assertFalse(hasattr(args, "kickstart"))


class RHELSourceTests(unittest.TestCase):
    fake_run = FedoraSourceTests.fake_run
    repository = "/pub/rhel/9.8/BaseOS/ppc64le/os"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.iso = self.root / "RHEL-9.8-ppc64le-boot.iso"
        self.iso.write_bytes(b"verified RHEL image")
        self.digest = hashlib.sha256(self.iso.read_bytes()).hexdigest()
        self.tree = self.root / "tree"
        (self.tree / "repodata").mkdir(parents=True)
        (self.tree / "repodata/repomd.xml").write_bytes(b"metadata")
        self.write_treeinfo()
        self.output = self.root / "source"
        self.commands = []
        self.images = dict(NETINST_IMAGES)

    def write_treeinfo(self, family="Red Hat Enterprise Linux", version="9.8", variant="BaseOS"):
        checksums = {"images/boot.iso": self.digest}
        checksums.update(
            {path: hashlib.sha256(content).hexdigest() for path, content in NETINST_IMAGES.items()}
        )
        lines = ["[checksums]", *(f"{path} = sha256:{value}" for path, value in checksums.items())]
        lines += [
            "[general]",
            f"family = {family}",
            f"version = {version}",
            "arch = ppc64le",
            f"variant = {variant}",
            "[images-ppc64le]",
            "kernel = ppc/ppc64/vmlinuz",
            "initrd = ppc/ppc64/initrd.img",
        ]
        (self.tree / ".treeinfo").write_text("\n".join(lines) + "\n")

    def args(self, **changes):
        values = {
            "iso": self.iso,
            "iso_sha256": self.digest,
            "digest_source": "mirror-sha256sum",
            "tree": self.tree,
            "repository_path": self.repository,
            "release": "9.8",
            "minimum_memory_mib": 3072,
            "output": self.output,
            "json": False,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def test_writes_a_kickstart_free_rhel_profile_for_every_release(self):
        for release in iso_chain.RHEL_RELEASES:
            output = self.root / f"source-{release}"
            self.write_treeinfo(version=release)
            with (
                self.subTest(release=release),
                mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run),
                contextlib.redirect_stdout(io.StringIO()) as stdout,
            ):
                iso_chain.prepare_rhel_source(self.args(release=release, output=output))
            self.assertEqual(stdout.getvalue(), "digest-source: mirror-sha256sum\n")
            self.assertEqual([path.name for path in output.iterdir()], ["profile.json"])
            profile = json.loads((output / "profile.json").read_bytes())
            self.assertEqual((profile["distribution"], profile["release"]), ("rhel", release))
            self.assertNotIn("kickstart", profile)
            self.assertNotIn("digest_source", profile)
            manifest = rhel_manifest_data(profiles={"rhel": profile})
            parsed = iso_chain.load_manifest_bytes(json.dumps(manifest).encode())[0].profile("rhel")
            self.assertEqual(parsed.kernel.path, f"{self.repository}/ppc/ppc64/vmlinuz")
            self.assertEqual(
                parsed.repository.repomd.sha256, hashlib.sha256(b"metadata").hexdigest()
            )
            self.assertEqual(parsed.minimum_memory_mib, 3072)
        self.assertEqual(
            [command[6] for command in self.commands[:2]],
            ["/ppc/ppc64/vmlinuz", "/ppc/ppc64/initrd.img"],
        )

    def test_requires_no_appstream_variant_section(self):
        self.assertNotIn("variant-AppStream", (self.tree / ".treeinfo").read_text())
        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            iso_chain.prepare_rhel_source(self.args())
        self.assertTrue((self.output / "profile.json").is_file())

    def test_rejects_arguments_before_reading_any_path(self):
        cases = (
            {"digest_source": "signed"},
            {"digest_source": ""},
            {"release": "9.9"},
            {"release": "10.4"},
            {"release": "9"},
            {"iso_sha256": "A" * 64},
            {"iso_sha256": "0" * 63},
            {"repository_path": "/secret/os"},
            {"minimum_memory_mib": 0},
            {"minimum_memory_mib": 65537},
            {"iso": self.root / "missing.iso", "digest_source": "signed"},
            {"tree": self.root / "missing-tree", "release": "9.9"},
        )
        for changes in cases:
            with (
                self.subTest(changes=changes),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                mock.patch("scripts.iso_chain._regular_file") as regular,
                mock.patch("scripts.iso_chain._path") as path,
                self.assertRaises(iso_chain.ValidationError) as error,
            ):
                iso_chain.prepare_rhel_source(self.args(**changes))
            run.assert_not_called()
            regular.assert_not_called()
            path.assert_not_called()
            self.assertNotIn("secret", str(error.exception))
            self.assertFalse(self.output.exists())

    def test_rejects_untrusted_treeinfo_before_extraction(self):
        cases = (
            ({"family": "Rocky Linux"}, {}, "RHEL treeinfo: expected Red Hat Enterprise Linux 9.8"),
            ({"family": "Fedora"}, {}, "RHEL treeinfo: expected"),
            ({"version": "9.7"}, {}, "RHEL treeinfo: expected Red Hat Enterprise Linux 9.8"),
            ({"variant": "AppStream"}, {}, "RHEL treeinfo: expected"),
            ({}, {"iso_sha256": "0" * 64}, "boot.iso does not match"),
        )
        for treeinfo, changes, message in cases:
            self.write_treeinfo(**treeinfo)
            with (
                self.subTest(treeinfo=treeinfo, changes=changes),
                mock.patch("scripts.iso_chain.subprocess.run") as run,
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                iso_chain.prepare_rhel_source(self.args(**changes))
            run.assert_not_called()
            self.assertFalse(self.output.exists())

    def test_rejects_an_iso_digest_mismatch_and_an_existing_output(self):
        self.iso.write_bytes(b"other image")
        with (
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "RHEL ISO digest does not match"),
        ):
            iso_chain.prepare_rhel_source(self.args())
        run.assert_not_called()
        self.output.mkdir()
        with self.assertRaisesRegex(iso_chain.ValidationError, "output already exists"):
            iso_chain.prepare_rhel_source(self.args())

    def test_rejects_an_extracted_image_that_differs_from_treeinfo(self):
        self.images["ppc/ppc64/vmlinuz"] = b"tampered"
        with (
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run),
            self.assertRaisesRegex(iso_chain.ValidationError, "extracted RHEL image"),
        ):
            iso_chain.prepare_rhel_source(self.args())
        self.assertFalse(self.output.exists())

    def test_parser_requires_the_digest_source_and_release(self):
        base = [
            "prepare-rhel-source",
            *("--iso", "a.iso", "--iso-sha256", "0" * 64, "--tree", "t"),
            *("--repository-path", self.repository, "--minimum-memory-mib", "3072"),
            *("--output", "out"),
        ]
        args = iso_chain.parser().parse_args(
            [*base, "--digest-source", "mirror-sha256sum", "--release", "10.2"]
        )
        self.assertEqual(args.command, "prepare-rhel-source")
        self.assertEqual((args.digest_source, args.release), ("mirror-sha256sum", "10.2"))
        self.assertFalse(hasattr(args, "kickstart"))
        for missing in (["--release", "9.8"], ["--digest-source", "mirror-sha256sum"]):
            with (
                self.subTest(missing=missing),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as exited,
            ):
                iso_chain.parser().parse_args([*base, *missing])
            self.assertEqual(exited.exception.code, 2)


class OpenSUSESourceTests(unittest.TestCase):
    repository = "/distribution/leap/15.6/repo/oss"

    def setUp(self):
        self.files = {
            "media.1/products": iso_chain.OPENSUSE_PRODUCTS,
            "boot/ppc64le/linux": b"kernel",
            "boot/ppc64le/initrd": b"initramfs",
        }
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tree = self.root / "tree"
        for relative, content in self.files.items():
            (self.tree / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / relative).write_bytes(content)
        self.checksums = self.root / "CHECKSUMS"
        self.write_checksums()
        self.output = self.root / "source"

    def write_checksums(self, *, skip=(), extra=(), upper=False, spaces="  ", products=None):
        lines = []
        files = {**self.files, "media.1/products": products or self.files["media.1/products"]}
        for relative, content in files.items():
            if relative in skip:
                continue
            digest = hashlib.sha256(content).hexdigest()
            lines.append(f"{digest.upper() if upper else digest}{spaces}{relative}")
        lines += ["", f"{'1' * 64}  boot/other", *extra]
        self.checksums.write_text("\n".join(lines) + "\n")

    def args(self, **changes):
        values = {
            "checksums": self.checksums,
            "tree": self.tree,
            "repository_path": self.repository,
            "minimum_memory_mib": 4096,
            "output": self.output,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def test_writes_an_opensuse_profile(self):
        with mock.patch("scripts.iso_chain.subprocess.run") as run:
            iso_chain.prepare_opensuse_source(self.args())
        run.assert_not_called()
        self.assertEqual([path.name for path in self.output.iterdir()], ["profile.json"])
        profile = json.loads((self.output / "profile.json").read_bytes())
        base = self.repository
        self.assertEqual(
            profile,
            {
                "distribution": "opensuse",
                "release": "15.6",
                "kernel": {
                    "path": f"{base}/boot/ppc64le/linux",
                    "size": 6,
                    "sha256": hashlib.sha256(b"kernel").hexdigest(),
                },
                "initramfs": {
                    "path": f"{base}/boot/ppc64le/initrd",
                    "size": 9,
                    "sha256": hashlib.sha256(b"initramfs").hexdigest(),
                },
                "repository": {"path": base},
                "minimum_memory_mib": 4096,
            },
        )
        manifest = opensuse_manifest_data(profiles={"opensuse": profile})
        parsed = iso_chain.load_manifest_bytes(json.dumps(manifest).encode())[0].profile("opensuse")
        self.assertIsNone(parsed.repository.treeinfo)

    def test_rejects_untrusted_inputs_without_leaving_output(self):
        def tamper(relative, content):
            (self.tree / relative).write_bytes(content)

        def products_15_5():
            products = b"/ openSUSE-Leap 15.5-1\n"
            tamper("media.1/products", products)
            self.write_checksums(products=products)

        cases = (
            ("one space", lambda: self.write_checksums(spaces=" "), "malformed or repeated"),
            ("upper case", lambda: self.write_checksums(upper=True), "malformed or repeated"),
            (
                "repeat",
                lambda: self.write_checksums(extra=[f"{'2' * 64}  boot/other"]),
                "malformed or repeated",
            ),
            (
                "missing entry",
                lambda: self.write_checksums(skip=("boot/ppc64le/initrd",)),
                "openSUSE CHECKSUMS: missing a boot or product entry",
            ),
            (
                "oversized",
                lambda: self.checksums.write_bytes(b"\n" * (2**20 + 1)),
                "CHECKSUMS: exceeds",
            ),
            (
                "modified kernel",
                lambda: tamper("boot/ppc64le/linux", b"kerneL"),
                "openSUSE tree: boot/ppc64le/linux does not match CHECKSUMS",
            ),
            (
                "missing initrd",
                lambda: (self.tree / "boot/ppc64le/initrd").unlink(),
                "openSUSE tree boot/ppc64le/initrd: unavailable",
            ),
            (
                "wrong products digest",
                lambda: self.write_checksums(products=b"/ openSUSE-Leap 15.6-2\n"),
                "openSUSE tree: not the Leap 15.6 repository",
            ),
            ("wrong release", products_15_5, "openSUSE tree: not the Leap 15.6 repository"),
        )
        for name, mutate, message in cases:
            with self.subTest(name):
                self.setUp()
                mutate()
                with (
                    mock.patch("scripts.iso_chain.subprocess.run") as run,
                    self.assertRaisesRegex(iso_chain.ValidationError, message),
                ):
                    iso_chain.prepare_opensuse_source(self.args())
                run.assert_not_called()
                self.assertFalse(self.output.exists())

    def test_rejects_arguments_before_reading_the_tree(self):
        cases = (
            {"repository_path": "/secret//oss"},
            {"minimum_memory_mib": 0},
            {"minimum_memory_mib": 65537},
            {"checksums": self.root / "absent"},
            {"tree": self.root / "absent"},
        )
        for changes in cases:
            with (
                self.subTest(changes=changes),
                mock.patch("scripts.iso_chain._bounded_file") as read,
                self.assertRaises(iso_chain.ValidationError) as error,
            ):
                iso_chain.prepare_opensuse_source(self.args(**changes))
            read.assert_not_called()
            self.assertNotIn("secret", str(error.exception))
            self.assertFalse(self.output.exists())

    def test_rejects_an_existing_output(self):
        self.output.mkdir()
        with (
            mock.patch("scripts.iso_chain._bounded_file") as read,
            self.assertRaisesRegex(iso_chain.ValidationError, "output already exists"),
        ):
            iso_chain.prepare_opensuse_source(self.args())
        read.assert_not_called()

    def test_parser_dispatches(self):
        argv = [
            "prepare-opensuse-source",
            *("--checksums", str(self.checksums), "--tree", str(self.tree)),
            *("--repository-path", self.repository, "--minimum-memory-mib", "4096"),
            *("--output", str(self.output)),
        ]
        self.assertEqual(iso_chain.parser().parse_args(argv).command, "prepare-opensuse-source")
        with mock.patch.object(sys, "argv", ["iso_chain.py", *argv]):
            self.assertEqual(iso_chain.main(), 0)
        self.assertTrue((self.output / "profile.json").is_file())


class UbuntuSourceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.iso = self.root / "ubuntu-26.04.1-live-server-ppc64el.iso"
        self.iso.write_bytes(b"verified Ubuntu image")
        self.digest = hashlib.sha256(self.iso.read_bytes()).hexdigest()
        self.output = self.root / "source"
        self.commands = []
        self.members = {
            "/.disk/info": (
                b'Ubuntu-Server 26.04.1 LTS "Resolute Raccoon" - Release ppc64el (20260826)\n'
            ),
            "/casper/vmlinux": b"kernel",
            "/casper/initrd": b"initramfs",
        }

    def args(self, **changes):
        values = {
            "iso": self.iso,
            "iso_sha256": self.digest,
            "release_path": "/ubuntu/releases/26.04.1/release",
            "minimum_memory_mib": 4096,
            "output": self.output,
            "json": False,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def fake_run(self, command, **kwargs):
        self.commands.append(command)
        Path(command[7]).write_bytes(self.members[command[6]])
        return subprocess.CompletedProcess(command, 0)

    def prepare(self, **changes):
        with mock.patch("scripts.iso_chain.subprocess.run", side_effect=self.fake_run):
            iso_chain.prepare_ubuntu_source(self.args(**changes))

    def test_verifies_digest_then_extracts_and_writes_canonical_profile(self):
        self.prepare()
        self.assertEqual(
            [command[6] for command in self.commands],
            ["/.disk/info", "/casper/vmlinux", "/casper/initrd"],
        )
        for command in self.commands:
            self.assertEqual(
                command,
                ["xorriso", "-osirrox", "on", "-indev", mock.ANY, "-extract", mock.ANY, mock.ANY],
            )
            self.assertNotEqual(Path(command[4]), self.iso.resolve())
        profile_bytes = (self.output / "profile.json").read_bytes()
        profile = json.loads(profile_bytes)
        self.assertEqual(
            profile_bytes,
            json.dumps(profile, sort_keys=True, separators=(",", ":")).encode() + b"\n",
        )
        data = manifest_data(profiles={"ubuntu": profile}, selected_profile="ubuntu")
        parsed = iso_chain.load_manifest_bytes(json.dumps(data).encode())[0].profile("ubuntu")
        release = "/ubuntu/releases/26.04.1/release"
        for artifact, path, content in (
            (parsed.kernel, "netboot/ppc64el/linux", b"kernel"),
            (parsed.initramfs, "netboot/ppc64el/initrd", b"initramfs"),
        ):
            self.assertEqual(artifact.path, f"{release}/{path}")
            self.assertEqual(artifact.size, len(content))
            self.assertEqual(artifact.sha256, hashlib.sha256(content).hexdigest())
            self.assertEqual((self.output / path).read_bytes(), content)
        self.assertEqual(
            parsed.live_iso,
            iso_chain.Artifact(
                f"{release}/ubuntu-26.04.1-live-server-ppc64el.iso",
                len(b"verified Ubuntu image"),
                self.digest,
            ),
        )
        self.assertEqual(parsed.minimum_memory_mib, 4096)
        self.assertEqual(
            sorted(path.name for path in self.output.iterdir()), ["netboot", "profile.json"]
        )
        self.assertEqual(
            sorted(path.name for path in (self.output / "netboot/ppc64el").iterdir()),
            ["initrd", "linux"],
        )

    def test_wrong_digest_does_not_extract_or_publish(self):
        with self.assertRaisesRegex(iso_chain.ValidationError, "digest does not match"):
            self.prepare(iso_sha256="0" * 64)
        self.assertEqual(self.commands, [])
        self.assertFalse(self.output.exists())

    def test_rejects_wrong_release_or_oversized_disk_info(self):
        for info in (
            b'Ubuntu-Server 24.04.5 LTS "Noble Numbat" - Release ppc64el (20260101)\n',
            b'Ubuntu-Server 26.04.1 LTS "Resolute Raccoon" - Release arm64 (20260826)\n',
            b"x" * 4097,
        ):
            self.members["/.disk/info"] = info
            with self.subTest(info=info[:30]), self.assertRaises(iso_chain.ValidationError):
                self.prepare()
            self.assertFalse(self.output.exists())

    def test_existing_output_is_refused_before_copy(self):
        self.output.mkdir()
        with self.assertRaisesRegex(iso_chain.ValidationError, "already exists"):
            self.prepare()
        self.assertEqual(self.commands, [])

    def test_parser_exposes_complete_command_contract(self):
        args = iso_chain.parser().parse_args(
            [
                "prepare-ubuntu-source",
                "--iso",
                str(self.iso),
                "--iso-sha256",
                self.digest,
                "--release-path",
                "/ubuntu/releases/26.04.1/release",
                "--minimum-memory-mib",
                "4096",
                "--output",
                str(self.output),
            ]
        )
        self.assertEqual(args.command, "prepare-ubuntu-source")
        self.assertEqual(args.iso, self.iso)
        self.assertEqual(args.release_path, "/ubuntu/releases/26.04.1/release")
        self.assertEqual(args.minimum_memory_mib, 4096)
        self.assertEqual(args.output, self.output)


class SourceServerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tree = self.root / "tree"
        (self.tree / "repository/repodata").mkdir(parents=True)
        (self.tree / "repository/repodata/repomd.xml").write_bytes(b"metadata")
        self.log = self.root / "access.jsonl"

    def test_serves_files_and_writes_canonical_privacy_safe_records(self):
        outside = self.root / "outside"
        outside.write_text("secret")
        (self.tree / "escape").symlink_to(outside)
        server = iso_chain._source_server(self.tree, "127.0.0.1", 0, self.log)
        self.assertNotIsInstance(server, iso_chain.http.server.ThreadingHTTPServer)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/repository/repodata/repomd.xml", timeout=5
        ) as response:
            self.assertEqual(response.read(), b"metadata")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/missing", timeout=5)
        caught.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/escape", timeout=5)
        caught.exception.close()
        server.shutdown()
        thread.join(5)

        lines = self.log.read_bytes().splitlines(keepends=True)
        records = [json.loads(line) for line in lines]
        self.assertEqual([record["index"] for record in records], [1, 2, 3])
        self.assertEqual(records[0]["path"], "/repository/repodata/repomd.xml")
        self.assertEqual(records[0]["status"], 200)
        self.assertEqual(records[0]["bytes"], 8)
        self.assertEqual(records[1]["status"], 404)
        self.assertEqual(records[2]["status"], 404)
        for line, record in zip(lines, records, strict=True):
            self.assertEqual(
                line,
                json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n",
            )
            self.assertEqual(set(record), {"method", "path", "status", "bytes", "index"})
        self.assertNotIn(b"127.0.0.1", self.log.read_bytes())

    def test_rejects_existing_log_and_symlink_escape(self):
        self.log.write_text("retain\n")
        with self.assertRaisesRegex(iso_chain.ValidationError, "access log"):
            iso_chain._source_server(self.tree, "127.0.0.1", 0, self.log)
        self.assertEqual(self.log.read_text(), "retain\n")

    def test_parser_exposes_server_contract(self):
        args = iso_chain.parser().parse_args(
            [
                "serve-source",
                "--directory",
                str(self.tree),
                "--bind",
                "127.0.0.1",
                "--port",
                "8000",
                "--access-log",
                str(self.log),
            ]
        )
        self.assertEqual(args.command, "serve-source")
        self.assertEqual(args.port, 8000)


def external_manifest_data(source):
    def pin(path, size):
        return {
            "path": path,
            "size": size,
            "sha256": hashlib.sha256(bytes([size]) * size).hexdigest(),
        }

    def digest(size):
        return {"size": size, "sha256": hashlib.sha256(bytes([size]) * size).hexdigest()}

    profile = {
        **manifest_data()["profiles"]["fedora"],
        "kernel": pin("/repository/ppc/ppc64/vmlinuz", 6),
        "initramfs": pin("/repository/ppc/ppc64/initrd.img", 9),
        "repository": {"path": "/repository", "treeinfo": digest(10), "repomd": digest(11)},
        "kickstart": pin("/profiles/fedora-44/ks.cfg", 12),
    }
    return manifest_data(source=source, profiles={"fedora": profile})


def external_manifest(source):
    return iso_chain.load_manifest_bytes(json.dumps(external_manifest_data(source)).encode())[0]


class ExternalSourceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tree = self.root / "tree"
        for path, size in (
            ("repository/ppc/ppc64/vmlinuz", 6),
            ("repository/ppc/ppc64/initrd.img", 9),
            ("repository/.treeinfo", 10),
            ("repository/repodata/repomd.xml", 11),
        ):
            target = self.tree / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bytes([size]) * size)
        self.log = self.root / "access.jsonl"
        self.server = iso_chain._source_server(self.tree, "127.0.0.1", 0, self.log)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def manifest(self):
        return external_manifest(f"http://127.0.0.1:{self.server.server_address[1]}")

    def test_validates_declared_artifacts(self):
        result = iso_chain.validate_external_source(self.manifest(), "fedora", 5)
        self.assertEqual(
            [item["path"] for item in result],
            [
                "/repository/ppc/ppc64/vmlinuz",
                "/repository/ppc/ppc64/initrd.img",
                "/repository/.treeinfo",
                "/repository/repodata/repomd.xml",
            ],
        )

    def test_validates_ubuntu_artifacts(self):
        for path, size in (
            ("ubuntu/netboot/ppc64el/linux", 6),
            ("ubuntu/netboot/ppc64el/initrd", 9),
            ("ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso", 13),
        ):
            target = self.tree / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bytes([size]) * size)
        profile = ubuntu_profile()
        for name, size in (("kernel", 6), ("initramfs", 9), ("live_iso", 13)):
            profile[name]["sha256"] = hashlib.sha256(bytes([size]) * size).hexdigest()
        manifest = iso_chain.load_manifest_bytes(
            json.dumps(
                ubuntu_manifest_data(
                    source=f"http://127.0.0.1:{self.server.server_address[1]}",
                    profiles={"ubuntu": profile},
                )
            ).encode()
        )[0]
        result = iso_chain.validate_external_source(manifest, "ubuntu", 5)
        self.assertEqual(
            [item["path"] for item in result],
            [
                "/ubuntu/netboot/ppc64el/linux",
                "/ubuntu/netboot/ppc64el/initrd",
                "/ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso",
            ],
        )

    def test_rejects_digest_mismatch(self):
        manifest = self.manifest()
        with self.assertRaisesRegex(iso_chain.ValidationError, "does not match"):
            iso_chain.validate_external_source(
                dataclasses.replace(
                    manifest,
                    profiles=(
                        (
                            "fedora",
                            dataclasses.replace(
                                manifest.profile("fedora"),
                                repository=dataclasses.replace(
                                    manifest.profile("fedora").repository,
                                    treeinfo=dataclasses.replace(
                                        manifest.profile("fedora").repository.treeinfo,
                                        sha256="0" * 64,
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
                "fedora",
                5,
            )

    def test_rejects_size_mismatch(self):
        manifest = self.manifest()
        profile = manifest.profile("fedora")
        with self.assertRaisesRegex(iso_chain.ValidationError, "does not match"):
            iso_chain.validate_external_source(
                dataclasses.replace(
                    manifest,
                    profiles=(
                        (
                            "fedora",
                            dataclasses.replace(
                                profile,
                                repository=dataclasses.replace(
                                    profile.repository,
                                    treeinfo=dataclasses.replace(
                                        profile.repository.treeinfo, size=11
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
                "fedora",
                5,
            )

    def test_parser_exposes_external_contract(self):
        args = iso_chain.parser().parse_args(
            ["validate-external-source", "--config", "manifest.json", "--profile", "fedora"]
        )
        self.assertEqual(args.command, "validate-external-source")
        self.assertEqual(args.timeout_seconds, 30)


class ExternalFTPSourceTests(unittest.TestCase):
    SOURCE = ftp_source("fake-user:fake%2Fpass", "mirror.example:2121/pub")
    FEDORA = (
        ("repository/ppc/ppc64/vmlinuz", 6),
        ("repository/ppc/ppc64/initrd.img", 9),
        ("repository/.treeinfo", 10),
        ("repository/repodata/repomd.xml", 11),
    )

    def setUp(self):
        self.files = {}
        self.logins = []
        self.login_error = None
        test = self

        class FakeFTP:
            # The urllib.request.ftpwrapper surface that FTPHandler.connect_ftp drives.
            keepalive = False

            def __init__(self, user, passwd, host, port, dirs, timeout, persistent=True):
                if test.login_error is not None:
                    raise test.login_error
                test.logins.append((user, passwd, host, port, tuple(dirs), timeout))
                self.dirs = tuple(dirs)

            def retrfile(self, file, kind):
                data = test.files[(self.dirs, file)]
                return io.BytesIO(data), len(data)

            def close(self):
                pass

        self.enterContext(mock.patch("urllib.request.ftpwrapper", FakeFTP))
        self.enterContext(mock.patch("socket.gethostbyname", return_value="192.0.2.1"))
        self.serve(self.FEDORA)

    def serve(self, files):
        for path, size in files:
            *dirs, name = ("pub/" + path).split("/")
            self.files[(tuple(dirs), name)] = bytes([size]) * size

    def check(self, source=SOURCE, timeout=5):
        return iso_chain.validate_external_source(external_manifest(source), "fedora", timeout)

    def test_fetches_each_artifact_with_the_decoded_login(self):
        result = self.check()
        self.assertEqual(
            [(item["path"], item["size"]) for item in result],
            [("/" + path, size) for path, size in self.FEDORA],
        )
        self.assertEqual(
            self.logins[0],
            ("fake-user", "fake/pass", "192.0.2.1", 2121, ("pub", "repository", "ppc", "ppc64"), 5),
        )
        self.assertEqual(len(self.logins), 4)

    def test_fetches_ubuntu_artifacts(self):
        files = (
            ("ubuntu/netboot/ppc64el/linux", 6),
            ("ubuntu/netboot/ppc64el/initrd", 9),
            ("ubuntu/ubuntu-26.04.1-live-server-ppc64el.iso", 13),
        )
        self.serve(files)
        profile = ubuntu_profile()
        for name, size in (("kernel", 6), ("initramfs", 9), ("live_iso", 13)):
            profile[name]["sha256"] = hashlib.sha256(bytes([size]) * size).hexdigest()
        manifest = iso_chain.load_manifest_bytes(
            json.dumps(
                ubuntu_manifest_data(source=self.SOURCE, profiles={"ubuntu": profile})
            ).encode()
        )[0]
        result = iso_chain.validate_external_source(manifest, "ubuntu", 5)
        self.assertEqual([item["path"] for item in result], ["/" + path for path, _ in files])

    def test_ignores_an_ftp_proxy(self):
        with mock.patch.dict(os.environ, {"ftp_proxy": "http://127.0.0.1:9"}):
            self.check()
        self.assertEqual(len(self.logins), 4)

    def test_refusals_name_no_part_of_the_credential(self):
        repomd = self.FEDORA[3][0]
        cases = (
            ("login", None, "request failed"),
            ("short", (repomd, 10), "does not match"),
            ("oversize", (repomd, 12), "exceeds the manifest size"),
            ("digest", (repomd, 11), "does not match"),
        )
        for name, served, message in cases:
            self.serve(self.FEDORA)
            self.login_error = None
            if name == "login":
                self.login_error = ftplib.error_perm("530 Login incorrect for fake-user")
            else:
                self.serve((served,))
            if name == "digest":
                self.files[(("pub", "repository", "repodata"), "repomd.xml")] = b"\0" * 11
            with (
                self.subTest(name),
                self.assertRaisesRegex(iso_chain.ValidationError, message) as e,
            ):
                self.check()
            for part in ("fake", "%2F", "pass"):
                self.assertNotIn(part, str(e.exception))

    def test_refuses_userinfo_urllib_cannot_send_before_connecting(self):
        for userinfo, message in (
            ("fake-user:fake%FF", "must decode as UTF-8"),
            ("fake%3Auser:fake-pass", "escaped colon"),
        ):
            with (
                self.subTest(message),
                self.assertRaisesRegex(iso_chain.ValidationError, message) as caught,
            ):
                self.check(ftp_source(userinfo))
            self.assertNotIn("fake", str(caught.exception))
        self.assertEqual(self.logins, [])

    def test_keeps_escaped_separators_in_the_password(self):
        self.check(ftp_source("fake%40user:fake%3Apass%40", "mirror.example:2121/pub"))
        self.assertEqual(self.logins[0][:2], ("fake@user", "fake:pass@"))

    def test_command_output_names_no_part_of_the_credential(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = root / "manifest.json"
        config.write_text(json.dumps(external_manifest_data(self.SOURCE)))
        self.login_error = ftplib.error_perm("530 Login incorrect for fake-user")
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = ["iso_chain", "validate-external-source", "--config", str(config)]
        with (
            mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            self.assertEqual(iso_chain.main(), 2)
        self.assertEqual(stderr.getvalue(), "error: external source request failed\n")
        self.assertNotIn("fake", stdout.getvalue() + stderr.getvalue())


class ExternalMirrorOptInTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("ISO_CHAIN_EXTERNAL_MIRROR")
        and os.environ.get("ISO_CHAIN_EXTERNAL_MANIFEST"),
        "set ISO_CHAIN_EXTERNAL_MIRROR and ISO_CHAIN_EXTERNAL_MANIFEST to run",
    )
    def test_explicit_mirror_has_no_fallback(self):
        manifest, _, _ = iso_chain.load_manifest(Path(os.environ["ISO_CHAIN_EXTERNAL_MANIFEST"]))
        mirror = iso_chain._validate_source(os.environ["ISO_CHAIN_EXTERNAL_MIRROR"])
        manifest = dataclasses.replace(manifest, source=mirror)
        result = iso_chain.validate_external_source(manifest, manifest.selected_profile, 30)
        self.assertEqual(len(result), 2)


class ContainerPrepareTests(unittest.TestCase):
    def setUp(self):
        self.output = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def args(self, **changes):
        values = {
            "output_dir": self.output,
            "engine": None,
            "image": iso_chain.CONTAINER_INITRAMFS_IMAGE,
        }
        values.update(changes)
        return SimpleNamespace(**values)

    def test_command_runs_ppc64le_with_read_only_repository_and_writable_output(self):
        repository = iso_chain.REPOSITORY_ROOT
        command = iso_chain.container_prepare_initramfs_command(self.args(), "docker")
        self.assertEqual(
            command,
            [
                "docker",
                "run",
                "--rm",
                "--platform",
                "linux/ppc64le",
                "--mount",
                f"type=bind,source={repository},target={repository},readonly",
                "--mount",
                f"type=bind,source={self.output},target={self.output}",
                iso_chain.CONTAINER_INITRAMFS_IMAGE,
                "/bin/sh",
                "-euc",
                iso_chain.CONTAINER_INITRAMFS_SCRIPT,
                "iso-chain",
                str(repository),
                str(self.output),
            ],
        )

    def test_refuses_outputs_it_would_replace_or_cannot_mount(self):
        for name in ("vmlinuz", "initramfs.img"):
            target = self.output / name
            target.write_bytes(b"existing")
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(
                    iso_chain.ValidationError, f"output already exists: {target}"
                ),
            ):
                iso_chain.container_prepare_initramfs_command(self.args(), "docker")
            target.unlink()
        for output_dir, message in (
            (iso_chain.REPOSITORY_ROOT, "must not be the repository root"),
            (self.output / "missing", "output directory: unavailable"),
        ):
            with (
                self.subTest(output_dir=output_dir),
                self.assertRaisesRegex(iso_chain.ValidationError, message),
            ):
                iso_chain.container_prepare_initramfs_command(
                    self.args(output_dir=output_dir), "docker"
                )

    def test_reports_an_unavailable_image_with_its_build_command(self):
        with (
            mock.patch("scripts.iso_chain.shutil.which", return_value="/usr/bin/docker"),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            mock.patch("scripts.iso_chain.os.execvp") as execute,
            self.assertRaisesRegex(
                iso_chain.ValidationError,
                "--platform linux/ppc64le --file Containerfile.initramfs",
            ),
        ):
            run.return_value = subprocess.CompletedProcess([], 1, b"", b"No such image\n")
            iso_chain.container_prepare_initramfs(self.args())
        execute.assert_not_called()

    def test_executes_the_detected_engine_with_the_composed_argv(self):
        with (
            mock.patch("scripts.iso_chain.shutil.which", return_value="/usr/bin/docker"),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            mock.patch("scripts.iso_chain.os.execvp") as execute,
        ):
            run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
            expected = iso_chain.container_prepare_initramfs_command(self.args(), "/usr/bin/docker")
            iso_chain.container_prepare_initramfs(self.args())
        run.assert_called_once_with(
            ["/usr/bin/docker", "image", "inspect", iso_chain.CONTAINER_INITRAMFS_IMAGE],
            check=False,
            capture_output=True,
        )
        self.assertEqual(execute.call_args.args, ("/usr/bin/docker", expected))

    def test_parser_exposes_the_command(self):
        args = iso_chain.parser().parse_args(
            ["container-prepare-initramfs", "--output-dir", str(self.output)]
        )
        self.assertEqual(args.command, "container-prepare-initramfs")
        self.assertEqual(args.output_dir, self.output)
        self.assertEqual(args.image, iso_chain.CONTAINER_INITRAMFS_IMAGE)


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp)
        self.kernel_tree = self.root / "modules" / "6.17.1"
        self.kernel_tree.mkdir(parents=True)
        self.output = self.root / "initramfs.img"

    def args(self, **changes):
        values = {"kernel_version": "6.17.1", "output": self.output, "json": False}
        values.update(changes)
        return SimpleNamespace(**values)

    def test_prepare_rejects_non_ppc64le_before_running_a_tool(self):
        with (
            mock.patch.object(platform, "machine", return_value="x86_64"),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "ppc64le"),
        ):
            iso_chain.prepare_initramfs(self.args())
        run.assert_not_called()

    def test_prepare_checks_tools_flags_kernel_and_assets_before_dracut(self):
        assets = self.root / "assets"
        assets.mkdir()
        with (
            mock.patch.object(platform, "machine", return_value="ppc64le"),
            mock.patch.object(iso_chain, "DRACUT_ASSETS", assets),
            mock.patch.object(iso_chain, "KERNEL_MODULES", self.root / "modules"),
            mock.patch("scripts.iso_chain.shutil.which", return_value="/usr/bin/dracut"),
            mock.patch("scripts.iso_chain.subprocess.run") as run,
            self.assertRaisesRegex(iso_chain.ValidationError, "launcher asset"),
        ):
            iso_chain.prepare_initramfs(self.args())
        run.assert_not_called()

    def test_prepare_uses_fixed_dracut_arguments_and_publishes_once(self):
        required_flags = "--no-hostonly --reproducible --include --install --force-drivers"

        def fake_run(command, check, **kwargs):
            self.assertTrue(check)
            if command == ["/usr/bin/dracut", "--help"]:
                self.assertTrue(kwargs["capture_output"])
                return SimpleNamespace(stdout=required_flags)
            self.assertEqual(command[:3], ["/usr/bin/dracut", "--no-hostonly", "--reproducible"])
            self.assertIn("--add", command)
            self.assertIn("systemd", command)
            self.assertIn("--force-drivers", command)
            self.assertIn(
                "virtio_net virtio_pci virtio_blk virtio_scsi ibmveth ibmvscsi ibmvfc nvme sr_mod "
                "isofs",
                command,
            )
            for target in (
                "/usr/libexec/iso-chain-launch.sh",
                "/etc/systemd/system/iso-chain-launch.service",
                "/etc/systemd/system/iso-chain.target",
            ):
                self.assertIn(target, command)
            installed = command[command.index("--install") + 1]
            for tool in ("sha256sum", "kexec", "mktemp", "stat", "sync", "/usr/bin/dd"):
                self.assertIn(tool, installed)
            self.assertIn("--kver", command)
            self.assertEqual(command[command.index("--kver") + 1], "6.17.1")
            Path(command[-1]).write_bytes(b"initramfs")
            return SimpleNamespace(stdout="")

        with (
            mock.patch.object(platform, "machine", return_value="ppc64le"),
            mock.patch.object(iso_chain, "KERNEL_MODULES", self.root / "modules"),
            mock.patch("scripts.iso_chain.shutil.which", return_value="/usr/bin/dracut"),
            mock.patch("scripts.iso_chain.subprocess.run", side_effect=fake_run),
        ):
            iso_chain.prepare_initramfs(self.args())
        self.assertEqual(self.output.read_bytes(), b"initramfs")

        with (
            mock.patch.object(platform, "machine", return_value="ppc64le"),
            self.assertRaisesRegex(iso_chain.ValidationError, "already exists"),
        ):
            iso_chain.prepare_initramfs(self.args())

    def test_launcher_units_are_rootless_oneshot_and_terminal(self):
        assets = iso_chain.DRACUT_ASSETS
        service = (assets / "iso-chain-launch.service").read_text()
        target = (assets / "iso-chain.target").read_text()
        self.assertIn("DefaultDependencies=no", service)
        self.assertIn("After=systemd-udev-settle.service", service)
        self.assertIn("Type=oneshot", service)
        self.assertIn("RemainAfterExit=yes", service)
        self.assertIn("TimeoutStartSec=infinity", service)
        self.assertIn("StandardOutput=journal+console", service)
        self.assertIn("StandardError=journal+console", service)
        self.assertIn("OnFailure=emergency.target", service)
        self.assertIn("DefaultDependencies=no", target)
        self.assertIn("Requires=iso-chain-launch.service", target)
        self.assertIn("Requires=sysinit.target", target)
        self.assertIn("After=systemd-udev-settle.service iso-chain-launch.service", target)
        self.assertIn("After=sysinit.target", target)
        self.assertIn("OnFailure=emergency.target", target)


class OfflineValidationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.root / "private-input.json"
        self.target = self.root / "target.json"
        self.base = self.root / "base.json"
        self.config.write_text(json.dumps(manifest_data()))
        self.target.write_text(json.dumps(target_request()))
        self.base.write_text(json.dumps(base_manifest()))

    def args(self, **changes):
        return SimpleNamespace(
            **{"config": self.config, "target": None, "base_config": None, **changes}
        )

    def cli(self, *arguments):
        entries = set(self.root.iterdir())
        before = {path: path.read_bytes() for path in self.root.iterdir() if path.is_file()}
        result = subprocess.run(
            [
                sys.executable,
                str(REPOSITORY / "scripts/iso_chain.py"),
                "validate-config",
                *map(str, arguments),
            ],
            cwd=self.root,
            env=dict(os.environ, PATH="", PYTHONDONTWRITEBYTECODE="1"),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(
            before, {path: path.read_bytes() for path in self.root.iterdir() if path.is_file()}
        )
        self.assertEqual(set(self.root.iterdir()), entries)
        return result

    def test_input_modes_and_profiles(self):
        login = {"login_user": "core", "ssh_authorized_keys": [KEY]}
        profiles = {
            "fedora": manifest_data()["profiles"]["fedora"],
            "rocky": rocky_profile(),
            "ubuntu": ubuntu_profile(),
            "opensuse": opensuse_profile(),
        }
        data = [
            manifest_data(),
            rocky_manifest_data(),
            ubuntu_manifest_data(),
            opensuse_manifest_data(),
            manifest_data(profiles=profiles),
            manifest_data(operation_binding="0" * 32),
        ]
        for factory, profile in (
            (rocky_manifest_data, rocky_profile),
            (ubuntu_manifest_data, ubuntu_profile),
        ):
            data.extend(
                (
                    factory(**login),
                    factory(
                        profiles={"primary": profile(), "secondary": profile()},
                        selected_profile="primary",
                        **login,
                    ),
                )
            )
        for manifest in data:
            with self.subTest(
                manifest=manifest["selected_profile"], keyed="login_user" in manifest
            ):
                self.config.write_text(json.dumps(manifest))
                result = self.cli("--config", self.config)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertTrue(result.stdout)
        for bound in (True, False):
            request = target_request()
            if not bound:
                del request["operation_binding"]
            self.target.write_text(json.dumps(request))
            result = self.cli("--target", self.target, "--base-config", self.base)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")

    def test_operator_configuration_is_validated_then_refused_without_echoing_it(self):
        canary = "PRIVATE_OPERATOR_CANARY"
        cases = (
            (
                ubuntu_manifest_data(
                    profiles={"ubuntu": dict(ubuntu_profile(), operator_user_data=f"{canary}\n")}
                ),
                (
                    "error: manifest profiles.<profile>.operator_user_data: must be #cloud-config "
                    "and one JSON object holding only an autoinstall object, integer numbers and "
                    "permitted characters, keys of at most 1,000 serialised characters and at "
                    "most 64 nesting levels (ADR 0034)\n"
                ),
            ),
            (
                rocky_manifest_data(
                    profiles={"rocky": dict(rocky_profile(), operator_kickstart=f"{canary}\r\n")}
                ),
                (
                    "error: manifest profiles.<profile>.operator_kickstart: must contain no control "
                    "or separator character other than TAB and LF\n"
                ),
            ),
        )
        for data, expected in cases:
            self.config.write_text(json.dumps(data))
            for json_flag in ([], ["--json"]):
                with self.subTest(expected=expected, json=bool(json_flag)):
                    result = self.cli("--config", self.config, *json_flag)
                    self.assertEqual(result.returncode, 2)
                    self.assertNotIn(canary, result.stdout + result.stderr)
                    if not json_flag:
                        self.assertEqual(result.stderr, expected)
                        self.assertEqual(result.stdout, "")

    def test_rejections(self):
        for config, target, base in (
            (False, False, False),
            (True, True, False),
            (True, False, True),
            (False, True, False),
            (False, False, True),
            (True, True, True),
        ):
            arguments = []
            for flag, path, enabled in (
                ("--config", self.config, config),
                ("--target", self.target, target),
                ("--base-config", self.base, base),
            ):
                if enabled:
                    arguments.extend((flag, path))
            result = self.cli(*arguments)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
        for path, valid, arguments in (
            (self.config, manifest_data(), ("--config", self.config)),
            (self.target, target_request(), ("--target", self.target, "--base-config", self.base)),
            (self.base, base_manifest(), ("--target", self.target, "--base-config", self.base)),
        ):
            for encoded in (
                b"{",
                b'{"private-canary":1,"private-canary":2}',
                b" " * (iso_chain.MAX_MANIFEST_BYTES + 1),
                b"\xff",
                b"{}",
                b'{"private-canary":' + b"1" * 5000 + b"}",
            ):
                with self.subTest(path=path.name, length=len(encoded)):
                    path.write_bytes(encoded)
                    result = self.cli(*arguments)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertNotIn("private-canary", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
            path.write_text(json.dumps(valid))
        result = self.cli("--config", self.root / "private-missing.json")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("private-missing", result.stderr)
        self.assertEqual(self.cli("--config", self.root).returncode, 2)
        self.target.write_text(json.dumps(target_request(profile="private-canary")))
        self.assertEqual(
            self.cli("--target", self.target, "--base-config", self.base).returncode, 2
        )
        login = {"login_user": "core", "ssh_authorized_keys": [KEY]}
        for data in (
            manifest_data(**login),
            rocky_manifest_data(
                profiles={"rocky": rocky_profile(), "ubuntu": ubuntu_profile()}, **login
            ),
            ubuntu_manifest_data(login_user="root", ssh_authorized_keys=[KEY]),
            ubuntu_manifest_data(lpar="private-canary-", **login),
            rocky_manifest_data(login_user="core", ssh_authorized_keys=["-private-canary"]),
            rocky_manifest_data(login_user="core", ssh_authorized_keys=["private-canary\n"]),
            manifest_data(login_admin=True, **login),
        ):
            self.config.write_text(json.dumps(data))
            result = self.cli("--config", self.config)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("private-canary", result.stderr)

    def test_argument_boundaries(self):
        data = manifest_data()
        manifest, _, digest = iso_chain.load_manifest_bytes(json.dumps(data).encode())
        used = len(" ".join(iso_chain._kernel_arguments(manifest, digest, "fedora")).encode()) + 1
        data["source"] += "/" + "a" * (iso_chain.MAX_COMMAND_LINE_BYTES - used - 1)
        self.config.write_text(json.dumps(data))
        iso_chain.validate_configuration(self.args())
        data["source"] += "a"
        self.config.write_text(json.dumps(data))
        with self.assertRaisesRegex(iso_chain.ValidationError, "2,048"):
            iso_chain.validate_configuration(self.args())
        data["source"] = manifest.source
        data["profiles"]["rescue"] = json.loads(json.dumps(data["profiles"]["fedora"]))
        data["profiles"]["rescue"]["kernel"]["path"] = "/" + "a" * 2048
        self.config.write_text(json.dumps(data))
        iso_chain.load_manifest(self.config)
        with self.assertRaisesRegex(iso_chain.ValidationError, "2,048"):
            iso_chain.validate_configuration(self.args())

    def test_no_external_calls_or_writes(self):
        original_open = Path.open

        def read_only(path, mode="r", *args, **kwargs):
            self.assertIn(mode, ("r", "rb"))
            return original_open(path, mode, *args, **kwargs)

        cases = [
            (manifest_data(), self.args(), False),
            (rocky_manifest_data(login_user="core", ssh_authorized_keys=[KEY]), self.args(), False),
            (
                ubuntu_manifest_data(login_user="core", ssh_authorized_keys=[KEY]),
                self.args(),
                False,
            ),
            (manifest_data(version=3), self.args(), True),
            (None, self.args(config=None, target=self.target, base_config=self.base), False),
            (None, self.args(config=None, target=self.target, base_config=self.base), True),
        ]
        for data, args, invalid in cases:
            if data is not None:
                self.config.write_text(json.dumps(data))
            elif invalid:
                self.target.write_text("{}")
            with contextlib.ExitStack() as stack:
                for target in (
                    "subprocess.run",
                    "subprocess.Popen",
                    "urllib.request.urlopen",
                    "urllib.request.build_opener",
                    "tempfile.TemporaryDirectory",
                    "os.open",
                    "pathlib.Path.write_bytes",
                    "pathlib.Path.write_text",
                    "pathlib.Path.mkdir",
                ):
                    stack.enter_context(mock.patch(target, side_effect=AssertionError(target)))
                stack.enter_context(
                    mock.patch.object(Path, "open", autospec=True, side_effect=read_only)
                )
                if invalid:
                    with self.assertRaises(iso_chain.ValidationError):
                        iso_chain.validate_configuration(args)
                else:
                    iso_chain.validate_configuration(args)

    def test_cli_privacy_and_no_artifacts(self):
        profile = manifest_data()["profiles"]["fedora"]
        profile["kernel"]["size"] = 0
        self.config.write_text(
            json.dumps(
                manifest_data(
                    profiles={"private-canary": profile},
                    selected_profile="private-canary",
                    source=ftp_source("private-user:private-password"),
                )
            )
        )
        result = self.cli("--config", self.config)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        for canary in ("private-canary", "private-user", "private-password", "private-input"):
            self.assertNotIn(canary, result.stderr)
        self.assertIn("kernel.size", result.stderr)
        self.config.write_text(
            json.dumps(
                rocky_manifest_data(
                    profiles={"private-canary": rocky_profile()},
                    selected_profile="private-canary",
                    lpar="private-host",
                    login_user="private-user",
                    ssh_authorized_keys=[KEY],
                    source=ftp_source("private-user:private-password"),
                )
            )
        )
        result = self.cli("--config", self.config)
        self.assertEqual(result.returncode, 0, result.stderr)
        for canary in (
            "private-canary",
            "private-host",
            "private-user",
            "private-password",
            "private-input",
        ):
            self.assertNotIn(canary, result.stdout + result.stderr)

    def test_template_failures_are_safe(self):
        data = ubuntu_manifest_data(login_user="core", ssh_authorized_keys=[KEY])
        self.config.write_text(json.dumps(data))
        for template in (self.root / "private-missing", self.base):
            for content in (b"\xff", b"{"):
                if template == self.base:
                    template.write_bytes(content)
                with mock.patch.object(iso_chain, "UBUNTU_AUTOINSTALL", template):
                    output, errors = io.StringIO(), io.StringIO()
                    with (
                        mock.patch.object(
                            sys,
                            "argv",
                            ["iso-chain", "validate-config", "--config", str(self.config)],
                        ),
                        contextlib.redirect_stdout(output),
                        contextlib.redirect_stderr(errors),
                    ):
                        self.assertEqual(iso_chain.main(), 2)
                    self.assertEqual(output.getvalue(), "")
                    self.assertNotIn(str(template), errors.getvalue())
        self.config.write_text(
            json.dumps(rocky_manifest_data(login_user="core", ssh_authorized_keys=[KEY]))
        )
        with (
            mock.patch.object(iso_chain, "ROCKY_KICKSTART", self.root / "private-missing"),
            self.assertRaisesRegex(iso_chain.ValidationError, "unattended template"),
        ):
            iso_chain.validate_configuration(self.args())

    def test_build_selection_and_output_order_is_preserved(self):
        args = self.args(
            config=self.root / "absent", output=None, publish_dir=None, publish_url=None
        )
        with (
            mock.patch.object(iso_chain, "load_manifest") as load,
            self.assertRaisesRegex(iso_chain.ValidationError, "give either --output"),
        ):
            iso_chain._build_manifest(args)
        load.assert_not_called()
        args.config = None
        with self.assertRaisesRegex(iso_chain.ValidationError, "give either --config"):
            iso_chain._build_manifest(args)

    def test_install_settings_before_commands(self):
        for distribution, factory in (
            ("rocky", rocky_manifest_data),
            ("ubuntu", ubuntu_manifest_data),
        ):
            data = factory(
                login_user="example_user",
                ssh_authorized_keys=[KEY],
                install=install_data(distribution),
            )
            request = target_request(login_user="example_user", ssh_authorized_keys=[KEY])
            del request["profile"]
            request.update(format="iso-chain-target-v2", preset=data["install"]["preset"])
            for settings, invalid in (
                ({}, False),
                ({"timezone": "Europe/London"}, True),
                ({"locale": "en_GB.UTF-8"}, True),
                ({"keyboard": "gb"}, True),
                ({"packages": ["tmux"]}, True),
            ):
                data["install"] = install_data(distribution, **settings)
                request["install"] = settings
                self.config.write_text(json.dumps(data))
                self.target.write_text(json.dumps(request))
                for args in (
                    self.args(),
                    self.args(config=None, target=self.target, base_config=self.base),
                ):
                    with (
                        self.subTest(
                            distribution=distribution, settings=settings, target=args.target
                        ),
                        mock.patch.object(iso_chain.subprocess, "run") as run,
                        mock.patch.object(iso_chain.subprocess, "Popen") as popen,
                    ):
                        if invalid and distribution == "ubuntu" and "packages" in settings:
                            with self.assertRaises(iso_chain.ValidationError):
                                iso_chain.validate_configuration(args)
                        else:
                            iso_chain.validate_configuration(args)
                        run.assert_not_called()
                        popen.assert_not_called()

    def test_ubuntu_settings_refused_before_build_commands(self):
        for field, invalid in (
            ("timezone", "private-canary"),
            ("timezone", "A" * 65),
            ("locale", "en_GB.UTF-8\nprivate-canary"),
            ("locale", "A" * 33),
            ("keyboard", "gb;private-canary"),
            ("keyboard", "A" * 17),
            ("packages", ["tmux"]),
            ("packages", None),
            ("timezone", True),
        ):
            data = ubuntu_manifest_data(
                login_user="core",
                ssh_authorized_keys=[KEY],
                install=install_data("ubuntu", **{field: invalid}),
            )
            self.config.write_text(json.dumps(data))
            args = self.args(output=self.root / "out.iso", publish_dir=None, publish_url=None)
            for command in (
                iso_chain.validate_configuration,
                iso_chain.build_iso,
                lambda args: iso_chain.container_build_command(args, "docker"),
            ):
                with (
                    self.subTest(field=field, value=invalid, command=command),
                    mock.patch.object(iso_chain.subprocess, "run") as run,
                    mock.patch.object(iso_chain.subprocess, "Popen") as popen,
                    self.assertRaises(iso_chain.ValidationError) as caught,
                ):
                    command(args)
                self.assertNotIn("private-canary", str(caught.exception))
                run.assert_not_called()
                popen.assert_not_called()

    def test_rocky_install_rejects_injection_before_commands(self):
        for field, value in (
            ("timezone", "UTC\nreboot"),
            ("locale", "en_US.UTF-8 --addsupport=x"),
            ("keyboard", "us;id"),
            ("packages", ["tmux\n%post"]),
            ("packages", ["--ignoremissing"]),
            ("packages", ["@^other"]),
            ("packages", ["-kernel"]),
            ("packages", ["x*"]),
        ):
            self.config.write_text(
                json.dumps(
                    rocky_manifest_data(
                        login_user="example_user",
                        ssh_authorized_keys=[KEY],
                        install=install_data(**{field: value}),
                    )
                )
            )
            with (
                self.subTest(field=field, value=value),
                mock.patch.object(iso_chain.subprocess, "run") as run,
                mock.patch.object(iso_chain.subprocess, "Popen") as popen,
                self.assertRaises(iso_chain.ValidationError) as raised,
            ):
                iso_chain.validate_configuration(self.args())
            self.assertNotIn(str(value), str(raised.exception))
            run.assert_not_called()
            popen.assert_not_called()

    def test_block_cli_errors(self):
        block = self.root / "private-block.json"
        block.write_text('{"format":"iso-chain-block-v1","secret-field":"secret-value"}')
        request = target_request(login_user="example_user", ssh_authorized_keys=[KEY])
        del request["profile"]
        request.update(
            format="iso-chain-target-v2", preset={"id": "rocky-9.8-minimal", "revision": 1}
        )
        self.target.write_text(json.dumps(request))
        forms = (
            ["--config", str(self.config), "--block-config", str(block)],
            [
                "--target",
                str(self.target),
                "--base-config",
                str(self.base),
                "--block-config",
                str(block),
            ],
        )
        for command in ("validate-config", "build", "container-build"):
            extras = (
                []
                if command == "validate-config"
                else [
                    "--kernel",
                    "unused-kernel",
                    "--initramfs",
                    "unused-initramfs",
                    "--profiles",
                    "unused-profiles",
                    "--output",
                    str(self.root / "never.iso"),
                ]
            )
            if command == "build":
                extras += ["--grub-modules", "unused-grub-modules"]
            for form in forms:
                stdout, stderr = io.StringIO(), io.StringIO()
                stdout.buffer = io.BytesIO()
                with (
                    self.subTest(command=command, form=form),
                    mock.patch.object(sys, "argv", ["iso_chain.py", command, *form, *extras]),
                    mock.patch.object(iso_chain, "_container_engine", return_value="docker"),
                    mock.patch.object(iso_chain.subprocess, "run") as run,
                    mock.patch.object(iso_chain.subprocess, "Popen") as popen,
                    mock.patch.object(iso_chain.os, "execvp") as execute,
                    contextlib.redirect_stdout(stdout),
                    contextlib.redirect_stderr(stderr),
                ):
                    self.assertEqual(iso_chain.main(), 2)
                    run.assert_not_called()
                    popen.assert_not_called()
                    execute.assert_not_called()
                for token in ("secret-field", "secret-value", str(block)):
                    self.assertNotIn(token, stdout.getvalue() + stderr.getvalue())
                self.assertFalse((self.root / "never.iso").exists())
        # The supported JSON-report entry point reaches malformed block parsing on target-v2.
        result = self.cli(*forms[1], "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertEqual(report["outcome"], "failed")
        self.assertEqual(report["error"], {"category": "validation", "field": "block"})
        for token in ("secret-field", "secret-value", str(block)):
            self.assertNotIn(token, result.stdout)
        block.write_text('{"format":"iso-chain-block-v1"}')
        request["lpar"] = "\ud800"
        self.target.write_text(json.dumps(request))
        for command in ("build", "container-build"):
            extras = [
                "--kernel",
                "unused-kernel",
                "--initramfs",
                "unused-initramfs",
                "--profiles",
                "unused-profiles",
                "--output",
                str(self.root / "never.iso"),
            ]
            if command == "build":
                extras += ["--grub-modules", "unused-grub-modules"]
            stderr = io.StringIO()
            with (
                self.subTest(command=command),
                mock.patch.object(sys, "argv", ["iso_chain.py", command, *forms[1], *extras]),
                mock.patch.object(iso_chain, "_container_engine", return_value="docker"),
                mock.patch.object(iso_chain.subprocess, "run") as run,
                mock.patch.object(iso_chain.subprocess, "Popen") as popen,
                mock.patch.object(iso_chain.os, "execvp") as execute,
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(iso_chain.main(), 2)
                run.assert_not_called()
                popen.assert_not_called()
                execute.assert_not_called()
            self.assertNotIn("Traceback", stderr.getvalue())
        # v1 remains separately rejected before it can consume the optional block.
        self.target.write_text(json.dumps(target_request()))
        self.assertEqual(self.cli(*forms[1]).returncode, 2)

    def test_v2_profile_errors(self):
        sentinel = "private-profile-sentinel"
        profile = rocky_profile()
        profile["unknown"] = "private-value"
        self.base.write_text(json.dumps(base_manifest(profiles={sentinel: profile})))
        request = target_request(login_user="example_user", ssh_authorized_keys=[KEY])
        del request["profile"]
        request.update(
            format="iso-chain-target-v2", preset={"id": "rocky-9.8-minimal", "revision": 1}
        )
        self.target.write_text(json.dumps(request))
        for command in ("build", "container-build"):
            argv = [
                "iso_chain.py",
                command,
                "--target",
                str(self.target),
                "--base-config",
                str(self.base),
                "--kernel",
                "unused",
                "--initramfs",
                "unused",
                "--profiles",
                "unused",
                "--output",
                "unused.iso",
            ]
            if command == "build":
                argv += ["--grub-modules", "unused"]
            stderr = io.StringIO()
            with (
                self.subTest(command=command),
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(iso_chain, "_container_engine", return_value="docker"),
                mock.patch.object(iso_chain.subprocess, "run") as run,
                mock.patch.object(iso_chain.subprocess, "Popen") as popen,
                mock.patch.object(iso_chain.os, "execvp") as execute,
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(iso_chain.main(), 2)
                run.assert_not_called()
                popen.assert_not_called()
                execute.assert_not_called()
            self.assertIn("profiles.<profile>", stderr.getvalue())
            self.assertNotIn(sentinel, stderr.getvalue())
            self.assertNotIn("private-value", stderr.getvalue())
        for json_flag in ([], ["--json"]):
            result = self.cli("--target", self.target, "--base-config", self.base, *json_flag)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn(sentinel, result.stdout + result.stderr)


class CLIHelpTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.environment = dict(os.environ, PATH="", PYTHONDONTWRITEBYTECODE="1")

    def cli(self, *arguments):
        return subprocess.run(
            [sys.executable, str(REPOSITORY / "scripts/iso_chain.py"), *arguments],
            cwd=self.root,
            env=self.environment,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_version(self):
        metadata = self.root / "iso_chain_loader-99.dist-info"
        metadata.mkdir()
        (metadata / "METADATA").write_text("Name: iso-chain-loader\nVersion: 99\n")
        self.environment["PYTHONPATH"] = str(self.root)
        version = tomllib.loads((REPOSITORY / "pyproject.toml").read_text())["project"]["version"]
        result = self.cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"iso-chain {version}\n")
        self.assertEqual(result.stderr, "")

    def test_documented_focused_unittest_command_runs_tests(self) -> None:
        command = ".venv/bin/python -m unittest -v tests.test_iso_chain.ManifestV4Tests"
        self.assertTrue(command in (REPOSITORY / "AGENTS.md").read_text(), command)
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "-v", "tests.test_iso_chain.ManifestV4Tests"],
            cwd=REPOSITORY,
            env=dict(self.environment, PATH=os.defpath),
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stderr, r"Ran [1-9][0-9]* tests? in ")
        self.assertTrue(result.stderr.rstrip().endswith("OK"), result.stderr)
        self.assertEqual(result.stdout, "")

    def test_documented_help_commands_are_safe_entry_points(self) -> None:
        documentation = (REPOSITORY / "README.md").read_text()
        for arguments in [("--help",), ("build", "--help")]:
            with self.subTest(arguments=arguments):
                command = ".venv/bin/python scripts/iso_chain.py " + " ".join(arguments)
                self.assertTrue(command in documentation, command)
                result = self.cli(*arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertIn("usage:", result.stdout)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_every_command_and_parameter_has_help(self):
        parser = iso_chain.parser()
        commands = next(action for action in parser._actions if action.dest == "command")
        for name, command in commands.choices.items():
            with self.subTest(command=name):
                self.assertTrue(command.description)
                self.assertTrue(command.epilog)
                for action in command._actions:
                    self.assertTrue(action.help, (name, action.dest))

    def test_all_help_runs_without_external_tools_or_output_files(self):
        parser = iso_chain.parser()
        commands = next(action for action in parser._actions if action.dest == "command")
        for arguments in [("--help",), *((name, "--help") for name in commands.choices)]:
            with self.subTest(arguments=arguments):
                result = self.cli(*arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertIn("usage:", result.stdout)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_build_input_and_output_combinations_reach_the_real_validator(self):
        config = self.root / "config.json"
        target = self.root / "target.json"
        base = self.root / "base.json"
        config.write_text(json.dumps(manifest_data()))
        target.write_text(json.dumps(target_request()))
        base.write_text(json.dumps(base_manifest()))
        common = [
            "--grub-modules",
            "absent",
            "--kernel",
            "k",
            "--initramfs",
            "i",
            "--profiles",
            "p",
        ]
        cases = (
            (["--output", "a.iso"], "give either --config or both --target and --base-config"),
            (["--target", str(target), "--output", "a.iso"], "give either --config or both"),
            (["--config", str(config)], "give either --output or both --publish-dir"),
            (["--config", str(config), "--publish-dir", "."], "give either --output or both"),
            (["--config", str(config), "--output", "a.iso"], "GRUB module path"),
            (
                [
                    "--target",
                    str(target),
                    "--base-config",
                    str(base),
                    "--publish-dir",
                    ".",
                    "--publish-url",
                    "https://media.example",
                ],
                "GRUB module path",
            ),
        )
        for arguments, error in cases:
            with self.subTest(arguments=arguments):
                result = self.cli("build", *common, *arguments)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(error, result.stderr)
                self.assertEqual(set(self.root.iterdir()), {config, target, base})

    def test_verify_log_retains_its_default_stdout(self):
        log = self.root / "console.log"
        log.write_text(valid_log())
        result = self.cli("verify-log", str(log))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "\n".join(iso_chain.PASS_LINES) + "\n")
        self.assertEqual(result.stderr, "")
        self.assertEqual(list(self.root.iterdir()), [log])

    def test_help_examples_parse_as_existing_commands(self):
        parser = iso_chain.parser()
        commands = next(action for action in parser._actions if action.dest == "command")
        for name, command in commands.choices.items():
            with self.subTest(command=name):
                example = command.epilog.partition("Example:\n")[2].replace("\\\n", "")
                tokens = shlex.split(example)
                self.assertEqual(tokens[:2], ["python", "scripts/iso_chain.py"])
                self.assertEqual(parser.parse_args(tokens[2:]).command, name)


BUILD_WHEEL = "import sys; from setuptools import build_meta; build_meta.build_wheel(sys.argv[1])"


def asset_tree(root):
    """Map each file below root to its bytes and owner-execute bit."""
    return {
        str(path.relative_to(root)): (path.read_bytes(), bool(path.stat().st_mode & 0o100))
        for path in root.rglob("*")
        if path.is_file()
    }


class InstalledCommandTests(unittest.TestCase):
    """Build the wheel from this tree, install it alone, and run it with no checkout in reach."""

    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        environment = root / "environment"
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            source = Path(temporary)
            (source / "scripts").mkdir()
            for name in ("pyproject.toml", "scripts/iso_chain.py"):
                shutil.copy2(REPOSITORY / name, source / name)
            shutil.copytree(REPOSITORY / "assets", source / "assets")
            shutil.copytree(REPOSITORY / "examples", source / "examples")
            cls.examples = [
                json.loads(p.read_bytes()) for p in (source / "examples").glob("*.json")
            ]
            wheels = source / "wheels"
            wheels.mkdir()
            cls.run_checked([sys.executable, "-c", BUILD_WHEEL, str(wheels)], cwd=source)
            cls.run_checked([sys.executable, "-m", "venv", str(environment)])
            pip = [str(environment / "bin/python"), "-m", "pip", "--isolated", "install"]
            (wheel,) = wheels.iterdir()
            cls.run_checked([*pip, "--no-index", "--no-deps", "--no-cache-dir", str(wheel)])
        cls.bin = environment / "bin"

    @staticmethod
    def run_checked(command, cwd=None):
        result = subprocess.run(
            command, cwd=cwd, check=False, capture_output=True, text=True, timeout=120
        )
        if result.returncode != 0:
            raise AssertionError(f"{command} failed:\n{result.stdout}{result.stderr}")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def installed(self, program, *arguments, **environment):
        return subprocess.run(
            [str(self.bin / program), *arguments],
            cwd=self.root,
            env={"PATH": "", "LC_ALL": "C.UTF-8", **environment},
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_installed_wizard_saves_then_refuses_container(self):
        profile = self.root / "profile"
        profile.write_text(json.dumps(rocky_profile()))
        inputs = [
            "rocky",
            "9.8",
            "interactive",
            str(REPOSITORY / "examples/rocky-interactive.json"),
            "profile",
            "manifest",
            "container",
            "",
        ]
        result = subprocess.run(
            [self.bin / "iso-chain", "wizard"],
            input="\n".join(inputs),
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("checkout", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertTrue((self.root / "manifest").is_file())

    def test_exports_indexed_examples_and_raw_answers_like_checkout(self):
        for choice in iso_chain.installer_choices(None, None, None):
            distro, mode = choice.distro, choice.mode
            with self.subTest(distro=distro, mode=mode):
                release = "9.8" if distro == "rhel" else choice.releases[0]
                args = (
                    "export-template",
                    "--distro",
                    distro,
                    "--release",
                    release,
                    "--mode",
                    mode,
                    "--output",
                )
                exported = self.root / f"{distro}-{mode}"
                result = self.installed("iso-chain", *args, str(exported))
                self.assertEqual(result.returncode, 0, result.stderr)
                checkout = self.root / f"checkout-{distro}-{mode}"
                self.run_checked(
                    [sys.executable, REPOSITORY / "scripts/iso_chain.py", *args, checkout]
                )
                self.assertEqual(asset_tree(exported), asset_tree(checkout))
                config = exported / "config.json"
                validated = self.installed("iso-chain", "validate-config", "--config", str(config))
                self.assertEqual(validated.returncode, 0, validated.stderr)
                manifest = json.loads(config.read_bytes())
                self.assertIn(manifest, self.examples)
                self.assertEqual(list(manifest["profiles"]), [distro])
                profile = manifest["profiles"][distro]
                self.assertEqual("login_user" in manifest, mode == "keyed")
                self.assertEqual("kickstart" in profile, mode == "fixture")
                answer = profile.get("operator_kickstart", profile.get("operator_user_data"))
                self.assertEqual(answer is not None, mode == "operator")
                names = {"config.json", "README.txt"}
                if mode == "operator":
                    filename = "user-data" if distro == "ubuntu" else "operator.ks"
                    self.assertEqual((exported / filename).read_bytes(), answer.encode())
                    names.add(filename)
                self.assertEqual({p.name for p in exported.iterdir()}, names)
                self.assertIn("replace", (exported / "README.txt").read_text().lower())

    def test_assemble_from_installed_export(self):
        args = ("--distro", "rocky", "--release", "9.8", "--mode", "operator")
        export = self.installed("iso-chain", "export-template", *args, "--output", "example")
        self.assertEqual(export.returncode, 0, export.stderr)
        instructions = (self.root / "example/README.txt").read_text()
        self.assertIn("assemble", instructions)
        self.assertIn("--answer", instructions)
        (self.root / "profile.json").write_text(json.dumps(rocky_profile()))
        result = self.installed(
            "iso-chain",
            "assemble",
            *args,
            "--profile",
            "profile.json",
            "--settings",
            "example/config.json",
            "--answer",
            "example/operator.ks",
            "--output",
            "saved.json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("build", result.stdout)
        result = self.installed("iso-chain", "validate-config", "--config", "saved.json")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_export_is_private_and_release_specific(self):
        output = self.root / "private"
        previous = os.umask(0)
        try:
            result = self.installed(
                "iso-chain",
                "export-template",
                "--distro",
                "rhel",
                "--release",
                "10.2",
                "--mode",
                "operator",
                "--output",
                output,
            )
        finally:
            os.umask(previous)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.stat().st_mode & 0o777, 0o700)
        for path in output.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        profile = json.loads((output / "config.json").read_bytes())["profiles"]["rhel"]
        self.assertEqual(profile["release"], "10.2")
        for name in ("kernel", "initramfs", "repository"):
            self.assertIn("/10.2/", profile[name]["path"])

    def test_export_rejects_bad_selection_and_existing_outputs_privately(self):
        output = self.root / "private-path"
        args = ("export-template", "--distro", "rocky", "--release", "9.8", "--output", output)
        for tail in (("--mode", "private-mode"), ("--private-arg",), ("--mode", "fixture")):
            result = self.installed("iso-chain", *args, *tail)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("private", result.stderr)
            self.assertEqual(list(self.root.iterdir()), [])
        output.symlink_to(self.root / "missing")
        result = self.installed("iso-chain", *args, "--mode", "interactive")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("private", result.stderr)
        self.assertTrue(output.is_symlink())
        self.assertEqual(list(self.root.iterdir()), [output])

    def test_export_loses_publication_race_without_replacing_the_winner(self):
        output = self.root / "winner"
        args = iso_chain.parser().parse_args(
            [
                "export-template",
                "--distro",
                "rocky",
                "--release",
                "9.8",
                "--mode",
                "interactive",
                "--output",
                str(output),
            ]
        )
        publish = iso_chain._publish_directory

        def compete(staged, destination):
            output.mkdir()
            publish(staged, destination)

        with (
            mock.patch.object(iso_chain, "_publish_directory", compete),
            self.assertRaises(iso_chain.ValidationError),
        ):
            iso_chain.export_template(args)
        self.assertEqual(list(self.root.iterdir()), [output])
        self.assertEqual(list(output.iterdir()), [])

    def test_catalog_matches_checkout(self):
        for args in ((), ("--format", "json"), ("--mode", "keyed", "--release", "9.8")):
            with self.subTest(args=args):
                installed = self.installed("iso-chain", "catalog", *args)
                checkout = subprocess.run(
                    [sys.executable, REPOSITORY / "scripts/iso_chain.py", "catalog", *args],
                    capture_output=True,
                    check=True,
                    text=True,
                    timeout=10,
                    cwd=self.root,
                )
                self.assertEqual(installed.returncode, 0, installed.stderr)
                self.assertEqual(installed.stdout, checkout.stdout)
                self.assertEqual(installed.stderr, "")

    def test_version(self):
        version = tomllib.loads((REPOSITORY / "pyproject.toml").read_text())["project"]["version"]
        metadata = self.root / "iso_chain_loader.egg-info"
        metadata.mkdir()
        (metadata / "PKG-INFO").write_text("Name: iso-chain-loader\nVersion: 99\n")
        result = self.installed("iso-chain", "--version", PYTHONPATH=str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"iso-chain {version}\n")
        self.assertEqual(result.stderr, "")

    def test_project_urls(self):
        code = (
            "from importlib.metadata import metadata; "
            "print(*metadata('iso-chain-loader').get_all('Project-URL', []), sep='\\n')"
        )
        result = self.installed("python", "-c", code)
        self.assertEqual(result.returncode, 0, result.stderr)
        repository = "https://github.com/randomparity/iso-chain-loader"
        self.assertCountEqual(
            result.stdout.splitlines(),
            [
                f"Repository, {repository}",
                f"Issues, {repository}/issues",
                f"Changelog, {repository}/blob/main/CHANGELOG.md",
            ],
        )

    def test_validates_unattended_configuration_with_the_packaged_templates(self):
        for name in ("rocky-unattended", "rhel-unattended", "ubuntu-unattended"):
            with self.subTest(example=name):
                config = self.root / f"{name}.json"
                shutil.copyfile(REPOSITORY / "examples" / config.name, config)
                result = self.installed("iso-chain", "validate-config", "--config", str(config))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("renderability: passed", result.stdout)

    def test_carries_every_asset_with_its_bytes_and_execute_bit(self):
        code = "from iso_chain_loader import iso_chain; print(iso_chain.ASSETS)"
        result = self.installed("python", "-c", code)
        self.assertEqual(result.returncode, 0, result.stderr)
        packaged = asset_tree(Path(result.stdout.rstrip("\n")))
        self.assertEqual(packaged, asset_tree(REPOSITORY / "assets"))
        self.assertTrue(packaged["dracut/iso-chain-launch.sh"][1])

    def test_container_commands_refuse_an_installed_copy_before_any_other_check(self):
        build = ["--kernel", "k", "--initramfs", "i", "--profiles", "p", "--config", "absent"]
        for command, arguments in (
            ("container-build", [*build, "--output", "a.iso"]),
            ("container-prepare-initramfs", ["--output-dir", "absent"]),
        ):
            with self.subTest(command=command):
                result = self.installed("iso-chain", command, *arguments)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"error: {command} needs a repository checkout", result.stderr)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_help_examples_name_the_installed_command(self):
        for arguments in (["--help"], ["validate-config", "--help"]):
            with self.subTest(arguments=arguments):
                result = self.installed("iso-chain", *arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(result.stdout.startswith("usage: iso-chain "), result.stdout)
                self.assertIn("Example:\n  iso-chain ", result.stdout)
                self.assertNotIn("scripts/iso_chain.py", result.stdout)


class ReleaseMetadataTests(unittest.TestCase):
    def setUp(self):
        self.metadata = tomllib.loads((REPOSITORY / "pyproject.toml").read_text())

    def test_backend_is_one_locked_pin_and_the_runtime_has_no_dependencies(self):
        (backend,) = self.metadata["build-system"]["requires"]
        self.assertIn(backend, (REPOSITORY / "requirements-dev.in").read_text().splitlines())
        self.assertIn(f"\n{backend} \\\n", (REPOSITORY / "requirements-dev.lock").read_text())
        self.assertNotIn("dependencies", self.metadata["project"])

    def test_changelog_opens_with_this_version_and_its_supported_formats(self):
        section = (REPOSITORY / "CHANGELOG.md").read_text().split("\n## ")[1]
        self.assertEqual(section.split()[0], self.metadata["project"]["version"])
        rows = dict(re.findall(r"^\| ([^|]+) \| ([^|]+) \|", section, re.MULTILINE))
        source = (REPOSITORY / "scripts/iso_chain.py").read_text()
        self.assertEqual(
            set(re.findall(r"`(iso-chain-[a-z]+-v\d+)`", " ".join(rows.values()))),
            set(re.findall(r'"(iso-chain-[a-z]+-v\d+)"', source)),
        )
        self.assertEqual(rows["Manifest"], f"`version` {manifest_data()['version']}")
        for name in ("Evidence record", "Install `result.json`"):
            self.assertEqual(rows[name], "`version` 1")


class AgentSkillTests(unittest.TestCase):
    path = ".agents/skills/iso-chain/SKILL.md"

    def setUp(self):
        self.text = (REPOSITORY / self.path).read_text()
        parser = iso_chain.parser()
        action = next(action for action in parser._actions if action.dest == "command")
        self.commands = action.choices.keys()

    def test_frontmatter_names_the_skill_and_describes_its_trigger(self):
        header, separator, _body = self.text.removeprefix("---\n").partition("\n---\n")
        self.assertTrue(self.text.startswith("---\n") and separator, "missing frontmatter")
        fields = dict(line.split(": ", 1) for line in header.splitlines())
        self.assertEqual(set(fields), {"name", "description"})
        self.assertEqual(fields["name"], "iso-chain")
        self.assertTrue(fields["description"].strip())

    def test_names_json_report_and_media_commands(self):
        section = self.text.partition("## Machine-readable output\n")[2].partition("\n## ")[0]
        report, _, media = section.partition(f"- `{iso_chain.MEDIA_FORMAT}`")
        self.assertIn("- `iso-chain-report-v1`", report)
        listed = set(re.findall(r"`([a-z][a-z-]*)`", report)) & self.commands
        self.assertEqual(listed, set(iso_chain.JSON_COMMANDS))
        media = media.partition("\n- ")[0]
        emitters = {token.split()[0] for token in re.findall(r"`([a-z][a-z -]*)`", media)}
        self.assertEqual(emitters - {"format", "version"} - self.commands, set())
        self.assertEqual(
            emitters & self.commands, {"build", "container-build", "wizard", "inspect"}
        )

    def test_named_commands_and_recipes_exist(self):
        table = self.text.partition("## Choose a task\n")[2].partition("\n## ")[0]
        rows = [line.split(" | ") for line in table.splitlines() if line.startswith("| ")]
        tokens = [token for row in rows[2:] for token in re.findall(r"`([^`]+)`", row[1])]
        named = {token.split()[0] for token in tokens if token[0].isalpha()} - {"just"}
        self.assertEqual(len(rows) - 2, 8)
        self.assertTrue({"catalog", "export-template", "assemble", "wizard"} <= named)
        for name in named:
            with self.subTest(command=name):
                pattern = re.sub(r"<[^>]+>", "*", name)
                self.assertTrue(fnmatch.filter(self.commands, pattern), name)
        justfile = (REPOSITORY / "Justfile").read_text()
        recipes = set(re.findall(r"^([a-z][a-z-]*)(?: [^:=]*)?:(?!=)", justfile, re.MULTILINE))
        used = set(re.findall(r"`just ([a-z][a-z-]*)", self.text))
        self.assertTrue(used)
        self.assertEqual(used - recipes, set())

    def test_first_build_examples(self):
        guide = (REPOSITORY / "docs/guides/first-build.md").read_text().replace("\\\n", "")
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        prepared = root / "rocky-prepared"
        prepared.mkdir()
        profile = rocky_profile()
        profile["kernel"]["sha256"] = "1" * 64
        (prepared / "profile.json").write_text(json.dumps(profile))
        answer = "text\n# edited answer\n"
        versions = {}
        commands = []
        for line in re.findall(r"^iso-chain (.+)$", guide, re.MULTILINE):
            args = shlex.split(line.partition(">")[0])
            command = iso_chain.parser().parse_args(args).command
            commands.append(command)
            if command not in {"catalog", "export-template", "validate-config", "assemble"}:
                continue
            if command == "assemble" and "--answer" in args:
                (root / "operator/operator.ks").write_text(answer)
            result = subprocess.run(
                [sys.executable, REPOSITORY / "scripts/iso_chain.py", *args],
                cwd=root,
                capture_output=True,
                timeout=10,
                check=True,
            )
            if command in {"catalog", "assemble"}:
                versions[json.loads(result.stdout)["version"]] = command
        self.assertEqual(commands.count("validate-config"), 2)
        self.assertTrue(
            {"wizard", "build", "container-build", "validate-external-source"} <= set(commands)
        )
        self.assertEqual(set(versions), {"iso-chain-catalog-v1", "iso-chain-assemble-v1"})
        for version, command in versions.items():
            flags = "--format json" if command == "catalog" else "--json"
            self.assertIn(f"- `{version}`", self.text)
            self.assertIn(f"`{command} {flags}`", self.text)

        responses = re.findall(r"```text\n(rocky\n.*?)```", guide, re.DOTALL)
        for mode, inputs in zip(("interactive", "operator"), responses, strict=True):
            self.assertEqual(len(inputs.splitlines()), 7 if mode == "operator" else 6)
            result = subprocess.run(
                [sys.executable, REPOSITORY / "scripts/iso_chain.py", "wizard"],
                cwd=root,
                input=inputs.encode() + b"\n",
                capture_output=True,
                timeout=10,
                check=True,
            )
            self.assertEqual(result.stdout, b"")
            manifest = (root / f"{mode}.json").read_bytes()
            self.assertEqual(manifest, (root / f"guided-{mode}.json").read_bytes())
            expected = (
                profile if mode == "interactive" else dict(profile, operator_kickstart=answer)
            )
            self.assertEqual(json.loads(manifest)["profiles"], {"rocky": expected})

    def test_readme_and_agents_reference_the_skill(self):
        for document in ("README.md", "AGENTS.md"):
            with self.subTest(document=document):
                self.assertTrue(self.path in (REPOSITORY / document).read_text(), document)


README_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")

AUDITED_DISCOVERY = """
import os
import sys
from scripts import iso_chain
# A first parse completes argparse's lazy imports, so the audit covers command execution.
iso_chain.parser().parse_args(["describe"])
events = []
sys.addaudithook(lambda event, _arguments: events.append(event))


def recorded(name, call):
    def wrapper(path, *arguments, **options):
        if not str(path).endswith(".mo"):
            events.append(f"os.{name}")
        return call(path, *arguments, **options)

    return wrapper


# Status queries raise no audit event; record them as file-system access too. Every parser
# construction makes gettext probe for argparse's message catalogs, so .mo lookups are exempt.
for name in ("stat", "lstat", "access"):
    setattr(os, name, recorded(name, getattr(os, name)))


sys.argv[0] = "iso_chain.py"
status = iso_chain.main()
sys.stdout.flush()
print(sorted(set(events)), file=sys.stderr)
raise SystemExit(status)
"""


def readme_rows(heading):
    """Reduce one README table to describe rows: (name, details, guides)."""
    text = (REPOSITORY / "README.md").read_text()
    section = text.partition(f"\n{heading}\n{'-' * len(heading)}\n")[2]
    lines = section.partition("\n|")[2].partition("\n\n")[0].splitlines()
    rows = []
    for line in lines[2:]:
        cells = line.removeprefix("| ").removesuffix(" |").split(" | ")
        guides = tuple(
            "README.md" + target if target.startswith("#") else target
            for cell in cells
            for _text, target in README_LINK.findall(cell)
        )
        details = tuple(README_LINK.sub(r"\1", cell).replace("`", "") for cell in cells[1:])
        rows.append((cells[0], details, guides))
    return rows


class DescribeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def cli(self, *arguments, path=""):
        environment = dict(os.environ, PATH=path, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            [sys.executable, *arguments],
            cwd=self.root,
            env=dict(environment, PYTHONPATH=str(REPOSITORY)),
            check=False,
            capture_output=True,
            timeout=10,
        )

    def test_catalog_matches_matrix_and_parser_offline(self):
        result = self.cli("-c", AUDITED_DISCOVERY, "catalog", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"[]\n")
        doc = json.loads(result.stdout)
        self.assertEqual(result.stdout, iso_chain._canonical_bytes(doc))
        self.assertEqual(set(doc), {"version", "choices", "build_prerequisites"})
        self.assertEqual(doc["version"], "iso-chain-catalog-v1")
        text = self.cli(str(REPOSITORY / "scripts/iso_chain.py"), "catalog")
        self.assertEqual(text.returncode, 0, text.stderr)
        output = text.stdout.decode()
        self.assertEqual(len(doc["choices"]), 12)
        self.assertIn("grub2-mkrescue", output)
        self.assertIn("ppc64le", output)
        for requirement in doc["build_prerequisites"]:
            self.assertIn(requirement, output)
        expected = {}
        for name, details, _ in readme_rows("Support matrix"):
            distro = name.split()[0].lower()
            releases = [details[0]]
            if distro == "rhel":
                self.assertEqual(details[0], "9.0-9.8, 10.0-10.3")
                releases = [f"9.{i}" for i in range(9)] + ["10.0", "10.1", "10.2", "10.3"]
            for mode in ("interactive", "fixture", "keyed", "operator"):
                if mode in details[1].lower():
                    expected[distro, mode] = (releases, details[4])
        parser = iso_chain.parser()
        commands = next(action for action in parser._actions if action.dest == "command")
        for row in doc["choices"]:
            distro, mode = row["distro"], row["mode"]
            with self.subTest(distro=distro, mode=mode):
                releases, trust = expected.pop((distro, mode))
                self.assertEqual(row["releases"], releases)
                self.assertIn(trust, row["trust"])
                self.assertEqual(row["prepare"], f"prepare-{distro}-source")
                self.assertIn(row["prepare"], commands.choices)
                answer = (
                    "#cloud-config with autoinstall JSON" if distro == "ubuntu" else "Kickstart"
                )
                self.assertEqual(row["answer"], None if mode == "interactive" else answer)
                for value in (distro, mode, *releases, row["trust"], row["prepare"], row["answer"]):
                    if value:
                        self.assertIn(value, output)
        self.assertEqual(expected, {})

    def test_catalog_intersects_exact_filters(self):
        args = (str(REPOSITORY / "scripts/iso_chain.py"), "catalog", "--format", "json")
        result = self.cli(*args, "--mode", "keyed", "--release", "9.8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            [(r["distro"], r["mode"], r["releases"]) for r in json.loads(result.stdout)["choices"]],
            [("rhel", "keyed", ["9.8"]), ("rocky", "keyed", ["9.8"])],
        )
        for filters in (
            ("--distro", "fedora", "--mode", "interactive"),
            ("--distro", "opensuse", "--mode", "operator"),
            ("--distro", "rocky", "--release", "9.0"),
            ("--release", "9.9"),
            ("--mode", "PRIVATE"),
            ("--format", "PRIVATE"),
            ("--PRIVATE",),
            ("--distro", ""),
        ):
            with self.subTest(filters=filters):
                result = self.cli(*args, *filters)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"catalog", result.stderr)
                self.assertNotIn(b"PRIVATE", result.stderr)

    def test_rows_match_the_readme_tables(self):
        for heading, rows in (
            ("Choose a task", iso_chain.DESCRIBE_TASKS),
            ("Host and task prerequisites", iso_chain.DESCRIBE_PREREQUISITES),
        ):
            with self.subTest(heading=heading):
                expected = readme_rows(heading)
                self.assertTrue(expected)
                self.assertEqual([(row.name, row.details, row.guides) for row in rows], expected)

    def test_commands_are_existing_subcommands(self):
        parser = iso_chain.parser()
        action = next(action for action in parser._actions if action.dest == "command")
        for row in (*iso_chain.DESCRIBE_TASKS, *iso_chain.DESCRIBE_PREREQUISITES):
            with self.subTest(row=row.name):
                self.assertEqual(set(row.commands) - action.choices.keys(), set())
                self.assertEqual(len(set(row.commands)), len(row.commands))

    def test_prints_canonical_versioned_json(self):
        result = self.cli(str(REPOSITORY / "scripts/iso_chain.py"), "describe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        document = json.loads(result.stdout)
        canonical = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(result.stdout, canonical.encode() + b"\n")
        self.assertIn("→".encode(), result.stdout)
        self.assertEqual(set(document), {"version", "tasks", "prerequisites"})
        self.assertEqual(document["version"], "iso-chain-describe-v1")
        for key, rows in (
            ("tasks", iso_chain.DESCRIBE_TASKS),
            ("prerequisites", iso_chain.DESCRIBE_PREREQUISITES),
        ):
            self.assertEqual(
                document[key],
                [
                    {
                        "name": row.name,
                        "details": list(row.details),
                        "guides": list(row.guides),
                        "commands": list(row.commands),
                    }
                    for row in rows
                ],
            )
        self.assertEqual(list(self.root.iterdir()), [])

    def test_touches_no_file_process_or_socket(self):
        # A real PATH lets an executable lookup such as shutil.which reach the recorded stat.
        result = self.cli(
            "-c", AUDITED_DISCOVERY, "describe", path=os.environ.get("PATH", os.defpath)
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"[]\n")
        self.assertTrue(result.stdout.startswith(b'{"prerequisites":'))

    def test_rejects_every_argument_as_a_text_usage_error(self):
        self.assertNotIn("describe", iso_chain.JSON_COMMANDS)
        for arguments in (("--json",), ("extra",), ("--config", "manifest.json")):
            with self.subTest(arguments=arguments):
                result = self.cli(str(REPOSITORY / "scripts/iso_chain.py"), "describe", *arguments)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"usage:", result.stderr)
                self.assertIn(b"unrecognized arguments", result.stderr)
                self.assertEqual(list(self.root.iterdir()), [])


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings = self.root / "private-settings"
        self.profile = self.root / "private-profile"
        self.answer = self.root / "private-answer"
        self.output = self.root / "private-output"
        self.settings.write_bytes((REPOSITORY / "examples/rocky-interactive.json").read_bytes())
        self.profile.write_text(json.dumps(rocky_profile()))

    def assemble(self, *extra, distro="rocky", release="9.8", mode="interactive"):
        args = [
            "assemble",
            "--distro",
            distro,
            "--release",
            release,
            "--mode",
            mode,
            "--settings",
            self.settings,
            "--profile",
            self.profile,
            "--output",
            self.output,
            *extra,
        ]
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["iso-chain", *map(str, args)]),
            mock.patch("subprocess.run") as run,
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            result = iso_chain.main()
            run.assert_not_called()
        self.assertNotIn("private", out.getvalue() + err.getvalue())
        return result, out.getvalue(), err.getvalue()

    def wizard(self, *lines, child=None, terminal=False):
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["iso-chain", "wizard"]),
            mock.patch.object(sys, "stdin", io.StringIO("".join(f"{line}\n" for line in lines))),
            mock.patch.object(out, "isatty", return_value=terminal),
            mock.patch("subprocess.run", side_effect=child) as run,
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = iso_chain.main()
            if child:
                run.assert_called_once()
            else:
                run.assert_not_called()
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("private", err.getvalue())
        return code, err.getvalue()

    def test_wizard_stops_on_failed_stderr_without_prompting_on_stdout(self):
        with (
            mock.patch.object(sys, "argv", ["iso-chain", "wizard"]),
            mock.patch.object(sys, "stdin") as stream,
            mock.patch.object(sys, "stderr") as err,
            mock.patch("subprocess.run") as run,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            err.write.side_effect = OSError
            stream.readline.return_value = ""
            self.assertEqual(iso_chain.main(), 1)
            self.assertEqual(out.getvalue(), "")
            stream.readline.assert_not_called()
            run.assert_not_called()

    def test_wizard_cancel_decline_and_prerequisites(self):
        inputs = ("rocky", "9.8", "interactive", self.settings, self.profile, self.output)
        with mock.patch("sys.stdin") as stream, mock.patch("subprocess.run") as run:
            stream.readline.side_effect = KeyboardInterrupt
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(iso_chain.wizard(), 130)
            run.assert_not_called()
        self.assertEqual(self.wizard("private")[0], 130)
        self.assertEqual(self.wizard("private" * 5000)[0], 2)
        self.assertFalse(self.output.exists())
        paths = ("kernel", "initramfs", "prepared", "new.iso")
        with mock.patch("shutil.which", return_value="tool"):
            for code, lines in (
                (130, ()),
                (0, ("",)),
                (130, ("container", *paths)),
                (0, ("container", *paths, "")),
                (0, ("direct", "modules", *paths, "no")),
            ):
                with self.subTest(lines=lines):
                    self.assertEqual(self.wizard(*inputs, *lines)[0], code)
                    self.output.unlink()
            self.assertEqual(self.wizard(*inputs, "container", *paths, "yes", terminal=True)[0], 2)
            self.output.unlink()
        with mock.patch("shutil.which", return_value=None):
            code, err = self.wizard(*inputs, "direct")
            self.assertEqual(code, 2)
            self.assertIn("grub2-mkrescue", err)
            self.output.unlink()
            self.assertEqual(self.wizard(*inputs, "container")[0], 2)
            self.assertTrue(self.output.is_file())

    def test_wizard_builds_once_with_confirmed_snapshot_and_preserves_status(self):
        inputs = ("rocky", "9.8", "interactive", self.settings, self.profile, self.output)
        paths = ("-kernel", "initramfs", "prepared", "new.iso")
        for builder, status in (("direct", 0), ("container", 2), ("direct", 17), ("direct", -15)):
            with self.subTest(builder=builder, status=status):
                modules = ["modules"] if builder == "direct" else []

                def build(command, modules=modules, status=status, **options):
                    self.assertEqual(command[2], "build" if modules else "container-build")
                    args = iso_chain.parser().parse_args(command[2:])
                    snapshot = Path(args.config)
                    self.assertNotEqual(snapshot, self.output)
                    self.assertEqual(snapshot.read_bytes(), self.output.read_bytes())
                    self.assertEqual(Path(args.kernel), Path("-kernel").absolute())
                    self.assertEqual(options["stderr"], subprocess.DEVNULL)
                    self.assertEqual(options["stdin"], subprocess.DEVNULL)
                    self.assertIsNone(options.get("stdout"))
                    return subprocess.CompletedProcess(command, status)

                with mock.patch("shutil.which", return_value="tool"):
                    code, err = self.wizard(*inputs, builder, *modules, *paths, "yes", child=build)
                self.assertEqual(code, status if status >= 0 else 143)
                if builder == "container":
                    self.assertIn("just build-image", err)
                self.output.unlink()

    def test_wizard_refuses_changed_manifest(self):
        inputs = ("rocky", "9.8", "interactive", self.settings, self.profile, self.output)

        def changed(name):
            self.output.write_text("private replacement")
            return name

        with mock.patch("shutil.which", side_effect=changed):
            code, err = self.wizard(*inputs, "container", "k", "i", "p", "o", "yes")
        self.assertEqual(code, 2)
        self.assertIn("changed", err)

    def refused(self, *extra, category="validation", **options):
        code, out, err = self.assemble("--json", *extra, **options)
        self.assertEqual(code, 1 if category == "io" else 2)
        self.assertEqual(err, "")
        report = json.loads(out)
        self.assertEqual(report["version"], "iso-chain-assemble-v1")
        self.assertEqual(report["outcome"], "failed")
        self.assertEqual(report["error"], category)
        self.assertTrue(report["next_step"])
        self.assertFalse(self.output.exists())

    def test_all_choices_preserve_settings_pins_and_explicit_operator_answer(self):
        profiles = {
            "fedora": manifest_data()["profiles"]["fedora"],
            "rocky": rocky_profile(),
            "rhel": rhel_profile("10.2"),
            "ubuntu": ubuntu_profile(),
            "opensuse": opensuse_profile(),
        }
        choices = iso_chain.installer_choices(None, None, None)
        self.assertEqual(len(choices), 12)
        for choice in choices:
            distro, mode = choice.distro, choice.mode
            with self.subTest(distro=distro, mode=mode):
                prepared = profiles[distro]
                prepared["kernel"].update(size=123, sha256="e" * 64)
                prepared["minimum_memory_mib"] = 8192
                self.profile.write_text(json.dumps(prepared))
                release = prepared["release"]
                (exact,) = iso_chain.installer_choices(distro, release, mode)
                settings = iso_chain.template_config(exact)
                settings.update(lpar="private-system", source="https://private.example")
                settings["network"]["address"] = "192.0.2.80/24"
                if mode == "keyed":
                    settings.update(login_user="reader", ssh_authorized_keys=[KEY])
                self.settings.write_text(json.dumps(settings))
                profile = prepared.copy()
                args = []
                if mode == "operator":
                    field = iso_chain.OPERATOR_FIELDS[distro]
                    profile[field] = settings["profiles"][distro][field] + "\n"
                    profile.pop("kickstart", None)
                    self.answer.write_text(profile[field])
                    args = ["--answer", self.answer]
                code, out, err = self.assemble(
                    "--json", *args, distro=distro, release=release, mode=mode
                )
                self.assertEqual(code, 0, (out, err))
                self.assertEqual(err, "")
                self.assertEqual(
                    json.loads(out),
                    {
                        "version": "iso-chain-assemble-v1",
                        "outcome": "passed",
                        "error": None,
                        "next_step": "build",
                    },
                )
                expected = {**settings, "profiles": {distro: profile}}
                self.assertEqual(self.output.read_bytes(), iso_chain._canonical_bytes(expected))
                self.assertEqual(self.output.stat().st_mode & 0o777, 0o600)
                canonical = self.output.read_bytes()
                self.output.unlink()
                code, err = self.wizard(
                    distro, release, mode, self.settings, self.profile, *args[1:], self.output, ""
                )
                self.assertEqual(code, 0, err)
                self.assertEqual(self.output.read_bytes(), canonical)
                self.output.unlink()

    def test_rejects_conflicts_and_bad_profiles(self):
        self.refused("--json", category="usage")
        self.refused("--mode", "private-mode", category="usage")
        self.refused("--answer", self.answer)
        self.refused(mode="keyed")
        self.refused(mode="operator")
        for value in (None, rhel_profile(), {**rocky_profile(), "operator_kickstart": "reboot\n"}):
            self.profile.write_text(json.dumps(value))
            self.refused()
        self.profile.write_text(json.dumps(rocky_profile()))
        settings = json.loads(self.settings.read_bytes())
        for edits in (
            {"login_user": "reader", "ssh_authorized_keys": [KEY]},
            {"operation_binding": "0" * 32},
            {"source": "private"},
            {"selected_profile": "other"},
            {"profiles": {}},
        ):
            self.settings.write_text(json.dumps({**settings, **edits}))
            self.refused()
        settings["profiles"]["rocky"]["kernel"]["size"] = 6.0
        self.settings.write_text(json.dumps(settings))
        self.refused()

    def test_bounded_regular_inputs_and_renderability(self):
        for path in (self.settings, self.profile):
            original = path.read_bytes()
            for invalid in (
                b"\xff",
                b'{"private":1,"private":2}',
                b"[" * 5000,
                original + b" " * iso_chain.MAX_MANIFEST_BYTES,
            ):
                path.write_bytes(invalid)
                self.refused()
            path.unlink()
            path.symlink_to(self.root / "private-missing")
            self.refused()
            path.unlink()
            path.write_bytes(original)
        self.settings.write_bytes((REPOSITORY / "examples/fedora-operator.json").read_bytes())
        profile = manifest_data()["profiles"]["fedora"]
        self.profile.write_text(json.dumps(profile))
        for answer in (b"\xff", b"reboot\r\n", b"x" * (2**20 - 1) + b"\n", b"x" * 2**20 + b"\n"):
            self.answer.write_bytes(answer)
            self.refused("--answer", self.answer, distro="fedora", release="44", mode="operator")
        profile["kickstart"]["size"] = -1
        self.profile.write_text(json.dumps(profile))
        self.answer.write_text("reboot\n")
        self.refused("--answer", self.answer, distro="fedora", release="44", mode="operator")

    def test_rejects_answer_aliases_and_release_mismatch(self):
        self.settings.write_bytes((REPOSITORY / "examples/rhel-operator.json").read_bytes())
        self.profile.write_text(json.dumps(rhel_profile("10.2")))
        self.answer.write_text("reboot\n")
        self.refused("--answer", self.answer, distro="rhel", mode="operator")
        self.profile.write_text(json.dumps(rhel_profile()) + "\n")
        self.answer.unlink()
        self.answer.hardlink_to(self.settings)
        self.refused("--answer", self.answer, distro="rhel", mode="operator")
        self.refused("--answer", self.profile, distro="rhel", mode="operator")

    def test_exclusive_publication(self):
        self.output.symlink_to(self.root / "missing")
        self.refused()
        self.output.unlink()
        link = os.link

        def race(source, output):
            self.output.write_text("winner")
            link(source, output)

        with mock.patch("os.link", side_effect=race):
            code, out, err = self.assemble()
        self.assertEqual(code, 2, (out, err))
        self.assertEqual(self.output.read_text(), "winner")
        self.assertEqual(set(self.root.iterdir()), {self.output, self.settings, self.profile})
        self.output = self.root / "private-missing" / "output"
        self.refused(category="io")


class ExampleConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.examples = REPOSITORY / "examples"

    def cli(self, *arguments):
        before = {path: path.read_bytes() for path in self.root.iterdir()}
        result = subprocess.run(
            [
                sys.executable,
                str(REPOSITORY / "scripts/iso_chain.py"),
                "validate-config",
                *map(str, arguments),
            ],
            cwd=self.root,
            env=dict(os.environ, PATH="", PYTHONDONTWRITEBYTECODE="1"),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.iterdir()})
        return result

    def test_manual_assembly_preserves_operator_answers_with_prepared_pins(self):
        guide = (REPOSITORY / "docs/guides/building-media.md").read_text()
        section = guide.split("## Assemble an operator profile\n", 1)
        self.assertEqual(len(section), 2, "missing operator assembly procedure")
        recipe = section[1].split("```python\n", 1)[1].split("```", 1)[0]
        for prepared in (
            manifest_data()["profiles"]["fedora"],
            rocky_profile(),
            rhel_profile(),
            ubuntu_profile(),
        ):
            name = prepared["distribution"]
            field = "operator_user_data" if name == "ubuntu" else "operator_kickstart"
            data = json.loads((self.examples / f"{name}-operator.json").read_bytes())
            answer = data["profiles"][name][field]
            prepared["minimum_memory_mib"] = 8192
            prepared["kernel"].update(size=42, sha256="e" * 64)
            prepared["initramfs"].update(size=43, sha256="f" * 64)
            if name == "ubuntu":
                prepared["live_iso"].update(size=44, sha256="0" * 64)
            else:
                prepared["repository"]["treeinfo"].update(size=44, sha256="0" * 64)
                prepared["repository"]["repomd"].update(size=45, sha256="9" * 64)

            for args in ([], ["answer"]):
                with self.subTest(name=name, args=args):
                    work = Path(self.enterContext(tempfile.TemporaryDirectory()))
                    (work / "operator.json").write_text(json.dumps(data))
                    (work / "profile.json").write_text(json.dumps(prepared))
                    if args:
                        answer += "\n"
                        (work / "answer").write_bytes(answer.encode())
                    subprocess.run(
                        [sys.executable, "-c", recipe, *args], cwd=work, check=True, timeout=10
                    )
                    output = work / "manifest.json"
                    expected = {**prepared, field: answer}
                    expected.pop("kickstart", None)
                    self.assertEqual(
                        json.loads(output.read_bytes()), {**data, "profiles": {name: expected}}
                    )
                    result = self.cli("--config", output)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_fedora_operator_example_embeds_the_starter_and_not_the_proof_fixture(self):
        starter = (REPOSITORY / "assets/kickstart/fedora-44-operator-starter.ks").read_text()
        profile = json.loads((self.examples / "fedora-operator.json").read_text())["profiles"][
            "fedora"
        ]
        self.assertEqual(profile["operator_kickstart"], starter)
        self.assertNotIn("kickstart", profile)
        for forbidden in ("poweroff", "installed-boot", "hvc0.service", "--iscrypted", "vda"):
            self.assertNotIn(forbidden, starter)
        self.assertTrue(starter.rstrip().endswith("reboot"))
        self.assertIn("--leavebootorder", starter)

    def test_fedora_operator_starter_selects_the_proof_fixture_environment(self):
        def environments(path):
            text = (REPOSITORY / path).read_text()
            return [line for line in text.splitlines() if line.startswith("@^")]

        starter = environments("assets/kickstart/fedora-44-operator-starter.ks")
        self.assertEqual(starter, environments("assets/kickstart/fedora-44-power9.ks"))
        self.assertNotIn("minimal-environment", "".join(starter))

    def indexed_examples(self):
        rows = {}
        for line in (self.examples / "README.md").read_text().splitlines():
            match = re.fullmatch(r"\| \[([^\]]+)\]\(([^)]+)\) \|.*\| `([^`]+)` \|", line)
            if match:
                name, link, form = match.groups()
                self.assertEqual(name, link, line)
                self.assertNotIn(name, rows, f"duplicate index row {name}")
                rows[name] = form
        return rows

    def test_index_covers_every_example_in_its_documented_form(self):
        rows = self.indexed_examples()
        on_disk = {path.name for path in self.examples.glob("*.json")}
        self.assertEqual(on_disk - rows.keys(), set(), "examples missing from examples/README.md")
        self.assertEqual(rows.keys() - on_disk, set(), "index links to missing example files")
        used = set()
        for name, form in sorted(rows.items()):
            with self.subTest(example=name):
                kind, *options = form.split()
                if kind in {"base", "block"}:
                    self.assertEqual(options, [])
                    continue
                if kind == "config":
                    self.assertEqual(options, [])
                    arguments = ("--config", self.examples / name)
                else:
                    self.assertEqual(kind, "target", f"unknown form {form!r}")
                    named = dict(option.split("=", 1) for option in options)
                    self.assertIn("base", named, form)
                    self.assertLessEqual(named.keys(), {"base", "block"}, form)
                    for value in named.values():
                        self.assertIn(value, rows, form)
                    used.update(named.values())
                    source = json.loads((self.examples / named["base"]).read_text())
                    base = self.root / "base.json"
                    base.write_text(
                        json.dumps({key: source[key] for key in ("version", "source", "profiles")})
                    )
                    arguments = ("--target", self.examples / name, "--base-config", base)
                    if "block" in named:
                        arguments += ("--block-config", self.examples / named["block"])
                result = self.cli(*arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("renderability: passed", result.stdout)
        for name, form in rows.items():
            if form in {"base", "block"}:
                self.assertIn(name, used, f"{name} is not named by any target row")

    def test_shipped_modes(self):
        modes = {
            "fedora": ("fedora", False),
            "rocky-interactive": ("rocky", False),
            "rhel-interactive": ("rhel", False),
            "opensuse-interactive": ("opensuse", False),
            "ubuntu-interactive": ("ubuntu", False),
            "rocky-unattended": ("rocky", True),
            "rhel-unattended": ("rhel", True),
            "ubuntu-unattended": ("ubuntu", True),
        }
        for name, (distribution, keyed) in modes.items():
            with self.subTest(example=name):
                path = self.examples / f"{name}.json"
                result = self.cli("--config", path)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertIn("renderability: passed", result.stdout)
                manifest, _, _ = iso_chain.load_manifest(path)
                self.assertEqual(len(manifest.profiles), 1)
                self.assertEqual(
                    manifest.profile(manifest.selected_profile).distribution, distribution
                )
                self.assertEqual(manifest.login_user is not None, keyed)
                self.assertEqual(bool(manifest.ssh_authorized_keys), keyed)

    def test_shipped_target_and_base(self):
        target, base = self.examples / "target.json", self.examples / "base.json"
        result = self.cli("--target", target, "--base-config", base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        manifest, _, _ = iso_chain.load_manifest_bytes(
            iso_chain.compose_target_manifest(target, base)
        )
        self.assertEqual(manifest.profile(manifest.selected_profile).distribution, "rocky")
        self.assertEqual(manifest.profile(manifest.selected_profile).release, "9.8")
        self.assertEqual(manifest.selected_profile, "rocky")

    def test_representative_invalid_edits(self):
        for edit in ("selection", "digest", "login", "target"):
            with self.subTest(edit=edit):
                name = "target" if edit == "target" else "rocky-unattended"
                data = json.loads((self.examples / f"{name}.json").read_bytes())
                if edit == "selection":
                    data["selected_profile"] = "missing"
                elif edit == "digest":
                    data["profiles"]["rocky"]["kernel"]["sha256"] = "invalid"
                elif edit == "login":
                    del data["ssh_authorized_keys"]
                else:
                    data["profile"] = "fedora-44"
                path = self.root / "invalid.json"
                path.write_text(json.dumps(data))
                arguments = (
                    ("--target", path, "--base-config", self.examples / "base.json")
                    if (edit == "target")
                    else ("--config", path)
                )
                result = self.cli(*arguments)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr.startswith("error: "), result.stderr)

    def test_preset_systems(self):
        for distro in ("rocky", "ubuntu"):
            source = json.loads((self.examples / f"{distro}-unattended.json").read_text())
            base = self.root / f"{distro}-base.json"
            base.write_text(
                json.dumps({key: source[key] for key in ("version", "source", "profiles")})
            )
            identities = []
            for system in ("a", "b"):
                target = self.examples / f"{distro}-system-{system}.json"
                block = self.examples / (
                    "ubuntu-block.json" if distro == "ubuntu" else "preset-block.json"
                )
                result = self.cli(
                    "--target", target, "--base-config", base, "--block-config", block
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                manifest = iso_chain.load_manifest_bytes(
                    iso_chain.compose_target_manifest(target, base, block)
                )[0]
                identities.append((manifest.lpar, manifest.network.mac, manifest.network.address))
                self.assertEqual(manifest.install.packages, ())
                self.assertEqual(manifest.login_user, "example_user")
                if distro == "ubuntu":
                    self.assertEqual(manifest.install.timezone, "Europe/London")
                    self.assertEqual(manifest.install.locale, "en_GB.UTF-8")
                    self.assertEqual(manifest.install.keyboard, "gb" if system == "b" else "us")
            self.assertTrue(all(a != b for a, b in zip(*identities, strict=True)))

    def test_rocky_london_settings(self):
        source = json.loads((self.examples / "rocky-unattended.json").read_text())
        base = self.root / "rocky-base.json"
        base.write_text(json.dumps({key: source[key] for key in ("version", "source", "profiles")}))
        block = self.examples / "rocky-london-block.json"
        for system, packages in (("a", ()), ("b", ("tmux",))):
            target = self.examples / f"rocky-london-system-{system}.json"
            result = self.cli("--target", target, "--base-config", base, "--block-config", block)
            self.assertEqual(result.returncode, 0, result.stderr)
            install = iso_chain.load_manifest_bytes(
                iso_chain.compose_target_manifest(target, base, block)
            )[0].install
            self.assertEqual(install.timezone, "Europe/London")
            self.assertEqual(install.locale, "en_GB.UTF-8")
            self.assertEqual(install.keyboard, "gb")
            self.assertEqual(install.packages, packages)


class JSONReportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.root / "PRIVATE_PATH_CANARY.json"
        self.config.write_text(json.dumps(manifest_data()))
        self.log = self.root / "console.log"
        self.log.write_text(valid_log())
        self.pcap = self.root / "capture.pcap"
        self.pcap.write_bytes(b"pcap")
        self.tool = self.root / "tcpdump"
        self.tool.write_text("#!/bin/sh\nexit 0\n")
        self.tool.chmod(0o700)
        self.environment = dict(os.environ, PATH=str(self.root), PYTHONDONTWRITEBYTECODE="1")

    def cli(self, *arguments, code=None):
        invocation = [str(REPOSITORY / "scripts/iso_chain.py")]
        if code is not None:
            invocation = ["-c", "from scripts import iso_chain; " + code]
        return subprocess.run(
            [sys.executable, *invocation, *map(str, arguments)],
            cwd=REPOSITORY,
            env=self.environment,
            capture_output=True,
            timeout=10,
            check=False,
        )

    def report(self, result, command, category=None, field=None):
        self.assertEqual(result.stderr, b"")
        expected = {
            "version": "iso-chain-report-v1",
            "command": command,
            "outcome": "passed" if category is None else "failed",
            "checks": (
                ["configuration", "renderability"]
                if command == "validate-config"
                else ["verification"]
            )
            if category is None
            else [],
            "error": None if category is None else {"category": category, "field": field},
        }
        self.assertEqual(
            result.stdout,
            json.dumps(expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            + b"\n",
        )
        self.assertEqual(result.returncode, 0 if category is None else 2)

    def test_successes_and_legacy_bytes(self):
        launcher = EvidenceTests()
        self.addCleanup(launcher.doCleanups)
        launcher.setUp()
        launcher.log.write_text(launcher.content())
        cases = [
            ("validate-config", ["--config", self.config]),
            ("verify-log", [self.log]),
            (
                "verify-launcher-log",
                ["--config", self.config, launcher.log, "--expected-profile", "fedora"],
            ),
            ("verify-pcap", [self.pcap]),
        ]
        for command, fixture_type in (
            ("verify-installer-evidence", InstallerEvidenceTests),
            ("verify-fedora-install-evidence", FedoraInstallEvidenceTests),
            ("verify-rocky-install-evidence", RockyInstallEvidenceTests),
            ("verify-ubuntu-install-evidence", UbuntuInstallEvidenceTests),
        ):
            fixture = fixture_type()
            self.addCleanup(fixture.doCleanups)
            fixture.setUp()
            if hasattr(fixture, "args"):
                values = vars(fixture.args())
            else:
                values = {
                    "record": fixture.paths["record.json"],
                    "config": fixture.paths["manifest.json"],
                    "install_console_log": fixture.paths["install-console.log"],
                    "boot_console_log": fixture.paths["boot-console.log"],
                    "access_log": fixture.paths["access.jsonl"],
                    "result": fixture.paths["result.json"],
                    "install_pcap": fixture.paths["install.pcap"],
                    "boot_pcap": fixture.paths["boot.pcap"],
                    "disk_hash_before": fixture.paths["disk-before.sha256"],
                    "disk_hash_after": fixture.paths["disk-after.sha256"],
                }
            cases.append(
                (
                    command,
                    [
                        part
                        for key, value in values.items()
                        for part in ("--" + key.replace("_", "-"), value)
                    ],
                )
            )
        for command, arguments in cases:
            with self.subTest(command=command):
                legacy = self.cli(command, *arguments)
                self.assertEqual(legacy.returncode, 0, legacy.stderr)
                self.assertEqual(legacy.stderr, b"")
                self.report(self.cli(command, *arguments, "--json"), command)
                # The opt-in must not affect a subsequent default invocation.
                self.assertEqual(self.cli(command, *arguments).stdout, legacy.stdout)
                if "--record" in arguments:
                    record = arguments[arguments.index("--record") + 1]
                    record.write_bytes(b'{"version":' + b"9" * 5000 + b"}")
                    self.report(self.cli(command, *arguments, "--json"), command, "validation")
                invalid = self.cli(command, "--json", "--PRIVATE_ARGUMENT_CANARY")
                self.report(invalid, command, "usage")

    def test_usage_help_and_flag_boundaries(self):
        for args in (
            ("--json",),
            ("--json", "--config"),
            ("--json", "--config", self.config, "--unexpected"),
        ):
            self.report(
                self.cli("validate-config", *args),
                "validate-config",
                "usage" if len(args) > 1 else "validation",
            )
        help_result = self.cli("validate-config", "--json", "--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertEqual(help_result.stderr, b"")
        self.assertIn(b"usage:", help_result.stdout)
        for args in (
            ("build", "--json"),
            ("validate-config", "--", "--json"),
            ("validate-config", "--js", "--config", self.config),
        ):
            result = self.cli(*args)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"usage:", result.stderr)
            self.assertEqual(result.stdout, b"")

    def test_private_content_and_safe_fields(self):
        for data, field in (
            (manifest_data(version=3), "version"),
            (manifest_data(source="https://PRIVATE_CREDENTIAL_CANARY@mirror.example"), "source"),
            (manifest_data(PRIVATE_UNKNOWN_CANARY="PRIVATE_VALUE_CANARY"), None),
            (manifest_data(profiles={"PRIVATE_PROFILE_CANARY": {}}), None),
        ):
            with self.subTest(field=field):
                self.config.write_text(json.dumps(data))
                self.report(
                    self.cli("validate-config", "--json", "--config", self.config),
                    "validate-config",
                    "validation",
                    field,
                )
        for content in (
            b"PRIVATE_JSON_CANARY",
            b'{"version":' + b"9" * 5000 + b"}",
            b" " * (iso_chain.MAX_MANIFEST_BYTES + 1),
        ):
            self.config.write_bytes(content)
            self.report(
                self.cli("validate-config", "--config", self.config, "--json"),
                "validate-config",
                "validation",
            )
        self.log.write_text("PRIVATE_LOG_CANARY")
        self.report(self.cli("verify-log", self.log, "--json"), "verify-log", "validation")
        self.report(
            self.cli("validate-config", "--config", self.root / "PRIVATE_MISSING", "--json"),
            "validate-config",
            "validation",
        )

    def test_tool_failures_and_timeout(self):
        self.tool.unlink()
        self.report(self.cli("verify-pcap", self.pcap, "--json"), "verify-pcap", "external-tool")
        self.tool.write_text("#!/bin/sh\necho PRIVATE_TOOL_CANARY >&2\nexit 7\n")
        self.tool.chmod(0o700)
        self.report(self.cli("verify-pcap", self.pcap, "--json"), "verify-pcap", "external-tool")
        code = (
            "import subprocess; from unittest.mock import patch; "
            "p=patch.object(iso_chain.subprocess, 'run', "
            "side_effect=subprocess.TimeoutExpired('PRIVATE_TOOL_CANARY',30)); "
            "p.start(); raise SystemExit(iso_chain.main())"
        )
        self.report(
            self.cli("verify-pcap", self.pcap, "--json", code=code), "verify-pcap", "external-tool"
        )

    def test_io_child_and_escaped_value_errors(self):
        for expression, category, status in (
            ("OSError('PRIVATE_IO_CANARY')", "io", 1),
            ("ValueError('PRIVATE_VALUE_CANARY')", "validation", 2),
            (
                "iso_chain.subprocess.CalledProcessError(7,'PRIVATE_CHILD_CANARY')",
                "external-tool",
                7,
            ),
        ):
            code = (
                "from unittest.mock import patch; "
                f"p=patch.object(iso_chain, 'verify_log', side_effect={expression}); "
                "p.start(); raise SystemExit(iso_chain.main())"
            )
            result = self.cli("verify-log", self.log, "--json", code=code)
            self.assertEqual(result.returncode, status)
            result.returncode = 2
            self.report(result, "verify-log", category)


FAKE_CHILD_TOOL = """#!{python}
import os, pathlib, sys
print("PRIVATE_CHILD_STDOUT_CANARY", flush=True)
print("PRIVATE_CHILD_STDERR_CANARY", file=sys.stderr, flush=True)
if sys.argv[1:] == ["--help"]:
    print("--no-hostonly --reproducible --include --install --force-drivers")
elif pathlib.Path(sys.argv[0]).name == "dracut":
    pathlib.Path(sys.argv[-1]).write_bytes(b"initramfs")
else:
    member = pathlib.Path(os.environ["FAKE_MEMBERS"] + sys.argv[6])
    pathlib.Path(sys.argv[7]).write_bytes(member.read_bytes())
sys.exit(int(os.environ["FAKE_STATUS"]))
"""
FAKE_QEMU_TOOL = """#!{python}
import os, pathlib, sys, time
print("PRIVATE_CHILD_STDOUT_CANARY", flush=True)
if pathlib.Path(sys.argv[0]).name == "qemu-img":
    pathlib.Path(sys.argv[4]).write_bytes(b"fresh")
    sys.exit(int(os.environ["FAKE_STATUS"]))
capture = None
for value in sys.argv:
    if value.startswith("filter-dump,"):
        capture = open(value.rsplit("file=", 1)[1], "wb")
    if value.startswith("file=") and "format=qcow2" in value:
        disk = pathlib.Path(value.split(",", 1)[0].split("=", 1)[1])
if disk.read_bytes() == b"fresh":
    if capture is not None:
        capture.write(b"pcap")
    disk.write_bytes(b"installed")
    sys.exit(0)
print("installed-boot: passed boot_id={boot_id}", "sys-r1 login:", sep="\\n", flush=True)
if "-no-reboot" in sys.argv:
    time.sleep(60)
"""
REPORT_CHECKS = {
    **dict.fromkeys(
        (
            "prepare-fedora-source",
            "prepare-rocky-source",
            "prepare-rhel-source",
            "prepare-opensuse-source",
            "prepare-ubuntu-source",
            "prepare-initramfs",
        ),
        ("preparation",),
    ),
    **dict.fromkeys(("install-fedora", "install-rocky", "install-ubuntu"), ("installation",)),
    "validate-external-source": ("source",),
}
EXTRACTION_FIXTURES = (
    ("prepare-fedora-source", FedoraSourceTests, 2),
    ("prepare-rocky-source", RockySourceTests, 2),
    ("prepare-rhel-source", RHELSourceTests, 2),
    ("prepare-ubuntu-source", UbuntuSourceTests, 3),
)
CHILD_STDOUT = b"PRIVATE_CHILD_STDOUT_CANARY\n"
CHILD_STDERR = b"PRIVATE_CHILD_STDERR_CANARY\n"
INITRAMFS_CLI = (
    "import platform; from pathlib import Path; from unittest.mock import patch; "
    "from scripts import iso_chain; "
    "patch.object(platform, 'machine', return_value='ppc64le').start(); "
    "iso_chain.KERNEL_MODULES = Path({modules!r}); "
    "iso_chain.CA_BUNDLE_CANDIDATES = (Path({bundle!r}),); "
    "raise SystemExit(iso_chain.main())"
)
INSTALL_CLI = (
    "from scripts import iso_chain; iso_chain.MAX_INSTALL_CAPTURE_BYTES = 1024; "
    "raise SystemExit(iso_chain.main())"
)


class CommandJSONReportTests(unittest.TestCase):
    """CLI reports for the commands ADR 0035 widens, and its refused set."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.members = self.root / "members"
        ubuntu = self.fixture(UbuntuSourceTests)
        members = {"/" + path: content for path, content in NETINST_IMAGES.items()}
        for member, content in {**members, **ubuntu.members}.items():
            target = self.members / member.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        self.environment = dict(
            os.environ,
            PATH=str(self.tools),
            PYTHONDONTWRITEBYTECODE="1",
            FAKE_MEMBERS=str(self.members),
            FAKE_STATUS="0",
        )

    def fixture(self, fixture_type):
        fixture = fixture_type()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        return fixture

    def tool(self, template, *names, **values):
        for name in names:
            path = self.tools / name
            path.write_text(template.format(python=Path(sys.executable).resolve(), **values))
            path.chmod(0o700)

    def cli(self, *arguments, code=None, **environment):
        invocation = ["-c", code] if code else [str(REPOSITORY / "scripts/iso_chain.py")]
        return subprocess.run(
            [sys.executable, *invocation, *map(str, arguments)],
            cwd=REPOSITORY,
            env={**self.environment, **environment},
            capture_output=True,
            timeout=60,
            check=False,
        )

    @staticmethod
    def options(namespace):
        return [
            part
            for key, value in vars(namespace).items()
            if key != "json"
            for part in ("--" + key.replace("_", "-"), value)
        ]

    def report(self, result, command, category=None, status=None):
        expected = {
            "version": "iso-chain-report-v1",
            "command": command,
            "outcome": "passed" if category is None else "failed",
            "checks": list(REPORT_CHECKS[command]) if category is None else [],
            "error": None if category is None else {"category": category, "field": None},
        }
        self.assertEqual(
            result.stdout,
            json.dumps(expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            + b"\n",
        )
        default = 0 if category is None else 2
        self.assertEqual(result.returncode, default if status is None else status, result.stderr)
        self.assertNotIn(b"PRIVATE_PATH_CANARY", result.stderr)
        self.assertNotIn(b"error:", result.stderr)

    def test_extraction_reports_and_routes_child_stdout_to_stderr(self):
        self.tool(FAKE_CHILD_TOOL, "xorriso")
        for command, fixture_type, children in EXTRACTION_FIXTURES:
            with self.subTest(command=command):
                fixture = self.fixture(fixture_type)
                text_output, json_output = fixture.root / "text", fixture.root / "json"
                text = self.cli(command, *self.options(fixture.args(output=text_output)))
                suffix = b"digest-source: mirror-sha256sum\n" if "rhel" in command else b""
                self.assertEqual(text.stdout, CHILD_STDOUT * children + suffix, text.stderr)
                self.assertEqual(text.stderr, CHILD_STDERR * children)
                self.assertEqual(text.returncode, 0)
                result = self.cli(
                    command, *self.options(fixture.args(output=json_output)), "--json"
                )
                self.report(result, command)
                self.assertEqual(result.stderr.count(CHILD_STDOUT), children)
                self.assertEqual(result.stderr.count(CHILD_STDERR), children)
                self.assertEqual(
                    (json_output / "profile.json").read_bytes(),
                    (text_output / "profile.json").read_bytes(),
                )
                closed = subprocess.run(
                    [
                        sys.executable,
                        REPOSITORY / "scripts/iso_chain.py",
                        command,
                        *map(str, self.options(fixture.args(output=fixture.root / "closed"))),
                        "--json",
                    ],
                    cwd=REPOSITORY,
                    env=self.environment,
                    stdout=subprocess.PIPE,
                    preexec_fn=lambda: os.close(2),
                    timeout=60,
                    check=False,
                )
                result.stdout, result.returncode = closed.stdout, closed.returncode
                self.report(result, command)

    def test_inspect_keeps_xorriso_stdout_off_the_contract_stream(self):
        self.tool(FAKE_CHILD_TOOL, "xorriso")
        embedded = json.dumps(
            manifest_data(profiles={"fedora": manifest_data()["profiles"]["fedora"]})
        ).encode()
        member = self.members / "iso-chain/config.json"
        member.parent.mkdir()
        member.write_bytes(embedded)
        iso = self.root / "media/launcher.iso"
        iso.parent.mkdir()
        iso.write_bytes(b"iso")
        manifest, canonical, digest = iso_chain.load_manifest_bytes(embedded)
        sha256 = hashlib.sha256(b"iso").hexdigest()
        result = iso_chain.media_result(manifest, digest, sha256, 3, None)
        for options, contract in (((), canonical), (("--result",), result)):
            with self.subTest(options=options):
                inspected = self.cli("inspect", iso, *options)
                self.assertEqual((inspected.returncode, inspected.stdout), (0, contract))
                self.assertEqual(inspected.stderr, CHILD_STDOUT + CHILD_STDERR)
                closed = subprocess.run(
                    [sys.executable, REPOSITORY / "scripts/iso_chain.py", "inspect", iso, *options],
                    cwd=REPOSITORY,
                    env=self.environment,
                    stdout=subprocess.PIPE,
                    preexec_fn=lambda: os.close(2),
                    timeout=60,
                    check=False,
                )
                self.assertEqual((closed.returncode, closed.stdout), (0, contract))
                self.assertEqual(sorted(path.name for path in iso.parent.iterdir()), [iso.name])

    def test_main_keeps_error_lines_off_stdout_when_stderr_is_closed(self):
        self.assert_error_exits_without_stderr(preexec_fn=lambda: os.close(2))

    def test_main_keeps_error_exit_codes_when_stderr_is_unwritable(self):
        with open(os.devnull, "rb") as read_only:
            self.assert_error_exits_without_stderr(stderr=read_only)
        reader, writer = os.pipe()
        os.close(reader)
        try:
            self.assert_error_exits_without_stderr(stderr=writer)
        finally:
            os.close(writer)

    def test_text_usage_errors_match_stdlib_argparse_output(self):
        stdlib = (
            "import argparse, sys\n"
            "from scripts import iso_chain\n"
            "iso_chain.TextArgumentParser.error = argparse.ArgumentParser.error\n"
            "sys.argv[0] = 'iso_chain.py'\n"
            "raise SystemExit(iso_chain.main())\n"
        )
        script = REPOSITORY / "scripts/iso_chain.py"
        for arguments in (("no-such-cmd",), ("verify-log",), ("verify-log", "--js", "log")):
            with self.subTest(arguments=arguments):
                ours, theirs = (
                    subprocess.run(
                        [sys.executable, *map(str, invocation), *arguments],
                        cwd=REPOSITORY,
                        env=self.environment,
                        capture_output=True,
                        timeout=60,
                        check=False,
                    )
                    for invocation in ((script,), ("-c", stdlib))
                )
                self.assertIn(b"error:", theirs.stderr)
                self.assertEqual(
                    (ours.returncode, ours.stdout, ours.stderr),
                    (theirs.returncode, theirs.stdout, theirs.stderr),
                )

    def assert_error_exits_without_stderr(self, **stderr):
        iso = self.root / "launcher.iso"
        iso.write_bytes(b"iso")
        missing = self.root / "PRIVATE_PATH_CANARY"
        interrupted = (
            "from scripts import iso_chain\n"
            "def interrupt(*_):\n"
            f"    raise iso_chain.Terminated({int(signal.SIGTERM)})\n"
            "iso_chain.verify_log = interrupt\n"
            "raise SystemExit(iso_chain.main())\n"
        )
        script = REPOSITORY / "scripts/iso_chain.py"
        for invocation, status, category in (
            ((script, "inspect", missing), 2, None),
            ((script, "inspect", iso), 1, None),
            (("-c", interrupted, "verify-log", missing), 128 + signal.SIGTERM, None),
            (("-c", interrupted, "verify-log", missing, "--json"), 128 + signal.SIGTERM, None),
            ((script, "no-such-cmd"), 2, None),
            ((script, "verify-log"), 2, None),
            ((script, "verify-log", "--js", missing), 2, None),
            ((script, "verify-log", missing, "--json"), 2, "validation"),
        ):
            with self.subTest(invocation=invocation[1:]):
                closed = subprocess.run(
                    [sys.executable, *map(str, invocation)],
                    cwd=REPOSITORY,
                    env=self.environment,
                    stdout=subprocess.PIPE,
                    timeout=60,
                    **stderr,
                    check=False,
                )
                if category is None:
                    self.assertEqual((closed.returncode, closed.stdout), (status, b""))
                else:
                    closed.stderr = b""
                    self.report(closed, "verify-log", category)

    def test_extraction_failures_report_their_categories_privately(self):
        for command, fixture_type, _ in EXTRACTION_FIXTURES:
            with self.subTest(command=command):
                fixture = self.fixture(fixture_type)
                canary = fixture.root / "PRIVATE_PATH_CANARY"
                arguments = [*self.options(fixture.args(output=canary)), "--json"]
                missing = self.cli(command, *arguments)
                self.report(missing, command, "io", status=1)
                self.assertEqual(missing.stderr, b"")
                self.tool(FAKE_CHILD_TOOL, "xorriso")
                failed = self.cli(command, *arguments, FAKE_STATUS="7")
                self.report(failed, command, "external-tool", status=7)
                self.assertEqual(failed.stderr, CHILD_STDOUT + CHILD_STDERR)
                (self.tools / "xorriso").unlink()
                canary.mkdir()
                exists = self.cli(command, *arguments)
                self.report(exists, command, "validation")
                self.assertEqual(exists.stderr, b"")
                self.assertFalse(list(fixture.root.glob(".iso-chain-*")))

    def test_opensuse_reports_without_a_child(self):
        fixture = self.fixture(OpenSUSESourceTests)
        text = self.cli("prepare-opensuse-source", *self.options(fixture.args()))
        self.assertEqual((text.returncode, text.stdout, text.stderr), (0, b"", b""))
        arguments = self.options(fixture.args(output=fixture.root / "json"))
        result = self.cli("prepare-opensuse-source", *arguments, "--json")
        self.report(result, "prepare-opensuse-source")
        self.assertEqual(result.stderr, b"")
        fixture.write_checksums(skip=("boot/ppc64le/linux",))
        arguments = self.options(fixture.args(output=fixture.root / "PRIVATE_PATH_CANARY"))
        failed = self.cli("prepare-opensuse-source", *arguments, "--json")
        self.report(failed, "prepare-opensuse-source", "validation")
        self.assertEqual(failed.stderr, b"")

    def test_initramfs_reports_and_routes_dracut_stdout_to_stderr(self):
        modules = self.root / "modules"
        (modules / "6.17.1").mkdir(parents=True)
        bundle = self.root / "ca.crt"
        bundle.write_text("certificate\n")
        code = INITRAMFS_CLI.format(modules=str(modules), bundle=str(bundle))
        output = self.root / "PRIVATE_PATH_CANARY.img"
        arguments = ["prepare-initramfs", "--kernel-version", "6.17.1", "--output", output]
        missing = self.cli(*arguments, "--json", code=code)
        self.report(missing, "prepare-initramfs", "validation")
        self.assertEqual(missing.stderr, b"")
        self.tool(FAKE_CHILD_TOOL, "dracut")
        failed = self.cli(*arguments, "--json", code=code, FAKE_STATUS="7")
        self.report(failed, "prepare-initramfs", "external-tool", status=7)
        self.assertFalse(output.exists())
        text = self.cli(*arguments, code=code)
        self.assertEqual((text.returncode, text.stdout), (0, CHILD_STDOUT), text.stderr)
        self.assertEqual(text.stderr, CHILD_STDERR)
        output.unlink()
        result = self.cli(*arguments, "--json", code=code)
        self.report(result, "prepare-initramfs")
        self.assertEqual(result.stderr, CHILD_STDOUT + CHILD_STDERR)
        self.assertEqual(output.read_bytes(), b"initramfs")
        exists = self.cli(*arguments, "--json", code=code)
        self.report(exists, "prepare-initramfs", "validation")
        self.assertEqual(exists.stderr, b"")
        host = self.cli(*arguments, "--json")
        self.report(host, "prepare-initramfs", "validation")

    def test_installs_report_and_never_report_an_external_tool(self):
        iso = self.root / "launcher.iso"
        iso.write_bytes(b"iso")
        login = {"ssh_authorized_keys": [KEY], "login_user": "core"}
        for command, data in (
            ("install-fedora", manifest_data()),
            ("install-rocky", rocky_manifest_data(**login)),
            ("install-ubuntu", ubuntu_manifest_data(**login)),
        ):
            with self.subTest(command=command):
                config = self.root / f"{command}-PRIVATE_PATH_CANARY.json"
                config.write_bytes(iso_chain.load_manifest_bytes(json.dumps(data).encode())[1])
                for name in ("qemu-img", "qemu-system-ppc64"):
                    (self.tools / name).unlink(missing_ok=True)
                run = functools.partial(self.install, command, iso, config)
                missing = run(f"{command}-missing", "--json")
                self.report(missing, command, "validation")
                self.assertEqual(missing.stderr, b"")
                self.tool(FAKE_QEMU_TOOL, "qemu-img", "qemu-system-ppc64", boot_id=SECOND_ID)
                failed = run(f"{command}-failed", "--json", FAKE_STATUS="7")
                self.report(failed, command, "validation")
                self.assertEqual(failed.stderr, b"")
                text = run(f"{command}-text")
                self.assertEqual((text.returncode, text.stdout, text.stderr), (0, b"", b""))
                result = run(f"{command}-json", "--json")
                self.report(result, command)
                self.assertEqual(result.stderr, b"")
                self.assertTrue((self.root / f"{command}-json/result.json").is_file())
                exists = run(f"{command}-json", "--json")
                self.report(exists, command, "validation")
                self.assertEqual(exists.stderr, b"")

    def install(self, command, iso, config, output, *extra, **environment):
        locations = ("--iso", iso, "--config", config, "--output", self.root / output)
        return self.cli(command, *locations, *extra, code=INSTALL_CLI, **environment)

    def test_external_source_reports_and_keeps_its_default_object(self):
        source = self.fixture(ExternalSourceTests)
        url = f"http://127.0.0.1:{source.server.server_address[1]}"
        data = external_manifest_data(url)
        data["profiles"] = {"private-profile-canary": data["profiles"]["fedora"]}
        data["selected_profile"] = "private-profile-canary"
        config = self.root / "PRIVATE_PATH_CANARY.json"
        config.write_text(json.dumps(data))
        manifest = iso_chain.load_manifest(config)[0]
        artifacts = iso_chain.validate_external_source(manifest, "private-profile-canary", 5)
        default = self.cli("validate-external-source", "--config", config)
        self.assertEqual((default.returncode, default.stderr), (0, b""))
        self.assertEqual(
            default.stdout,
            json.dumps(
                {"profile": "private-profile-canary", "artifacts": artifacts}, sort_keys=True
            ).encode()
            + b"\n",
        )
        result = self.cli("validate-external-source", "--config", config, "--json")
        self.report(result, "validate-external-source")
        self.assertEqual(result.stderr, b"")
        self.assertEqual(
            self.cli("validate-external-source", "--config", config).stdout, default.stdout
        )
        (source.tree / "repository/.treeinfo").write_bytes(b"PRIVATE_CONTENT_CANARY")
        mismatch = self.cli("validate-external-source", "--config", config, "--json")
        self.report(mismatch, "validate-external-source", "validation")
        self.assertEqual(mismatch.stderr, b"")
        data["source"] = ftp_source("PRIVATE_USER_CANARY:PRIVATE_PASSWORD_CANARY", "127.0.0.1:9")
        config.write_text(json.dumps(data))
        unreachable = self.cli(
            "validate-external-source", "--config", config, "--timeout-seconds", "1", "--json"
        )
        self.report(unreachable, "validate-external-source", "validation")
        self.assertEqual(unreachable.stderr, b"")

    def test_usage_errors_report_for_every_widened_command(self):
        for command in REPORT_CHECKS:
            with self.subTest(command=command):
                result = self.cli(command, "--json", "--PRIVATE_ARGUMENT_CANARY")
                self.report(result, command, "usage")
                self.assertEqual(result.stderr, b"")
                self.assertIn(command, iso_chain.JSON_COMMANDS)

    def test_refused_commands_keep_the_text_usage_path(self):
        for arguments in (
            ("build", "--json"),
            ("inspect", "--json"),
            ("inspect", "--result", "--json"),
            ("container-build", "--json"),
            ("container-prepare-initramfs", "--json"),
            ("smoke", "--json"),
            ("serve-source", "--json"),
        ):
            with self.subTest(arguments=arguments):
                result = self.cli(*arguments)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"usage:", result.stderr)
                self.assertNotIn(arguments[0], iso_chain.JSON_COMMANDS)
