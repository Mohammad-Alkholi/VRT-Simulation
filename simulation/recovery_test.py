#!/usr/bin/env python3
"""
Recovery Verification Testing Model - test runner (ISS project, Phase 2).

One run = create (or reuse) a dataset, record SHA-256 hashes, back it up with
rsync, verify the backup, cause a controlled failure, restore, verify again,
time every step and write PASS/FAIL with the reason.

Two restore modes are compared:
  proposed : backup verified against the manifest, damage detected with hashes,
             targeted rsync restore with --checksum, hashes re-checked after.
  baseline : plain "rsync -a backup/ source/" and the exit code is trusted
             (what most simple backup scripts do).

Everything happens inside --workdir. Nothing outside it is touched.
"""
import argparse, csv, hashlib, json, os, random, shutil, subprocess, sys, time
from pathlib import Path

SIZES = {            # name: (number of files, min bytes, max bytes)
    "small":  (100,   4_000,  200_000),
    "medium": (1000,  4_000,  200_000),
    "large":  (5000,  4_000,  400_000),
}
SCENARIOS = ["delete_one", "corrupt_one", "delete_many", "backup_corrupt"]
CHUNK = 1 << 20


# ---------------------------------------------------------------- dataset
def make_dataset(root: Path, size: str, seed: int = 42):
    n, lo, hi = SIZES[size]
    rnd = random.Random(seed)
    words = ("backup restore verify hash rsync integrity recovery file data test "
             "linux python manifest failure report time pass fail").split()
    root.mkdir(parents=True)
    for i in range(n):
        sub = root / f"dir_{i % 10:02d}"
        sub.mkdir(exist_ok=True)
        length = rnd.randint(lo, hi)
        if i % 3 == 0:   # one third text files, the rest binary
            text = " ".join(rnd.choice(words) for _ in range(length // 6))
            (sub / f"doc_{i:05d}.txt").write_text(text[:length])
        else:
            (sub / f"blob_{i:05d}.bin").write_bytes(rnd.randbytes(length))


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def build_manifest(root: Path) -> dict:
    return {str(p.relative_to(root)): sha256_file(p)
            for p in sorted(root.rglob("*")) if p.is_file()}


def compare(root: Path, manifest: dict):
    """Return (missing, changed) relative paths compared with the manifest."""
    missing, changed = [], []
    for rel, digest in manifest.items():
        p = root / rel
        if not p.exists():
            missing.append(rel)
        elif sha256_file(p) != digest:
            changed.append(rel)
    return missing, changed


def dir_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


# ---------------------------------------------------------------- failures
def flip_bytes_keep_metadata(p: Path, rnd: random.Random, nbytes: int = 16):
    """Silent corruption: change bytes in the middle, keep size and mtime."""
    st = p.stat()
    data = bytearray(p.read_bytes())
    start = len(data) // 2
    for k in range(nbytes):
        data[start + k] ^= 0xFF
    p.write_bytes(bytes(data))
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))


def inject(scenario: str, src: Path, bak: Path, files: list, rnd: random.Random):
    victims = []
    if scenario == "delete_one":
        victims = [rnd.choice(files)]
        (src / victims[0]).unlink()
    elif scenario == "corrupt_one":
        victims = [rnd.choice(files)]
        flip_bytes_keep_metadata(src / victims[0], rnd)
    elif scenario == "delete_many":
        victims = rnd.sample(files, max(1, len(files) // 10))
        for v in victims:
            (src / v).unlink()
    elif scenario == "backup_corrupt":
        # the backup copy rots silently, then the original is lost
        victims = [rnd.choice(files)]
        flip_bytes_keep_metadata(bak / victims[0], rnd)
        (src / victims[0]).unlink()
    return victims


# ---------------------------------------------------------------- one run
def timed(fn, *a, **k):
    t0 = time.perf_counter()
    out = fn(*a, **k)
    return out, time.perf_counter() - t0


def rsync(args):
    return subprocess.run(["rsync"] + args, capture_output=True, text=True).returncode


def run_once(pristine: Path, work: Path, size: str, scenario: str, mode: str, run: int):
    src, bak = work / "source", work / "backup"
    for d in (src, bak):
        if d.exists():
            shutil.rmtree(d)
    shutil.copytree(pristine, src, copy_function=shutil.copy2)
    rnd = random.Random(1000 + run)

    manifest, t_manifest = timed(build_manifest, src)
    code, t_backup = timed(rsync, ["-a", f"{src}/", f"{bak}/"])
    if code != 0:
        sys.exit("backup failed")
    victims = inject(scenario, src, bak, list(manifest), rnd)

    r = dict(size=size, scenario=scenario, mode=mode, run=run, files=len(manifest),
             mbytes=round(dir_bytes(pristine) / 1e6, 1), victims=len(victims),
             t_manifest=t_manifest, t_backup=t_backup)

    if mode == "baseline":
        code, t_restore = timed(rsync, ["-a", f"{bak}/", f"{src}/"])
        r.update(t_backup_verify=0.0, t_detect=0.0, t_restore=t_restore, t_verify=0.0,
                 reported="PASS" if code == 0 else "FAIL",
                 reason="rsync exit code 0" if code == 0 else f"rsync exit code {code}")
    else:
        (bad_bak_missing, bad_bak), t_bv = timed(compare, bak, manifest)
        (missing, changed), t_detect = timed(compare, src, manifest)
        damaged = missing + changed
        untrusted = set(bad_bak + bad_bak_missing)
        to_restore = [f for f in damaged if f not in untrusted]
        listfile = work / "restore_list.txt"
        listfile.write_text("\n".join(to_restore) + "\n")
        code, t_restore = timed(rsync, ["-a", "--checksum", f"--files-from={listfile}",
                                        f"{bak}/", f"{src}/"])
        (m2, c2), t_verify = timed(compare, src, manifest)
        ok = code == 0 and not m2 and not c2
        reason = ("all files match the manifest" if ok else
                  f"{len(untrusted)} backup file(s) failed verification; "
                  f"{len(m2)} missing and {len(c2)} changed after restore")
        r.update(t_backup_verify=t_bv, t_detect=t_detect, t_restore=t_restore,
                 t_verify=t_verify, reported="PASS" if ok else "FAIL", reason=reason)

    # ground truth (the experimenter's own check, not part of the timed recovery)
    gm, gc = compare(src, manifest)
    r["actual"] = "INTACT" if not gm and not gc else "DAMAGED"
    r["correct_verdict"] = (r["reported"] == "PASS") == (r["actual"] == "INTACT")
    r["t_recovery"] = r["t_backup_verify"] + r["t_detect"] + r["t_restore"] + r["t_verify"]
    return r


def main():
    ap = argparse.ArgumentParser(description="Backup and recovery test runner")
    ap.add_argument("--workdir", default="./rrt_work")
    ap.add_argument("--sizes", nargs="+", default=list(SIZES))
    ap.add_argument("--scenarios", nargs="+", default=SCENARIOS)
    ap.add_argument("--modes", nargs="+", default=["proposed", "baseline"])
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out", default="results.csv")
    a = ap.parse_args()

    work = Path(a.workdir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    rows = []
    for size in a.sizes:
        pristine = work / f"pristine_{size}"
        if not pristine.exists():
            make_dataset(pristine, size)
        for scenario in a.scenarios:
            for mode in a.modes:
                for run in range(1, a.runs + 1):
                    r = run_once(pristine, work, size, scenario, mode, run)
                    rows.append(r)
                    print(f"[{r['reported']}] size={size:<6} scenario={scenario:<14} mode={mode:<8} "
                          f"run={run} recovery={r['t_recovery']:.3f}s actual={r['actual']} "
                          f"| {r['reason']}", flush=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nSaved {len(rows)} runs to {a.out}")


if __name__ == "__main__":
    main()
