# fit4-bench: measuring this fork against stock libvpx

Two ways to check the speed-up on your own machine.

## 1. Through fit4 (no compiler)

On Linux x86-64 with `uv` and an ffmpeg that links a shared `libvpx.so.12`:

    uvx --from git+https://github.com/hiinaspace/fit4 fit4 bench

It runs the same two-pass VP9 encode with the distribution's libvpx and with the
wheel from this repository, through your ffmpeg, and prints a table plus a JSON
file. "incompatible" is a valid result (your ffmpeg links another libvpx, or
links it statically). Open an issue here with the JSON either way.

## 2. Native builds and the full A/B (any architecture)

    fit4-bench/clips.sh                                  # fetch clips, write y4m (2.5 GB)
    fit4-bench/build.sh v1.17.0 /tmp/vpx/stock           # same compiler and flags
    fit4-bench/build.sh fit4    /tmp/vpx/fit4            # for both sides
    python3 fit4-bench/ab.py /tmp/vpx/stock /tmp/vpx/fit4 --out result.json

`ab.py` needs Python 3.10+, `ffmpeg` with the `xpsnr` filter (7.1 or newer) and
a quiet machine. `--quick` runs one clip at one speed (a few minutes); the
default is 18 cases (three clips, 720p60 at 1000 kbps and 540p30 at 600 kbps,
`--cpu-used` 2, 3, 4), 4 threads, row-mt, two-pass good quality, which takes
most of an hour.

What it does per case: a first pass per build, then the second pass timed at
least three times per build, interleaved, each from a freshly written copy of
the binary. It reports the minimum CPU and wall time over rounds in which other
processes used under half a core ("clean"), and the time for four encodes run
at once ("tput"). When the two outputs differ it also encodes at 0.7x and 1.4x
the bitrate and reports the XPSNR difference at matched size, in dB. Two builds
of the same source measured 0.13% apart on the reference machine; treat
anything under about 1.5% for one case, or 0.5% for the geometric mean, as noise.

Build choices matter as much as the patches. To separate them, build stock and
`fit4` with identical `CC`, `CFLAGS` and configure arguments, as above. To try
PGO, build with `CFLAGS=-fprofile-generate LDFLAGS=-fprofile-generate`, run a
few encodes of the clips, merge the profiles and rebuild with `-fprofile-use`;
use different clips or settings for training than for the measurement if you
want an honest number.

On ARM or anything else that is not x86-64, the AVX-512 and AVX2 work does
nothing, and the threading and search changes still apply. Nobody has measured
that yet.

## The clips

`quake_720p60.mp4`, `city_720p60.mp4` and `scifi_720p60.mp4` are six-second
game recordings, 1280x720 at 60 fps, x264 at CRF 8, attached to the `clips-1`
release. The recorder releases the recordings under CC0 1.0; the games
shown belong to their makers. The 540p30 files are scaled from these, so
numbers differ slightly from the ones in `FIT4.md`, which used the original
1080p recordings.
