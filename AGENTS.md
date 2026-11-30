# For agents working in this repository

This is libvpx 1.17.0 plus VP9 encoder speed patches for
[fit4](https://github.com/hiinaspace/fit4). Read `FIT4.md` first: it says what
changed, what was measured and what is known to be wrong. Upstream's own files
(`README`, `CONTRIBUTING.md`) describe upstream, not this fork.

## If you were asked to check the speed-up on this machine

Follow `fit4-bench/README.md`. Route 1 (`fit4 bench`) needs no compiler and
takes a few minutes. Route 2 builds both sides natively and takes about an
hour of a quiet machine.

- Ask before starting an hour of full-CPU work on someone's desktop. The
  timings are only usable when little else is running; `ab.py` marks each
  timed round clean or not and says so in its summary.
- Build both sides with the same compiler and flags. A different compiler or
  hardening setting moves the result by more than several of the patches do.
- Report the JSON, not a sentence. It carries the CPU model, the settings and
  every round. Say which route you ran and whether all rounds were clean.
- "No speed-up", "incompatible" and "slower" are results. Report them the same
  way.
- A result goes to the owner of the machine first. Post it as an issue on this
  repository only if they ask you to.

## If you were asked to change the encoder

- Scope is VP9, two-pass good quality, `--cpu-used` 2 to 4, row-mt, 8-bit.
  A change must not alter one-pass or real-time behaviour, and output must not
  depend on the thread count.
- Say whether a change preserves output. If it should, prove it: `ab.py`
  compares the two builds' output byte for byte in every case. If it does not,
  report the XPSNR change at matched size next to the time saved.
- Unit tests: configure with `--enable-unit-tests`, then
  `./test_libvpx --gtest_filter='*Variance*:*Subpel*:*Trans32x32*:*SAD*:*Quant*:*VPxEncoderThreadTest*'`.
  These need no test data.
- The release library's version string (`v1.17.0-fit4.N`, first line of
  `CHANGELOG`) is how fit4 recognises it. Bump N when the library's behaviour
  changes.
