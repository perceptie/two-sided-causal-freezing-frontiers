#!/usr/bin/env python3
"""Standalone one-command verification script for the paper:
'Selective resource freezing for multi-robot rescheduling under partial observation'.

Runs with the Python 3 standard library only (no external packages required).
Verifies:
  1. SHA-256 digests of every tracked artifact file (SHA256SUMS or esm2_contents_sha256.json).
  2. All 64 unit tests across the exact two-sided closure, primal-dual split,
     layered partial-commit, pinned rollout, and clipped stability radius modules.
  3. All 120 auxiliary rational LPs, plus both errors at 31 price crossings.
  4. Headline empirical metrics across Gate 0 and Studies 1--6, including exact
     Study 6 transaction replay SHA-256 receipts.
  5. Enumeration of the guarantee families, the split construction and policy totals.
  6. Diagnostic stress replay, the warehouse case and Study 2 controls and tests.
  7. All 350 fixed-frontier dual witnesses and optima, with exact arithmetic.
  8. All 180 pairs of two-sided activation and recheck records, without retiming.
"""
import csv
import shutil
from contextlib import contextmanager
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_data_dir() -> Path:
    if (ROOT / "data" / "study_summary.csv").exists():
        return ROOT / "data"
    if (ROOT / "study_summary.csv").exists():
        return ROOT
    raise FileNotFoundError("Could not locate study_summary.csv in repository or archive root.")


def check_digests() -> int:
    sums_file = ROOT / "SHA256SUMS"
    esm_json = ROOT / "esm2_contents_sha256.json"
    checked = 0
    if sums_file.exists():
        for line in sums_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            expected, rel = line.split("  ", 1)
            target = ROOT / rel
            assert target.exists(), f"Missing file in SHA256SUMS: {rel}"
            actual = sha256_file(target)
            assert actual == expected, f"SHA-256 mismatch for {rel}: {actual} != {expected}"
            checked += 1
        print(f"[PASS] SHA256SUMS verified: {checked}/{checked} files match.")
    elif esm_json.exists():
        mapping = json.loads(esm_json.read_text(encoding="utf-8"))
        for rel, expected in sorted(mapping.items()):
            target = ROOT / rel
            assert target.exists(), f"Missing archive file: {rel}"
            actual = sha256_file(target)
            assert actual == expected, f"SHA-256 mismatch for {rel}: {actual} != {expected}"
            checked += 1
        print(f"[PASS] esm2_contents_sha256.json verified: {checked}/{checked} files match.")
    else:
        raise FileNotFoundError("Neither SHA256SUMS nor esm2_contents_sha256.json found.")
    return checked


@contextmanager
def source_tree():
    if (ROOT / "code" / "fapr" / "tests").is_dir():
        yield ROOT, ROOT / "supplementary"
        return
    with tempfile.TemporaryDirectory(prefix="replication_") as td:
        tree = Path(td)
        with tarfile.open(ROOT / "source_snapshot_blinded.tar.gz", "r:gz") as tf:
            for entry in tf:
                if not (entry.isdir() or entry.isfile()) or Path(entry.name).is_absolute() or ".." in Path(entry.name).parts:
                    raise ValueError(f"Unexpected archive member {entry.name}")
                if entry.isfile():
                    path = tree / entry.name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tf.extractfile(entry) as src, path.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
        (tree / "data").mkdir(exist_ok=True)
        for name in ("source_candidates.json", "stability_certificates.csv", "mission_rows.csv",
                     "semantics_exact.json","study6_forensic_case.json","calibration.json","calibration_samples.json"):
            shutil.copyfile(ROOT / name, tree / "data" / name)
        yield tree, ROOT


def run_unit_tests(tree: Path) -> None:
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", "fapr/tests", "-v"],
        cwd=str(tree / "code"), capture_output=True, text=True,
    )
    combined = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0 or "Ran 64 tests" not in combined or "OK" not in combined:
        print(combined)
        raise RuntimeError(f"Unit test suite failed (exit {proc.returncode}).")
    print("[PASS] Unit test suite passed: 64/64 tests OK (stdlib-only execution).")


def check_metrics(data_dir: Path) -> None:
    # Gate 0
    gate = json.loads((data_dir / "soundness_2s_pass.json").read_text(encoding="utf-8"))
    tot_checks = gate["nominal"]["task_start_finish_pairs"] + gate["shock_4x"]["task_start_finish_pairs"]
    assert tot_checks == 126000, tot_checks
    for k in ("nominal", "shock_4x"):
        assert gate[k]["lb_violations"] == 0
        assert gate[k]["must_start_false_positives"] == 0
        assert gate[k]["doom_false_positives"] == 0

    # Study 1 fixed-candidate cross-latency
    with (data_dir / "fixed_candidate_hierarchy.csv").open(encoding="utf-8") as f:
        frows = list(csv.DictReader(f))
    for cohort, expected_total in (("all_600", 600), ("original_360", 360)):
        by_m = {}
        for r in frows:
            if r["cohort"] == cohort:
                by_m[r["method"]] = by_m.get(r["method"], 0) + int(r["trace_equal_old"])
        for m, cnt in by_m.items():
            assert cnt == expected_total, (cohort, m, cnt)

    # Study 2 primary paired contrast & Oracle gap recovery
    with (data_dir / "primary_baseline_contrasts.csv").open(encoding="utf-8") as f:
        prows = list(csv.DictReader(f))
    assert len(prows) == 1088, len(prows)
    b_safe = next(
        r for r in prows
        if r["group"] == "B" and r["level"] == "seed_block"
        and r["method"] == "fapr_2s_layered" and r["reference"] == "fapr_safe"
        and r["metric"] == "makespan"
    )
    assert abs(float(b_safe["mean_difference"]) - (-87.846)) < 0.002, b_safe["mean_difference"]
    assert b_safe["p_exact"] == "1/512", b_safe["p_exact"]
    assert abs(float(b_safe["holm_primary_p"]) - 0.01171875) < 1e-12, b_safe["holm_primary_p"]

    with (data_dir / "oracle_gap_recovery.csv").open(encoding="utf-8") as f:
        orows = list(csv.DictReader(f))
    b_rec = next(r for r in orows if r["group"] == "B" and r["method"] == "fapr_2s_layered")
    assert abs(float(b_rec["aggregate"]) * 100.0 - 91.96) < 0.02, b_rec["aggregate"]

    # Study 3 duration-support mismatch
    with (data_dir / "study_summary.csv").open(encoding="utf-8") as f:
        srows = list(csv.DictReader(f))
    s3 = {(r["group"], r["method"]): r for r in srows if r["study"] == "3" and r["stratum"] == "all"}
    for sup in ("well", "upper"):
        for meth in ("dag/full_safe", "st/st_safe", "unbounded/fapr_2s_safe", "unbounded/fapr_2s_layered", "bounded/fapr_2s_safe", "bounded/fapr_2s_layered"):
            assert int(float(s3[sup, meth]["bound_violations_sum"])) == 0
    assert int(float(s3["both", "unbounded/fapr_2s_safe"]["bound_violations_sum"])) == 79

    # Study 4A worst-case OBJ/OPT & Study 4C effective-clock re-certification
    with (data_dir / "solver_benchmark.csv").open(encoding="utf-8") as f:
        sb = list(csv.DictReader(f))
    pd_max = max(float(r["obj_over_opt"]) for r in sb if r["solver"].startswith("pd_split"))
    assert abs(pd_max - 1.000978) < 1e-5, pd_max

    with (data_dir / "physical_deadline.csv").open(encoding="utf-8") as f:
        pd_rows = list(csv.DictReader(f))
    rec = [r for r in pd_rows if r["method"].endswith("_recert")]
    assert sum(int(float(r["recert_rechecks_sum"])) for r in rec) == 354
    assert sum(int(float(r["recert_trimmed_sum"])) for r in rec) == 20
    assert sum(int(float(r["recert_abstained_sum"])) for r in rec) == 5
    assert sum(int(float(r["core_accepted_sum"])) for r in rec) == 571
    assert sum(int(float(r["core_sum"])) for r in rec) == 571

    # Study 5 clipped stability radii + 120 rational LP trials
    rlp = json.loads((data_dir / "rational_lp_120.json").read_text(encoding="utf-8"))
    assert rlp["clipped_rational_LP"] == 120 and rlp.get("failures", 0) == 0
    with (data_dir / "stability_certificates.csv").open(encoding="utf-8") as f:
        sc = list(csv.DictReader(f))
    assert len(sc) == 1008
    assert all(r["exact_root"] == r["full_family_ratio"] for r in sc)
    het_cross = [r for r in sc if r["prices"] == "heterogeneous" and r["clip_crossing"] == "True"]
    het_fail = [r for r in het_cross if r["naive_error"] not in ("0", "")]
    assert len(het_cross) == 31 and len(het_fail) == 14
    assert max(Fraction(r["naive_error"]) for r in het_fail) == Fraction(19, 35)
    assert sum(Fraction(r["naive_error"]) for r in het_fail) == Fraction(8399, 2100)

    # Study 6 transaction replay SHA-256 receipts
    fx = json.loads((data_dir / "study6_forensic_case.json").read_text(encoding="utf-8"))
    expected_hashes = {
        "instance": "d199565e77b8991575ba45b439a2d0661b6d4b3dd2324c6f1095cc8d315e74fc",
        "public_bundle": "45a7833f06724c8f9d5f3972e3c6b360bffd9bf87a784df7087f2557adec3f73",
        "episode_events": "2186bde353a1619828cd08cb285f6cead1db5dfe53502b74407d8acd7782316f",
        "counterfactual_events": "5b93dc14c76809c8952c8ce29a142734634a865a63090a08b8539856c157b814",
    }
    for k, h in expected_hashes.items():
        assert fx["verified_sha256"][k] == h, (k, fx["verified_sha256"][k])
    tr = fx["complete_episode"]["transactions"][fx["epoch_index"]]["forensic"]
    assert tr["pinned"]["missing"] == [94]
    assert tr["z_aware"]["missing"] == []

    print("[PASS] Gate 0 and study summaries checked, including 1,008 radius records, the 120-case LP report and four replay digests.")


def main() -> None:
    if not __debug__:
        raise RuntimeError("Run this verifier without -O or PYTHONOPTIMIZE.")
    check_digests()
    with source_tree() as (tree, scripts):
        run_unit_tests(tree)
        subprocess.run([sys.executable, "-I", "-B", "-S", str(scripts / "check_frontiers.py"),
                        "--data", str(resolve_data_dir())], check=True)
        subprocess.run([sys.executable, "-I", "-B", "-S", str(scripts / "check_clock.py"),
                        "--data", str(resolve_data_dir())], check=True)
        boundary=json.loads((scripts/"boundary_checks.json").read_text())
        recorded=json.loads((resolve_data_dir()/"semantics_mid.json").read_text())
        assert boundary["mid"]["view_sha256"]==recorded["view_sha256"]
        counts=boundary["mid"]["counts"]
        for mode,expected in {"epoch_inf":(2008,45),"epoch_cap":(2002,53),
                              "WC_inf":(1885,206),"WC_cap":(1744,324)}.items():
            assert (counts[mode]["min_locks"],counts[mode]["doomed"])==expected
        for t,arm in boundary["fixed"]["by_latency"].items():
            assert arm["1.8"]["early_upper"]==17 and arm["1.8"]["affected"]==9
            assert not arm["2.0"]["early_upper"] and arm["2.0"]["trace_equal"]==120
        assert set(boundary["fixed"]["by_latency"])=={"0","1","2","3","5"}
        print("[PASS] Archived view digest and post hoc ceiling and epoch summaries checked.")
        subprocess.run([sys.executable,"-I","-B","-S",str(scripts/"check_controls.py"),
                        "--root",str(tree)],check=True)
        lp = subprocess.check_output([sys.executable,"-I","-B","-S","-c",
            "import json,sys;sys.path.insert(0,sys.argv[1]);"
            "from fapr.verify_theorems import verify_solvers;"
            "print(json.dumps(verify_solvers('br',120)))",str(tree/"code")],text=True)
        assert json.loads(lp)==json.loads((resolve_data_dir()/"rational_lp_120.json").read_text(encoding="utf-8"))
        print("[PASS] Auxiliary rational LP calculations and solver properties recomputed.")
        subprocess.run([sys.executable, "-I", "-B", "-S", str(scripts / "check_pairs.py"),
                        "--data", str(resolve_data_dir())], check=True)
        subprocess.run([sys.executable, "-I", "-B", "-S", str(scripts / "replay_repair.py"),
                        "--root", str(tree)], check=True)
        subprocess.run([sys.executable, "-I", "-B", "-S", str(scripts / "check_stress.py"),
                        "--root", str(tree)], check=True)
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(scripts / "check_radius.py"), "--root", str(tree)],
            stdout=subprocess.PIPE, text=True, check=True,
        )
        assert result.stdout == (scripts / "radius_crossings.csv").read_text(encoding="utf-8")
        print("[PASS] All 31 crossing rows match the independent enumeration.")
        subprocess.run([sys.executable, "-I", "-B", "-S", str(scripts / "split_example.py"),
                        "--root", str(tree)], check=True)
        account = subprocess.check_output([sys.executable,"-I","-B","-S",
                  str(scripts / "policy_accounting.py"),"--data",str(tree / "data")],text=True)
        assert account == (scripts / "policy_accounting.csv").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as path:
            comparison = Path(path) / "guarantees.csv"
            subprocess.run([sys.executable,"-I","-B","-S", str(scripts / "compare_guarantees.py"),
                            "--root",str(tree),"--csv",str(comparison)],check=True)
            assert comparison.read_bytes() == (scripts / "guarantees.csv").read_bytes()
        print("[PASS] Post hoc guarantee sets, unit costs and policy accounting match.")
    check_metrics(resolve_data_dir())
    print("ALL ARTIFACT VERIFICATION CHECKS PASSED.")


if __name__ == "__main__":
    main()
