"""Count task statuses in specification/tasks/module-*.md and print the progress tables (markdown).
Usage: python scripts/spec_progress.py   -> paste output into specification/progress.md"""
import re
import sys
from pathlib import Path

TASKS = Path(__file__).resolve().parent.parent / "specification" / "tasks"
HEADING = re.compile(r"^### \[(.)\] (M\d\d-T\d\d)\b")
MARKS = {"x": "verified", "?": "partial", "~": "in_progress", " ": "pending", "!": "blocked"}


def module_status(c: dict) -> str:
    if c["total"] and c["verified"] == c["total"]:
        return "Completed"
    if c["blocked"] and c["blocked"] + c["verified"] == c["total"]:
        return "Blocked"
    if c["verified"] or c["partial"] or c["in_progress"]:
        return "In progress"
    return "Pending"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rows, grand = [], dict.fromkeys(["total", *MARKS.values()], 0)
    for f in sorted(TASKS.glob("module-*.md")):
        c = dict.fromkeys(["total", *MARKS.values()], 0)
        title = f.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").split(":")[0]
        for line in f.read_text(encoding="utf-8").splitlines():
            if (m := HEADING.match(line)):
                if m.group(1) not in MARKS:
                    sys.exit(f"{f.name}: unknown status [{m.group(1)}] on {m.group(2)}")
                c[MARKS[m.group(1)]] += 1
                c["total"] += 1
        for k in grand:
            grand[k] += c[k]
        rows.append((title, c))

    def pct(a, b):
        return f"{100 * a / b:.0f}%" if b else "–"

    statuses = [module_status(c) for _, c in rows]
    print(f"| Modules | {len(rows)} | Completed {statuses.count('Completed')} | "
          f"In progress {statuses.count('In progress')} | Pending {statuses.count('Pending')} | "
          f"Blocked {statuses.count('Blocked')} |")
    print("|---|---|---|---|---|---|\n")
    print("| Module | Status | Tasks | Verified [x] | Partial [?] | In progress [~] | Pending [ ] | Blocked [!] "
          "| Verified % | Implemented % (x + ?) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for (title, c), st in zip(rows, statuses):
        print(f"| {title} | {st} | {c['total']} | {c['verified']} | {c['partial']} | {c['in_progress']} | "
              f"{c['pending']} | {c['blocked']} | {pct(c['verified'], c['total'])} | "
              f"{pct(c['verified'] + c['partial'], c['total'])} |")
    g = grand
    print(f"| **Total** | | **{g['total']}** | **{g['verified']}** | **{g['partial']}** | **{g['in_progress']}** | "
          f"**{g['pending']}** | **{g['blocked']}** | **{pct(g['verified'], g['total'])}** | "
          f"**{pct(g['verified'] + g['partial'], g['total'])}** |")


if __name__ == "__main__":
    main()
