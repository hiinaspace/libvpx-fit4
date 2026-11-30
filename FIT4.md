# libvpx-fit4

A fork of libvpx 1.17.0 with VP9 encoder speed work for
[fit4](https://github.com/hiinaspace/fit4), a tool that fits a video clip under
a size limit by repeated two-pass VP9 encodes. Branch `fit4` is upstream tag
`v1.17.0` plus the patches below. Nothing here has been proposed upstream.

Scope: VP9, two-pass good quality, `--cpu-used` 2 to 4, row-mt, 8-bit, x86-64.
Other modes are meant to be unchanged but were not measured.

## What changed

Output-preserving (byte-identical to the step before, checked case by case):

- TPL lookahead motion and intra searches run on all row-mt workers; the
  propagation stays serial.
- AVX-512 `vpx_fdct32x32` and `vpx_fdct32x32_rd`, AVX-512 four-at-a-time SAD for
  32- and 64-wide blocks, batched SAD in the big-diamond search, a memoised
  variance in the full-pixel diamond search.
- Small removals of wasted work in TPL, the trellis and the token buffer, and
  AVX2 sub-pixel variance for more block sizes (four commits are backports of upstream
  commits and keep their authors).

Output-changing:

- `adaptive_rd_thresh` stays on under row-mt, with per-row counters, so a
  threaded encode no longer searches more modes than a single-threaded one and
  output does not depend on thread count.
- Four search shortcuts for two-pass good mode: a cheaper TPL lookahead
  (speeds 2-4), model-based partition early termination (speeds 2-3, 480p and
  up), the big-diamond pattern at the RD motion-search sites (speeds 2-3; frames
  classified as graphics or animation keep the stock pattern and its exhaustive
  retry), and a tighter model-RD prune (speeds 2-4).

## Measured

One Ryzen 7 9800X3D, 18 cases (three 6-second game clips, 720p60 at 1000 kbps and
540p30 at 600 kbps, speeds 2, 3, 4), second pass, 4 threads, against the
distribution build of 1.17.0. Built 8-bit only (`--disable-vp9-highbitdepth`)
with clang 23, no hardening flags and PGO: 42% less CPU time, 50% less wall
time for one encode, 46% less for four at once. XPSNR at matched size against
stock: +0.02 dB on average, -0.10 dB in the worst case. About 17 points of the
CPU saving come from the build choices and work on unpatched source too.

Not checked: quality by eye or by any metric other than XPSNR; other CPUs;
one-pass and real-time modes.

## Known issues

- Switching one encoder instance from real-time to good-quality mode
  mid-stream: a reviewer found a race there, a fix is in, but a runtime check
  of the switch still fails. fit4 never does this.
- With `CONFIG_NON_GREEDY_MV` the cheaper-lookahead half-pel stop is not
  applied.

## Using it from fit4

`fit4-wheel/` builds a release `libvpx.so.12` (8-bit only, hardening flags on,
no PGO, glibc 2.28 and up) and packs it into a wheel;
`.github/workflows/fit4-wheel.yml` runs that. The library reports its version
as `v1.17.0-fit4.N`. ffmpeg prints that string when it opens the encoder, so a
caller that puts the wheel's directory on `LD_LIBRARY_PATH` can check that this
library, and not the distribution's, did the encode. It stands in for a
distribution `libvpx.so.12` only: an ffmpeg linked against another libvpx
soname, or statically, ignores it.

The release recipe is slower than the measured build above (no PGO, hardening
on) and has not been measured yet.

## Tests

`test_libvpx` with the filter
`*Variance*:*Subpel*:*Trans32x32*:*SAD*:*Quant*:*VPxEncoderThreadTest*`
passes (1,601 tests) on a non-high-bit-depth build. The thread test now also
compares hashes of compressed packets, and the RD transform test demands
equality with the C version.

The patches were written by AI agents working for Hiina; each commit names the
model in an `Assisted-by` trailer. Licence and patent grant are upstream's
(`LICENSE`, `PATENTS`).
