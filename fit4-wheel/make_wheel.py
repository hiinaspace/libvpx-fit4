"""make_wheel.py <libdir> <outdir>: pack the built libvpx.so.12 into a wheel.

The wheel holds one Python module, `libvpx_fit4`, whose `lib_dir()` is the
directory to put on LD_LIBRARY_PATH, the library itself, and upstream's
LICENSE, PATENTS and AUTHORS. No build backend is involved: a wheel is a zip
with three metadata files, written here so the platform tag is explicit.
"""

import base64
import hashlib
import sys
import zipfile
from pathlib import Path

NAME = "libvpx_fit4"
TAG = "py3-none-manylinux_2_28_x86_64"
INIT = '''"""A libvpx.so.12 with VP9 two-pass speed work, for fit4. See FIT4.md."""

from pathlib import Path

VERSION = "{vpx}"  # what ffmpeg prints when it opens the encoder


def lib_dir() -> Path:
    """The directory holding libvpx.so.12, for LD_LIBRARY_PATH."""
    return Path(__file__).parent / "lib"
'''


def main() -> None:
    libdir, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    root = Path(__file__).resolve().parent.parent
    info = dict(line.split("=", 1) for line in (libdir / "build-info.txt").read_text().splitlines())
    vpx = info["version"]  # v1.17.0-fit4.N
    base, n = vpx.removeprefix("v").split("-fit4.")
    version = f"{base}.{n}"
    dist = f"{NAME}-{version}.dist-info"
    files: dict[str, bytes] = {
        f"{NAME}/__init__.py": INIT.format(vpx=vpx).encode(),
        f"{NAME}/lib/libvpx.so.12": (libdir / "libvpx.so.12").read_bytes(),
        f"{NAME}/build-info.txt": (libdir / "build-info.txt").read_bytes(),
        f"{NAME}/FIT4.md": (root / "FIT4.md").read_bytes(),
    }
    for f in ("LICENSE", "PATENTS", "AUTHORS"):
        files[f"{dist}/licenses/{f}"] = (root / f).read_bytes()
    files[f"{dist}/METADATA"] = (
        "Metadata-Version: 2.4\n"
        f"Name: libvpx-fit4\nVersion: {version}\n"
        "Summary: libvpx 1.17.0 with VP9 two-pass encoder speed work, as a drop-in libvpx.so.12 for fit4\n"
        "Home-page: https://github.com/hiinaspace/libvpx-fit4\n"
        "License-Expression: BSD-3-Clause\n"
        "License-File: LICENSE\nLicense-File: PATENTS\nLicense-File: AUTHORS\n"
        "Requires-Python: >=3.9\n"
    ).encode()
    files[f"{dist}/WHEEL"] = (
        f"Wheel-Version: 1.0\nGenerator: make_wheel.py\nRoot-Is-Purelib: false\nTag: {TAG}\n"
    ).encode()
    record = []
    for name, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.append(f"{name},sha256={digest},{len(data)}")
    record.append(f"{dist}/RECORD,,")
    files[f"{dist}/RECORD"] = ("\n".join(record) + "\n").encode()
    outdir.mkdir(parents=True, exist_ok=True)
    whl = outdir / f"{NAME}-{version}-{TAG}.whl"
    with zipfile.ZipFile(whl, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zi.external_attr = (0o755 if name.endswith(".so.12") else 0o644) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    print(whl)


if __name__ == "__main__":
    main()
