#!/bin/sh
# build-lib.sh <outdir>: build the release libvpx.so.12 that the fit4 wheel carries.
#
# Builds from a clean export of HEAD, so the version string comes from the
# first line of CHANGELOG (v1.17.0-fit4.N) and not from `git describe`. ffmpeg
# prints that string when it opens the encoder, which is how fit4 tells this
# library from the distribution's.
#
# Recipe: 8-bit only, distribution-style hardening flags, no PGO, the features
# a distribution libvpx has (so it can stand in for libvpx.so.12 under an
# existing ffmpeg). Needs clang (or CC/CXX), nasm or yasm, make, git.
# Work files go in <outdir>/work.
set -eu
[ $# -eq 1 ] || { echo "usage: build-lib.sh <outdir>" >&2; exit 2; }
src=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$1/work/src" "$1/work/build"
out=$(cd "$1" && pwd)
git -C "$src" archive HEAD | tar -x -C "$out/work/src"
cd "$out/work/build"
harden="-fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=2"
CC=${CC:-clang} CXX=${CXX:-clang++} LDFLAGS="-Wl,-z,relro,-z,now" \
  ../src/configure \
    --enable-shared --disable-static --enable-pic --enable-runtime-cpu-detect \
    --enable-vp8 --enable-vp9 --disable-vp9-highbitdepth \
    --enable-postproc --enable-vp9-postproc --enable-multithread \
    --enable-spatial-resampling --enable-temporal-denoising --enable-vp9-temporal-denoising \
    --enable-examples --disable-docs --disable-unit-tests --disable-debug \
    --extra-cflags="$harden" --extra-cxxflags="$harden" > configure.log 2>&1 \
  || { tail -30 configure.log >&2; exit 1; }
make -j"$(nproc)" > make.log 2>&1 || { tail -40 make.log >&2; exit 1; }
lib=$(ls libvpx.so.*.*.*)
${STRIP:-strip} --strip-unneeded -o "$out/libvpx.so.12" "$lib"
cp vpxenc "$out/vpxenc"
ver=$(sed -n 's/^#define VERSION_STRING_NOSP *"\(.*\)"/\1/p' vpx_version.h)
case "$ver" in *-fit4.*) ;; *) echo "build-lib.sh: version '$ver' has no -fit4. suffix" >&2; exit 1 ;; esac
{
  echo "version=$ver"
  echo "source=$(git -C "$src" rev-parse HEAD)"
  echo "cc=$(${CC:-clang} --version | head -1)"
  echo "cflags=$harden"
  echo "configure=$(sed -n 's/^static const char\* const cfg = "\(.*\)";/\1/p' vpx_config.c)"
} > "$out/build-info.txt"
cat "$out/build-info.txt"
