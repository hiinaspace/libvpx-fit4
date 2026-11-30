"""A/B speed and output comparison of two vpxenc builds on fit4's VP9 settings.

Usage: python3 ab.py <baseline-builddir> <candidate-builddir> [--quick] [--runs N] [--out FILE]
Each build directory holds a vpxenc (static, or with its libvpx.so* beside it and
$ORIGIN in its RUNPATH). Method and reading the output: README.md here.

Timing needs a quiet machine. Each unit (one clip at one size) waits for the
1-minute load to drop below 2 and marks a timed round "clean" only when other
processes used under half a core during it. Set FIT4_AB_WRAP to a command
prefix (for example "nice -n 5") to run every unit under it.
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

CLIPS = ["quake", "city", "scifi"]
# res -> (target kbps, tile columns as fit4 computes them, kf max dist = whole clip)
RES = {
    "720p60": dict(kbps=1000, tiles=2, frames=360),
    "540p30": dict(kbps=600, tiles=1, frames=180),
}
QUALITY_SCALES = (0.7, 1.0, 1.4)  # x target kbps, for the matched-size XPSNR comparison


ONLY: str | None = None  # --only: keep entries whose name contains this substring


def entries(mode: str) -> list[dict]:
    if mode == "quick":
        clips, cpus = ["quake"], [4]
    else:
        clips, cpus = CLIPS, [2, 3, 4]
    out = []
    for clip in clips:
        for res in RES:
            for cpu in cpus:
                out.append(dict(clip=clip, res=res, cpu=cpu, threads=4, passes=2))
                if mode == "full":
                    out.append(dict(clip=clip, res=res, cpu=cpu, threads=8, passes=2))
                    out.append(dict(clip=clip, res=res, cpu=cpu, threads=4, passes=1))
    return [e for e in out if ONLY is None or ONLY in ename(e)]


def unit_key(e: dict, mode: str) -> str:
    """Entries are timed in locked units of at most ~12 minutes each."""
    return f"{e['clip']}_{e['res']}" + (f"_c{e['cpu']}" if mode == "full" else "")


def ename(e: dict) -> str:
    return f"{e['clip']}_{e['res']}_c{e['cpu']}_t{e['threads']}_p{e['passes']}"


def vpx_args(e: dict, kbps: float | None = None) -> list[str]:
    """fit4's ffmpeg libvpx-vp9 options (src/fit4/encode.py) as vpxenc flags.

    The arnr values are not fit4's choice: ffmpeg's libvpxenc.c has legacy
    option aliases (arnr_max_frames/arnr_strength/arnr_type) sharing storage
    with the -1 defaults, and their defaults 0/3/3 win, so every ffmpeg
    libvpx-vp9 encode sends ARNR_MAXFRAMES=0, STRENGTH=3, TYPE=3 (seen with
    -v debug). Without these flags vpxenc's output differs from ffmpeg's.
    """
    r = RES[e["res"]]
    return [
        "--codec=vp9", "--good", f"--cpu-used={e['cpu']}", "--row-mt=1",
        f"--tile-columns={r['tiles']}", f"--threads={e['threads']}",
        f"--kf-max-dist={r['frames']}", "--auto-alt-ref=6", "--lag-in-frames=25",
        "--enable-tpl=1", "--aq-mode=0", "--end-usage=vbr",
        f"--target-bitrate={round(kbps or r['kbps'])}", "--color-space=bt709",
        "--arnr-maxframes=0", "--arnr-strength=3", "--arnr-type=3",
        "--ivf", "-q",
    ]  # fmt: skip


def y4m(e: dict) -> Path:
    return DATA / f"{e['clip']}_{e['res']}.y4m"


def pass_args(e: dict, fpf: Path, p: int) -> list[str]:
    if e["passes"] == 1:
        return ["--passes=1"]
    return ["--passes=2", f"--pass={p}", f"--fpf={fpf}"]


def first_pass(vpxenc: str, e: dict, fpf: Path, kbps: float | None = None) -> None:
    if e["passes"] == 2:
        subprocess.run(
            [vpxenc, *vpx_args(e, kbps), *pass_args(e, fpf, 1), "-o", "/dev/null", str(y4m(e))],
            check=True,
        )


FOREIGN_MAX = 0.5  # a timed run is "clean" if other processes used < this many cores on average
EXTRA_RUNS = 4  # rounds added (at most) when a build has fewer than --runs clean runs


def busy_s() -> float:
    """Machine-wide non-idle CPU seconds so far (/proc/stat, all CPUs)."""
    f = open("/proc/stat").readline().split()[1:]
    user, nice, system, idle, iowait, irq, softirq, steal = map(int, f[:8])
    return (user + nice + system + irq + softirq + steal) / os.sysconf("SC_CLK_TCK")


def timed(cmds: list[list[str]]) -> tuple[float, float, float]:
    """Run cmds concurrently; return (wall s, user+sys CPU s summed, foreign CPU s).

    foreign = machine-wide busy CPU during the run minus the encodes' own, i.e.
    what everything else on the host did meanwhile (interference detector).
    """
    b0 = busy_s()
    t0 = time.perf_counter()
    procs = [subprocess.Popen(c) for c in cmds]
    cpu = 0.0
    for p in procs:
        _, status, ru = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
        if p.returncode != 0:
            raise RuntimeError(f"encode failed rc={p.returncode}: {' '.join(p.args)}")
        cpu += ru.ru_utime + ru.ru_stime
    wall = time.perf_counter() - t0
    return wall, cpu, max(0.0, busy_s() - b0 - cpu)


def clean_min(vals: list[float], foreign: list[float], walls: list[float]) -> tuple[float, int]:
    """Min over clean runs (all runs if none is clean) and the clean count."""
    ok = [v for v, f, w in zip(vals, foreign, walls) if f / w < FOREIGN_MAX]
    return min(ok or vals), len(ok)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def xpsnr(enc: Path, ref: Path) -> float:
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(enc), "-i", str(ref),
         "-lavfi", "[0:v][1:v]xpsnr=shortest=1", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    m = re.search(r"XPSNR\s+y:\s*([\d.]+)\s+u:\s*([\d.]+)\s+v:\s*([\d.]+)", r.stderr)
    if not m:
        raise RuntimeError("no XPSNR line:\n" + r.stderr[-2000:])
    y, u, v = map(float, m.groups())
    return (4 * y + u + v) / 6


def kbps_of(path: Path, e: dict) -> float:
    r = RES[e["res"]]
    fps = 60 if e["res"].endswith("60") else 30
    return path.stat().st_size * 8 / (r["frames"] / fps) / 1000


def interp(xs: list[float], ys: list[float], x: float, slack: float = 0.03) -> float | None:
    """Piecewise-linear y(x) on sorted xs; extrapolates the end segment up to
    `slack` beyond the range (x is log bitrate, so 0.03 = 3% in bitrate); else None."""
    pts = sorted(zip(xs, ys))
    if not pts[0][0] - slack <= x <= pts[-1][0] + slack:
        return None
    segs = list(zip(pts, pts[1:]))
    for (x0, y0), (x1, y1) in segs:
        if x0 <= x <= x1:
            break
    else:
        (x0, y0), (x1, y1) = segs[0] if x < pts[0][0] else segs[-1]
    return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def quality(builds: dict[str, str], e: dict, work: Path) -> dict:
    """Encode at three bitrates with each build; candidate dB at baseline's sizes.

    Untimed, so the six encodes (and their XPSNR runs) go in parallel.
    """
    jobs = [(t, s) for t in builds for s in QUALITY_SCALES]
    kb = {s: RES[e["res"]]["kbps"] * s for s in QUALITY_SCALES}
    fpf = {j: work / f"q_{j[0]}_{j[1]}.fpf" for j in jobs}
    out = {j: work / f"q_{j[0]}_{j[1]}.ivf" for j in jobs}

    def par(cmds: list[list[str]]) -> None:
        for p in [subprocess.Popen(c) for c in cmds]:
            if p.wait() != 0:
                raise RuntimeError(f"quality encode failed: {' '.join(p.args)}")

    if e["passes"] == 2:
        par([[builds[t], *vpx_args(e, kb[s]), *pass_args(e, fpf[(t, s)], 1), "-o", "/dev/null", str(y4m(e))] for t, s in jobs])
    par([[builds[t], *vpx_args(e, kb[s]), *pass_args(e, fpf[(t, s)], 2), "-o", str(out[(t, s)]), str(y4m(e))] for t, s in jobs])
    with ThreadPoolExecutor(len(jobs)) as ex:
        xp = dict(zip(jobs, ex.map(lambda j: xpsnr(out[j], y4m(e)), jobs)))
    curves = {
        t: [dict(target_kbps=kb[s], kbps=kbps_of(out[(t, s)], e), xpsnr=xp[(t, s)]) for s in QUALITY_SCALES]
        for t in builds
    }
    b, c = curves["base"], curves["cand"]
    lc = [math.log(p["kbps"]) for p in c]
    diffs = []
    for p in b:
        v = interp(lc, [q["xpsnr"] for q in c], math.log(p["kbps"]))
        if v is not None:
            diffs.append(v - p["xpsnr"])
    return dict(curves=curves, db_at_matched_size=(sum(diffs) / len(diffs)) if diffs else None, n_matched=len(diffs))


def cpu_model() -> str:
    try:
        return next(ln.split(":", 1)[1].strip() for ln in open("/proc/cpuinfo") if ln.startswith("model name"))
    except (OSError, StopIteration):
        return "unknown"


def wait_load(limit: float = 2.0, max_s: int = 900) -> float:
    t0 = time.time()
    while os.getloadavg()[0] >= limit and time.time() - t0 < max_s:
        time.sleep(10)
    return os.getloadavg()[0]


def stage(vpxenc: str, dst: Path) -> str:
    """Fresh byte-for-byte copies of vpxenc and its libvpx.so* in dst; returns the copy.

    The same machine code ran ~6% slower from one file than from a fresh copy
    of it on another filesystem, so where a binary's file came from matters. Staging both builds as freshly written files, at paths of the
    same length (base/ cand/), takes that and argv/env layout out of the A/B.
    Plain read/write, not copy_file_range, so btrfs cannot reflink the extents.
    """
    src = Path(vpxenc).parent
    dst.mkdir()
    names = ["vpxenc"] + sorted(p.name for p in src.glob("libvpx.so*") if p.is_file())
    for name in names:
        data = (src / name).read_bytes()  # follows symlinks
        (dst / name).write_bytes(data)
        os.chmod(dst / name, 0o755)
    out = dst / "vpxenc"
    if len(names) > 1:
        ldd = subprocess.run(["ldd", str(out)], capture_output=True, text=True, check=True).stdout
        if str(dst / "libvpx.so") not in ldd:
            raise RuntimeError(f"staged {out} does not load its own libvpx.so (rpath lacks $ORIGIN?):\n{ldd}")
    return str(out)


def run_unit(base: str, cand: str, ents: list[dict], runs: int) -> list[dict]:
    """One locked unit (see unit_key). Must already hold the lock."""
    load0 = wait_load()
    results = []
    with tempfile.TemporaryDirectory(prefix="fit4ab-") as td:
        work = Path(td)
        srcs = {"base": base, "cand": cand}
        builds = {t: stage(v, work / t) for t, v in srcs.items()}  # for first passes and quality encodes
        for e in ents:
            n = ename(e)
            fpf = {t: work / f"{n}_{t}.fpf" for t in builds}
            for t, v in builds.items():
                first_pass(v, e, fpf[t])
            fpf_same = e["passes"] == 1 or filecmp.cmp(fpf["base"], fpf["cand"], shallow=False)
            m = {t: dict(cpu=[], wall=[], foreign=[], tput_wall=[], tput_cpu=[], tput_foreign=[], sha=set()) for t in builds}

            def n_clean() -> int:
                return min(
                    sum(f / w < FOREIGN_MAX for f, w in zip(m[t][fk], m[t][wk]))
                    for t in builds for fk, wk in (("foreign", "wall"), ("tput_foreign", "tput_wall"))
                )  # fmt: skip

            i = 0
            while i < runs or (n_clean() < runs and i < runs + EXTRA_RUNS):
                order = list(builds) if i % 2 == 0 else list(builds)[::-1]
                # A fresh staged copy per round: one staged instance of identical
                # bits measured ~5% slower than others, steadily, for its whole
                # life; min over rounds skips such.
                rd = work / f"r{i}"
                rd.mkdir()
                rb = {t: stage(srcs[t], rd / t) for t in builds}
                for t in order:
                    v = rb[t]
                    outs = [work / f"{n}_{t}_{k}.ivf" for k in range(4)]
                    cmd = lambda o: [v, *vpx_args(e), *pass_args(e, fpf[t], 2), "-o", str(o), str(y4m(e))]  # noqa: E731
                    wall, cpu, fo = timed([cmd(outs[0])])
                    m[t]["wall"].append(wall)
                    m[t]["cpu"].append(cpu)
                    m[t]["foreign"].append(fo)
                    m[t]["sha"].add(sha(outs[0]))
                    tw, tc, tf = timed([cmd(o) for o in outs])
                    m[t]["tput_wall"].append(tw)
                    m[t]["tput_cpu"].append(tc)
                    m[t]["tput_foreign"].append(tf)
                    m[t]["sha"].update(sha(o) for o in outs)
                shutil.rmtree(rd)
                i += 1
            deterministic = all(len(m[t]["sha"]) == 1 for t in builds)
            bitexact = fpf_same and deterministic and m["base"]["sha"] == m["cand"]["sha"]
            r = dict(entry=e, name=n, bitexact=bitexact, first_pass_identical=fpf_same,
                     deterministic=deterministic, load_at_unit_start=load0)  # fmt: skip
            for t in builds:
                mm = m[t]
                cpu_s, n1 = clean_min(mm["cpu"], mm["foreign"], mm["wall"])
                wall_s, _ = clean_min(mm["wall"], mm["foreign"], mm["wall"])
                tput_wall_s, n4 = clean_min(mm["tput_wall"], mm["tput_foreign"], mm["tput_wall"])
                tput_cpu_s, _ = clean_min(mm["tput_cpu"], mm["tput_foreign"], mm["tput_wall"])
                r[t] = dict(
                    cpu_s=cpu_s, wall_s=wall_s, tput_wall_s=tput_wall_s, tput_cpu_s=tput_cpu_s,
                    clean_runs=n1, clean_tput_runs=n4,
                    runs=dict(cpu=mm["cpu"], wall=mm["wall"], foreign=mm["foreign"], tput_wall=mm["tput_wall"],
                              tput_foreign=mm["tput_foreign"]),
                    sha=sorted(mm["sha"]), kbps=kbps_of(work / f"{n}_{t}_0.ivf", e),
                )  # fmt: skip
            for k in ("cpu_s", "wall_s", "tput_wall_s"):
                r[k.replace("_s", "_pct")] = 100 * (r["cand"][k] / r["base"][k] - 1)
            if not bitexact:
                r["quality"] = quality(builds, e, work)
            results.append(r)
            r["clean"] = min(r[t][k] for t in builds for k in ("clean_runs", "clean_tput_runs")) >= runs
            print(f"  {n}: cpu {r['cpu_pct']:+.1f}% wall {r['wall_pct']:+.1f}% tput {r['tput_wall_pct']:+.1f}%"
                  f" bitexact={bitexact} rounds={i} clean={r['clean']}", file=sys.stderr, flush=True)  # fmt: skip
    return results


def geomean_pct(xs: list[float]) -> float:
    return 100 * (math.exp(sum(math.log(1 + x / 100) for x in xs) / len(xs)) - 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("cand")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--quick", action="store_const", dest="mode", const="quick")
    g.add_argument("--full", action="store_const", dest="mode", const="full")
    ap.add_argument("--runs", type=int, help="timed rounds per build per entry (default 3); min over clean rounds is reported")
    ap.add_argument("--out", help="result JSON path (default fit4-bench/results/<time>-<cand>.json)")
    ap.add_argument("--only", help="only entries whose name contains this, e.g. quake_540p30_c3_t8 (with --full for 8-thread/1-pass ones)")
    ap.add_argument("--unit", help=argparse.SUPPRESS)  # internal: run one locked unit, write JSON here
    ap.add_argument("--unit-key", help=argparse.SUPPRESS)
    a = ap.parse_args()
    mode = a.mode or "default"
    global ONLY
    ONLY = a.only
    if a.runs is None:
        a.runs = 3
    base = str(Path(a.base).resolve() / "vpxenc")
    cand = str(Path(a.cand).resolve() / "vpxenc")
    for v in (base, cand):
        if not os.access(v, os.X_OK):
            sys.exit(f"ab: no vpxenc at {v}")

    if a.unit:
        ents = [e for e in entries(mode) if unit_key(e, mode) == a.unit_key]
        Path(a.unit).write_text(json.dumps(run_unit(base, cand, ents, a.runs)))
        return

    if not entries(mode):
        sys.exit(f"ab: --only {a.only!r} matches no entry in mode {mode}")
    for e in entries(mode):
        if not y4m(e).exists():
            sys.exit(f"ab: missing clip {y4m(e)} (run clips.sh)")
    units = list(dict.fromkeys(unit_key(e, mode) for e in entries(mode)))
    results = []
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="fit4ab-units-") as td:
        for k, uk in enumerate(units):
            uj = Path(td) / f"{uk}.json"
            print(f"ab: unit {k + 1}/{len(units)} {uk} (waiting for load < 2)", file=sys.stderr, flush=True)
            argv = [sys.executable, "-I", __file__, a.base, a.cand, f"--runs={a.runs}", f"--unit={uj}", f"--unit-key={uk}"]
            if a.mode:
                argv.append(f"--{a.mode}")
            if a.only:
                argv.append(f"--only={a.only}")
            subprocess.run([*shlex.split(os.environ.get("FIT4_AB_WRAP", "")), *argv], check=True)
            results += json.loads(uj.read_text())

    dbs = [r["quality"]["db_at_matched_size"] for r in results
           if not r["bitexact"] and r["quality"]["db_at_matched_size"] is not None]
    summary = dict(
        n=len(results),
        all_bitexact=all(r["bitexact"] for r in results),
        all_clean=all(r.get("clean", False) for r in results),
        geomean_cpu_pct=geomean_pct([r["cpu_pct"] for r in results]),
        geomean_wall_pct=geomean_pct([r["wall_pct"] for r in results]),
        geomean_tput_wall_pct=geomean_pct([r["tput_wall_pct"] for r in results]),
        mean_db_at_matched_size=(
            # entries whose curves did not overlap (db None) are left out, not counted as 0 dB
            None if not dbs else sum(dbs) / len(dbs)
        ),
        n_db_missing=sum(1 for r in results if not r["bitexact"] and r["quality"]["db_at_matched_size"] is None),
    )

    def info(d: str) -> str:
        p = Path(d) / "fit4-build.info"
        return p.read_text() if p.exists() else ""

    doc = dict(
        mode=mode, runs=a.runs, started=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
        seconds=time.time() - t0, cpu=cpu_model(),
        base=dict(dir=Path(a.base).resolve().name, info=info(a.base)),
        cand=dict(dir=Path(a.cand).resolve().name, info=info(a.cand)),
        summary=summary, results=results,
    )  # fmt: skip
    out = Path(a.out) if a.out else HERE / "results" / f"{time.strftime('%Y%m%d-%H%M%S')}-{Path(a.cand).resolve().name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1))

    print(f"{'entry':32} {'exact':>5} {'cpu base':>8} {'cand':>7} {'cpu%':>6} {'wall%':>6} {'tput%':>6} {'dB':>6} clean")
    for r in results:
        db = "" if r["bitexact"] else f"{r['quality']['db_at_matched_size'] or float('nan'):+.3f}"
        print(f"{r['name']:32} {'yes' if r['bitexact'] else 'NO':>5} {r['base']['cpu_s']:8.2f} {r['cand']['cpu_s']:7.2f}"
              f" {r['cpu_pct']:+6.1f} {r['wall_pct']:+6.1f} {r['tput_wall_pct']:+6.1f} {db:>6} {'yes' if r.get('clean') else 'NO'}")  # fmt: skip
    s = summary
    print(f"geomean: cpu {s['geomean_cpu_pct']:+.2f}%  wall {s['geomean_wall_pct']:+.2f}%  tput {s['geomean_tput_wall_pct']:+.2f}%"
          f"  all bit-exact: {s['all_bitexact']}  all clean: {s['all_clean']}"
          + ("" if s["mean_db_at_matched_size"] is None else f"  mean dB at matched size: {s['mean_db_at_matched_size']:+.3f}"))  # fmt: skip
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
