#!/bin/sh
# clips.sh: fetch the three test clips and write the y4m files ab.py reads into data/.
# Needs curl, sha256sum and an ffmpeg. About 85 MB of download, 2.5 GB of y4m.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
url=https://github.com/hiinaspace/libvpx-fit4/releases/download/clips-1
mkdir -p "$here/data"
cd "$here/data"
while read -r sum name; do
  [ -f "$name" ] || curl -fL --retry 3 -o "$name" "$url/$name"
  echo "$sum  $name" | sha256sum -c -
  c=${name%_720p60.mp4}
  [ -f "${c}_720p60.y4m" ] || ffmpeg -nostdin -hide_banner -v error -i "$name" -an -pix_fmt yuv420p "${c}_720p60.y4m"
  [ -f "${c}_540p30.y4m" ] || ffmpeg -nostdin -hide_banner -v error -i "$name" -an \
    -vf "fps=fps=30,scale=960:540:flags=lanczos,format=yuv420p" "${c}_540p30.y4m"
done <<'EOF'
feb3c965215e943ac635d6ff7849a0e4774cf5e4ef3161a43d507e27f3498849 quake_720p60.mp4
02254be93a8bd9d04c6a3c44b4a993d4b6377722410b1b1494d132e6c5c87d81 city_720p60.mp4
f569cbcd6ff6515ebb26af2dde862a73edc39176a33f0ac00c959069b2229a79 scifi_720p60.mp4
EOF
ls -la "$here/data"
