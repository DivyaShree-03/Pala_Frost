"""Fail-closed release report for the approved Pala V2 table."""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROWS = {
    "T01": "Android install and launch",
    "T02": "Supported location and GPS",
    "T03": "Real forecast and provenance",
    "T04": "Safe risk classification",
    "T05": "Persistent, isolated alert inbox",
    "T06": "Independent station-night comparison",
    "T07": "Hindi/English and audio",
    "T08": "Official market information",
    "T09": "30-second intended-user comprehension",
}
AUTOMATED = {"T02", "T03", "T04", "T05", "T06"}
IGNORE_PARTS = {".git", ".venv", "__pycache__", "node_modules", "dist", "build", ".gradle", ".idea", "evidence", "reports", ".aws", ".aws-sam"}
EXCLUDE_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".apk", ".jks", ".keystore", ".pem", ".key", ".pyc", ".tsbuildinfo"}

def fingerprint(root):
    paths = []
    for name in ("PROJECT.md", "TEST.md", ".gitignore", "frontend", "backend", "cloud", "tests", "tools", ".agents"):
        p = root / name
        paths.extend(p.rglob("*") if p.is_dir() else [p])
    digest = hashlib.sha256()
    for path in sorted(set(paths)):
        rel = path.relative_to(root)
        if (path.is_symlink() or not path.is_file() or set(rel.parts) & IGNORE_PARTS
                or path.suffix in EXCLUDE_SUFFIXES or path.name.startswith(".env")
                or path.name in {"local.properties", "google-services.json"}):
            continue
        digest.update(str(rel).replace("\\", "/").encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()

def review(root, item, fp):
    if not isinstance(item, dict):
        return "BLOCKED", "No reviewed evidence."
    status = item.get("status")
    if status == "FAIL":
        return "FAIL", str(item.get("summary", "Reviewer reported failure."))
    if status != "PASS":
        return "BLOCKED", str(item.get("summary", "Review not complete."))
    if item.get("source_fingerprint") != fp:
        return "BLOCKED", "Evidence belongs to a different source fingerprint."
    try:
        stamp = datetime.fromisoformat(item["checked_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp > datetime.now(timezone.utc):
            raise ValueError
    except (ValueError, AttributeError, TypeError, KeyError):
        return "BLOCKED", "Missing/invalid/future review timestamp."
    summary = item.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        return "BLOCKED", "Missing review summary."
    artifacts = item.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        return "BLOCKED", "No evidence artifact referenced."
    for rel in artifacts:
        if not isinstance(rel, str) or Path(rel).is_absolute():
            return "BLOCKED", "Invalid artifact path (must be project-relative)."
        p = (root / rel).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file() or p.stat().st_size == 0:
            return "BLOCKED", "Evidence artifact missing, empty, or outside project."
    return "PASS", "Reviewed evidence: " + summary

def comprehension(item):
    raw = item.get("trials")
    if not isinstance(raw, list):
        return "BLOCKED", "No structured trials."
    ids = set()
    n = hits = proxy_n = proxy_hits = 0
    for t in raw:
        if not isinstance(t, dict):
            return "BLOCKED", "Malformed trial."
        ident = t.get("tester_id")
        seconds = t.get("seconds")
        keys = ("intended_user", "risk_correct", "action_correct", "unassisted")
        if (not isinstance(ident, str) or not ident.strip() or ident in ids
                or any(type(t.get(k)) is not bool for k in keys)
                or type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0):
            return "BLOCKED", "Invalid/duplicate trial."
        ids.add(ident)
        hit = seconds <= 30 and all(t[k] for k in keys[1:])
        if t["intended_user"]:
            n += 1
            hits += hit
        else:
            proxy_n += 1
            proxy_hits += hit
    detail = f"Intended users: {hits}/{n}; proxies: {proxy_hits}/{proxy_n} (excluded)."
    if n < 10:
        return "BLOCKED", detail + " Need at least ten intended-user trials."
    return ("PASS" if 10 * hits >= 9 * n else "FAIL"), detail

def run_automated(root, row, log_dir):
    test_name = f"test_{row.lower()}.py"
    if not (root / "tests" / test_name).is_file():
        return "BLOCKED", f"Missing tests/{test_name}.", None
    command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", test_name, "-v"]
    log = log_dir / f"{row}.log"
    try:
        p = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        output = p.stdout + "\n" + p.stderr
        log.write_text(output, encoding="utf-8")
    except (OSError, subprocess.TimeoutExpired) as e:
        log.write_text(str(e), encoding="utf-8")
        return "BLOCKED", "Test process unavailable/timed out.", str(log.relative_to(root))
    match = re.search(r"Ran (\d+) tests? in", output)
    if match and int(match.group(1)) == 0:
        return "BLOCKED", "No tests executed.", str(log.relative_to(root))
    if p.returncode:
        return "FAIL", f"Test process exit {p.returncode}.", str(log.relative_to(root))
    if not match or re.search(r"skipped=\d+|expected failures=\d+|unexpected successes=\d+", output):
        return "BLOCKED", "No tests executed or skipped/expected failure present.", str(log.relative_to(root))
    return "PASS", f"{match.group(1)} unit tests passed; review row coverage separately.", str(log.relative_to(root))

def evaluate(root):
    fp = fingerprint(root)
    evidence_file = root / "evidence" / "results.json"
    try:
        evidence = json.loads(evidence_file.read_text(encoding="utf-8-sig"))
        if not isinstance(evidence, dict):
            evidence = {}
    except (OSError, ValueError):
        evidence = {}
    logs = root / "reports" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    rows = []
    for row, name in ROWS.items():
        item = evidence.get(row)
        stat, detail = review(root, item, fp)
        outcomes = [(stat, detail)]
        log = None
        if row in AUTOMATED:
            a, d, log = run_automated(root, row, logs)
            outcomes.append((a, d))
        if row == "T09":
            outcomes.append(comprehension(item if isinstance(item, dict) else {}))
        status = "FAIL" if any(s == "FAIL" for s, _ in outcomes) else "PASS" if all(s == "PASS" for s, _ in outcomes) else "BLOCKED"
        rows.append({"id": row, "requirement": name, "status": status, "details": " | ".join(d for _, d in outcomes), "test_log": log})
    after = fingerprint(root)
    if after != fp:
        for entry in rows:
            if entry["status"] == "PASS":
                entry["status"] = "BLOCKED"
                entry["details"] += " | Source changed during evaluation; re-run."
    counts = {status: sum(r["status"] == status for r in rows) for status in ("PASS", "FAIL", "BLOCKED")}
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "source_fingerprint": fp, "counts": counts, "rows": rows}

def write_report(root, report):
    folder = root / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "latest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    counts = report["counts"]
    lines = ["# Pala V2 release report", "", f"Generated: {report['generated_at']}", f"Source: `{report['source_fingerprint']}`", "",
             f"**{counts['PASS']} passed / {counts['FAIL']} failed / {counts['BLOCKED']} blocked**", "",
             "| ID | Status | Details |", "|---|---|---|"]
    for r in report["rows"]:
        detail = r["details"].replace("|", "\\|").replace("\n", " ")
        if r["test_log"]:
            detail += f" (Log: {r['test_log']})"
        lines.append(f"| {r['id']} | {r['status']} | {detail} |")
    lines += ["", "Automated checks and recorded review attestations are reported separately in details. This runner does not independently verify external observations, device use, translation quality, or human attestations. Review all evidence before release.", ""]
    (folder / "latest.md").write_text("\n".join(lines), encoding="utf-8")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent, help="Pala V2 project root")
    parser.add_argument("--fingerprint", action="store_true", help="Print current code fingerprint for evidence attestations")
    args = parser.parse_args()
    root = args.root.resolve()
    if not (root / "PROJECT.md").is_file() or not (root / "TEST.md").is_file():
        parser.error("Expected Pala V2 PROJECT.md and TEST.md")
    if args.fingerprint:
        print(fingerprint(root))
        return 0
    report = evaluate(root)
    write_report(root, report)
    counts = report["counts"]
    print(f"PASS={counts['PASS']} FAIL={counts['FAIL']} BLOCKED={counts['BLOCKED']} | reports/latest.md")
    return 1 if counts["FAIL"] else 2 if counts["BLOCKED"] else 0

if __name__ == "__main__":
    raise SystemExit(main())
