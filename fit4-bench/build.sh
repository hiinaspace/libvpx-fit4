#!/bin/sh
# build.sh <git-ref> <builddir> [configure args...]: build a static vpxenc of <git-ref>
# (for example v1.17.0 or fit4) into <builddir> for ab.py. 8-bit only, like the fit4 wheel.
# CC, CXX, CFLAGS and LDFLAGS are passed through, so the same call builds both sides of
# an A/B with the same compiler. Needs git, make, nasm or yasm, and a C/C++ compiler.
set -eu
[ $# -ge 2 ] || { echo "usage: build.sh <git-ref> <builddir> [configure args...]" >&2; exit 2; }
root=$(cd "$(dirname "$0")/.." && pwd)
ref=$1; mkdir -p "$2/src" "$2/obj"; out=$(cd "$2" && pwd); shift 2
git -C "$root" archive "$ref" | tar -x -C "$out/src"
cd "$out/obj"
# configure honours $AS; nix-shell and some toolchain setups export AS=as, which cannot
# assemble the x86 .asm files. Keep it only when it names nasm or yasm.
case "${AS:-}" in *nasm|*yasm|"") ;; *) unset AS ;; esac
../src/configure --disable-shared --enable-static --enable-vp9 --enable-vp8 \
  --disable-vp9-highbitdepth --enable-runtime-cpu-detect --disable-docs --disable-unit-tests "$@" > configure.log 2>&1 \
  || { tail -30 configure.log >&2; exit 1; }
make -j"$(nproc)" > make.log 2>&1 || { tail -40 make.log >&2; exit 1; }
cp vpxenc "$out/vpxenc"
{
  echo "ref=$ref $(git -C "$root" rev-parse "$ref")"
  echo "cc=$(sed -n 's/^CC=//p' libs-*.mk | head -1) cflags=${CFLAGS:-} args=$*"
} > "$out/fit4-build.info"
echo "$out/vpxenc"
