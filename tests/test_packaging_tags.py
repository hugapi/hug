"""Check both native headers before installing a wheel. No native execution."""

import io
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

CHECKER = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "tools/check_wheel.py")
)
VERIFY = CHECKER["verify_native_tags"]
VERIFY_PLATFORM = CHECKER["verify_native_platform"]


def elf(machine):
    header = bytearray(64)
    header[:7] = b"\x7fELF\x02\x01\x01"
    header[18:20] = machine.to_bytes(2, "little")
    return bytes(header)


def pe(machine):
    header = bytearray(154)
    header[:2] = b"MZ"
    header[60:64] = (128).to_bytes(4, "little")
    header[128:132] = b"PE\0\0"
    header[132:134] = machine.to_bytes(2, "little")
    header[152:154] = b"\x0b\x02"
    return bytes(header)


def verify(platform, native, command, *, metadata=None):
    with ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr("info/WHEEL", metadata or f"Tag: cp311-abi3-{platform}\n")
        archive.writestr("native", native)
        archive.writestr("command", command)
        VERIFY(archive, "info", platform, "native", "command")


class NativeWheelTags(unittest.TestCase):
    def test_single_executable_does_not_require_hug_metadata(self):
        for tag, expected, other in [
            ("musllinux_1_2_aarch64", elf(183), elf(62)),
            ("win_amd64", pe(0x8664), pe(0xAA64)),
        ]:
            with self.subTest(tag=tag), ZipFile(io.BytesIO(), "w") as archive:
                archive.writestr("designer", expected)
                archive.writestr("other", other)
                VERIFY_PLATFORM(archive, tag, "designer")
                with self.assertRaisesRegex(ValueError, "Architecture of other"):
                    VERIFY_PLATFORM(archive, tag, "other")
                with self.assertRaisesRegex(ValueError, "at least one"):
                    VERIFY_PLATFORM(archive, tag)

    def test_single_macos_executable_must_match_advertised_slices(self):
        with ZipFile(io.BytesIO(), "w") as archive:
            archive.writestr("designer", b"mock")
            with patch("subprocess.check_output", return_value="arm64"):
                VERIFY_PLATFORM(archive, "macosx_11_0_arm64", "designer")
                with self.assertRaisesRegex(ValueError, "macosx_11_0_arm64"):
                    VERIFY_PLATFORM(archive, "macosx_11_0_universal2", "designer")

    def test_reject_unknown_and_multiple_platform_claims(self):
        for tag in (
            "any",
            "any.linux_x86_64",
            "linux_aarch64.linux_x86_64",
            "manylinux_invalid_x86_64",
            "win32",
        ):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, "platform"):
                verify(tag, elf(62), elf(62))

    def test_match_architecture_in_both_files(self):
        for tag, expected, other in [
            ("linux_x86_64", elf(62), elf(183)),
            ("manylinux_2_28_x86_64", elf(62), elf(183)),
            ("linux_aarch64", elf(183), elf(62)),
            ("win_amd64", pe(0x8664), pe(0xAA64)),
            ("win_arm64", pe(0xAA64), pe(0x8664)),
        ]:
            with self.subTest(tag=tag):
                verify(tag, expected, expected)
                with self.assertRaisesRegex(ValueError, "Architecture of native"):
                    verify(tag, other, expected)
                with self.assertRaisesRegex(ValueError, "Architecture of command"):
                    verify(tag, expected, other)

    def test_reject_wrong_format_truncation_and_unsupported_machines(self):
        for header in [
            b"",
            pe(0x8664),
            elf(62)[:20],
            elf(0),
            b"\x7fELF\x01" + elf(62)[5:],
        ]:
            with self.assertRaises(ValueError):
                verify("linux_x86_64", header, elf(62))
        for header in [
            b"MZ",
            elf(62),
            pe(0x8664)[:134],
            pe(0),
            pe(0x8664)[:-2] + b"\x0b\x01",
        ]:
            with self.assertRaises(ValueError):
                verify("win_amd64", pe(0x8664), header)

    def test_reject_misleading_internal_tag(self):
        for metadata in [
            "Wheel-Version: 1.0\n",
            "Tag: cp311-abi3-linux_aarch64\n",
            "Tag: cp311-abi3-linux_x86_64\nTag: cp311-abi3-win_amd64\n",
        ]:
            with self.assertRaisesRegex(ValueError, "WHEEL tag"):
                verify("linux_x86_64", elf(62), elf(62), metadata=metadata)
