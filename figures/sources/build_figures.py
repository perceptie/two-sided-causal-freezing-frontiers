#!/usr/bin/env python3
"""Rebuild all eight manuscript and supplement figures (Fig1--Fig7, FigS1) into an output directory.

Requires Python 3.12+ and TeX Live (pdflatex, TikZ, PGFPlots, Latin Modern).
Uses pre-rendered Cycles equipment cutouts in fig1/ so Blender is not required.
Example:
    python3 -B figures/sources/build_figures.py --out /tmp/orij-figures
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parent
PREAMBLE = (
    r"\RequirePackage{float}\documentclass[pdflatex,sn-basic]{sn-jnl}"
    r"\usepackage{lmodern}\usepackage{amsmath,amssymb}"
)
SPEC = {
    "1": (1, "Fig1.pdf"),
    "2": (2, "Fig2.pdf"),
    "3": (3, "Fig3.pdf"),
    "4": (4, "Fig4.pdf"),
    "5": (5, "Fig5.pdf"),
    "6": (6, "Fig6.pdf"),
    "7": (8, "Fig7.pdf"),
    "S1": (7, "FigS1.pdf"),
}


def run(argv, cwd):
    env = {
        **os.environ,
        "SOURCE_DATE_EPOCH": "1796083200",
        "FORCE_SOURCE_DATE": "1",
        "TZ": "UTC",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TEXINPUTS": ".:",
        "PYTHONPATH": str(SRC),
    }
    env.pop("TEXMFHOME", None)
    proc = subprocess.run(
        [str(x) for x in argv],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    out = proc.stdout.decode(errors="replace")
    if proc.returncode:
        raise RuntimeError(f"{argv} failed:\n{out[-2000:]}")
    return out


def compile_tex(folder: Path, stem: str, passes: int = 2) -> Path:
    for _ in range(passes):
        run(
            [
                "pdflatex",
                "-shell-restricted",
                "-interaction=nonstopmode",
                "-file-line-error",
                "-halt-on-error",
                f"{stem}.tex",
            ],
            folder,
        )
    lines = (folder / f"{stem}.log").read_text(errors="replace").splitlines()
    issues = [
        line
        for line in lines
        if re.search(
            r"(?i)\bwarning(?=:|--| \()|^! |^Overfull |^Underfull |^Missing character:",
            line,
        )
    ]
    if issues:
        raise RuntimeError((stem, issues[:10]))
    return folder / f"{stem}.pdf"


def build_fig1(target: Path) -> None:
    fig1_dir = SRC / "fig1"
    with tempfile.TemporaryDirectory(prefix="orij-fig1-") as tmp:
        wd = Path(tmp)
        shutil.copyfile(SRC / "sn-jnl.cls", wd / "sn-jnl.cls")
        for f in fig1_dir.iterdir():
            if f.is_file() and f.suffix in {".tex", ".pdf"}:
                shutil.copyfile(f, wd / f.name)
        pdf = compile_tex(wd, "print", passes=2)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, target)


def build_vector(key: str, target: Path) -> None:
    script_num = SPEC[key][0]
    with tempfile.TemporaryDirectory(prefix=f"orij-fig{key}-") as tmp:
        wd = Path(tmp)
        shutil.copytree(SRC / "data", wd / "data")
        for name in ("plate.tex", "style.tex", "sn-jnl.cls"):
            shutil.copyfile(SRC / name, wd / name)
        run([sys.executable, "-B", SRC / f"fig{script_num:02d}.py"], wd)
        (wd / "print.tex").write_text(
            PREAMBLE + r"\def\SearchPlot{1}\def\PlateFile{drawing.tex}\input{plate}" + "\n",
            encoding="utf-8",
        )
        pdf = compile_tex(wd, "print", passes=2)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        required=True,
        type=Path,
        help="New or empty output directory outside figures/sources/.",
    )
    parser.add_argument(
        "--fig",
        nargs="+",
        choices=list(SPEC),
        help="Subset of figure labels to build (default: all eight).",
    )
    parser.add_argument(
        "--skip-audit",
        action="store_true",
        help="Skip running audit_numbers.py (which requires NumPy).",
    )
    args = parser.parse_args()
    out_dir = args.out.resolve()
    if out_dir.is_relative_to(SRC) or (out_dir.exists() and any(out_dir.iterdir())):
        parser.error("--out must be a new or empty directory outside figures/sources/.")
    out_dir.mkdir(parents=True, exist_ok=True)

    if not args.skip_audit:
        print(run([sys.executable, "-B", SRC / "audit_numbers.py"], SRC), end="")

    requested = list(dict.fromkeys(args.fig or SPEC))
    for key in requested:
        dest = out_dir / SPEC[key][1]
        if key == "1":
            build_fig1(dest)
        else:
            build_vector(key, dest)
        if shutil.which("qpdf"):
            run(["qpdf", "--check", dest], out_dir)
        print(f"[BUILT] {dest.name} ({dest.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
