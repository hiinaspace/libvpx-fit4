"""smoke.py <libdir>: encode a tiny synthetic clip two-pass with the built vpxenc and
check that the library names itself with the -fit4 suffix."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

libdir = Path(sys.argv[1]).resolve()
env = {**os.environ, "LD_LIBRARY_PATH": str(libdir)}
w, h, n = 320, 180, 30
with tempfile.TemporaryDirectory() as td:
    y4m = Path(td) / "in.y4m"
    with y4m.open("wb") as f:
        f.write(f"YUV4MPEG2 W{w} H{h} F30:1 Ip A1:1 C420jpeg\n".encode())
        for i in range(n):
            f.write(b"FRAME\n")
            f.write(bytes(((x + 3 * i) ^ (y + i)) & 0xFF for y in range(h) for x in range(w)))
            f.write(bytes([128]) * (w * h // 2))
    out = Path(td) / "out.ivf"
    args = [str(libdir / "vpxenc"), "--codec=vp9", "--good", "--cpu-used=3", "--row-mt=1", "--threads=4",
            "--target-bitrate=200", "--end-usage=vbr", "--lag-in-frames=25", "--auto-alt-ref=6", "--enable-tpl=1",
            "--ivf", f"--fpf={td}/fpf", "--passes=2"]  # fmt: skip
    for p in (1, 2):
        subprocess.run([*args, f"--pass={p}", "-o", str(out), str(y4m)], env=env, check=True)
    size = out.stat().st_size
    assert size > 2000, size
lib = (libdir / "libvpx.so.12").read_bytes()
assert b"v1.17.0-fit4." in lib, "version suffix missing from the library"
print("ok: output bytes", size)
