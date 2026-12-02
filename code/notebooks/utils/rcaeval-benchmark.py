#!/usr/bin/env python3
"""
Substep-1 benchmark harness (step.1.22). One command:

    python rcaeval-benchmark.py <family> [--glob PAT] [--limit N]

For every selected RCAEval case it (1) converts the case to our dataset
contract via rcaeval-to-contract.py, (2) runs rca-case-study-bt.ipynb
headless (cells <=32), (3) reads the persisted verdict
(stories/story-001.yaml -> troubleshooting.perimeters, ranked by perimeter_score) and
ranks the ground-truth service. Outputs an Avg@k / MRR table grouped by
fault type. No algorithm change ships without a measured delta here.

<family> e.g. re2ob. Converted datasets land in sample-data/<dsroot>/<case>
(git-ignored). Results written to tmp-rcaeval/_bench_<family>.txt.
"""
from __future__ import annotations

import argparse
import io
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import nbformat
import yaml
from nbclient import NotebookClient

PROJECT = Path(__file__).resolve().parents[3]
CONVERTER = PROJECT / "code" / "notebooks" / "utils" / "rcaeval-to-contract.py"
NB_PATH = PROJECT / "code" / "notebooks" / "rca-case-study-bt.ipynb"
CORPUS = PROJECT / "dependencies" / "RCAEval-v2" / "data"
DSROOT = {"re1ob": "re1-ob", "re2ob": "re2-ob", "re3ob": "re3-ob",
          "re2ss": "re2-ss", "re2tt": "re2-tt"}


def run_case(case_dir: Path, out_dir: Path) -> tuple[int, int] | None:
    """Return (rank_of_gt_service, n_perimeters) or None on failure."""
    subprocess.run([sys.executable, str(CONVERTER), str(case_dir),
                    str(out_dir)], check=True, capture_output=True)
    meta = yaml.safe_load((out_dir / "meta.yaml").read_text())
    gt = f"service.{meta['gt_service']}"

    nb = nbformat.read(str(NB_PATH), as_version=4)
    s0 = nb.cells[0]["source"]
    s0 = "".join(s0) if isinstance(s0, list) else s0
    s0 = s0.replace("DATA_ROOT = None", f'DATA_ROOT = Path(r"{out_dir}")')
    s0 = s0.replace("SAVE_PLOTS = True", "SAVE_PLOTS = False")
    nb.cells[0]["source"] = s0
    nb.cells = nb.cells[:32]
    NotebookClient(nb, timeout=900, kernel_name="python3", allow_errors=True,
                   resources={"metadata": {"path": str(NB_PATH.parent)}}
                   ).execute()
    errs = [1 for c in nb.cells if c.cell_type == "code"
            for o in c.get("outputs", []) if o.output_type == "error"]

    story = out_dir / "stories" / "story-001.yaml"
    if not story.exists():
        return None
    v = yaml.safe_load(story.read_text()).get("verdict") or {}
    perims = [p["service_id"] for p in v.get("perimeters", [])]
    rank = perims.index(gt) + 1 if gt in perims else 0
    return rank, len(perims), bool(errs)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("family")
    ap.add_argument("--glob", default=None,
                    help="case-name glob (default: <family>_*)")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()

    pat = a.glob or f"{a.family}_*"
    cases = sorted(d for d in CORPUS.glob(pat) if d.is_dir())
    if a.limit:
        cases = cases[: a.limit]
    dsroot = PROJECT / "sample-data" / DSROOT[a.family]

    by_fault: dict[str, list[int]] = defaultdict(list)
    rows, n_err = [], 0
    for c in cases:
        fault = c.name.rsplit("_", 2)[1]
        try:
            r = run_case(c, dsroot / c.name)
        except Exception as e:                       # noqa: BLE001
            rows.append((c.name, "ERR", str(e)[:60]))
            continue
        if r is None:
            rows.append((c.name, "NO-STORY", ""))
            continue
        rank, npr, had_err = r
        n_err += had_err
        by_fault[fault].append(rank)
        rows.append((c.name, rank, f"of {npr}{' [cell-err]' if had_err else ''}"))
        print(f"  {c.name:<40s} rank={rank}")

    def avg_at(ranks, k):
        return sum(1 for x in ranks if 1 <= x <= k) / len(ranks)

    out = io.StringIO()
    out.write(f"RCAEval benchmark — {a.family} — {len(cases)} cases "
              f"({n_err} with non-fatal cell errors)\n\n")
    out.write(f"{'fault':<10s}{'n':>4s}{'A@1':>7s}{'A@3':>7s}"
              f"{'A@5':>7s}{'MRR':>7s}\n")
    all_r = []
    for fault in sorted(by_fault):
        rs = by_fault[fault]
        all_r += rs
        mrr = sum(1 / x for x in rs if x) / len(rs)
        out.write(f"{fault:<10s}{len(rs):>4d}{avg_at(rs,1):>7.2f}"
                  f"{avg_at(rs,3):>7.2f}{avg_at(rs,5):>7.2f}{mrr:>7.2f}\n")
    if all_r:
        mrr = sum(1 / x for x in all_r if x) / len(all_r)
        out.write(f"{'ALL':<10s}{len(all_r):>4d}{avg_at(all_r,1):>7.2f}"
                  f"{avg_at(all_r,3):>7.2f}{avg_at(all_r,5):>7.2f}"
                  f"{mrr:>7.2f}\n")
    out.write("\nrank 0 = ground-truth service not in any perimeter\n")
    txt = out.getvalue()
    print("\n" + txt)
    res = PROJECT / "tmp-rcaeval" / f"_bench_{a.family}.txt"
    res.write_text(txt + "\n" + "\n".join(f"{n}\t{r}\t{x}" for n, r, x in rows))
    print(f"wrote {res}")


if __name__ == "__main__":
    main()
