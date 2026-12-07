"""Unattended goal-3 convergence watcher (independent background job).

Why this exists
---------------
goal-83a5fd8d step 3 is a ~60h GPU-bound `transcribe_vlm.py --all-needs-vlm`
long run. The goal has a finite round budget (12); once those rounds are spent
no automatic continuation calls `finalize_qbank_v2.py` any more, so even after
the long run converges, FINAL_DELIVERY.json would never be written and the
final bank would never be rebuilt.

This watcher decouples completion from goal rounds. It runs as its own
background job, polls `finalize_qbank_v2.py --check --scope goal` (pure CPU /
file IO, NO GPU, never touches the long run), and when goal-3 reaches the
convergence threshold it calls `finalize_qbank_v2.py` once (rebuild bank +
6 gates + write FINAL_DELIVERY.json), then exits. Fully idempotent: if
FINAL_DELIVERY.json already exists it does nothing.

If the long run ends (TRANSCRIBE_EXIT marker) but goal-3 is NOT converged,
it runs finalize once anyway (to leave the bank up to date), writes
data/_WATCH_NOTE.txt and stops with exit 2 for operator attention.

Usage
-----
  python -B scripts/watch_convergence.py --self-test   # few-second red/green loop
  python -B scripts/watch_convergence.py --once        # single no-side-effect poll
  python -B scripts/watch_convergence.py               # daemon loop (default interval 180s)
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
FINAL = V2 / "FINAL_DELIVERY.json"
LOG = DATA / "logs_watch_convergence.txt"
TRANSCRIBE_LOG = DATA / "logs_transcribe_full.txt"


def parse_converged(text):
    """Read the CONVERGED flag out of finalize --check output. Missing -> False."""
    for line in text.splitlines():
        if line.strip().startswith("CONVERGED"):
            return "True" in line
    return False


def parse_finished(text):
    """True if the transcribe driver's final WROTE line is in the log tail.

    The launcher's `echo TRANSCRIBE_EXIT=$?` is job stdout, NOT the redirected
    log file, so it can never be relied on (verified: grep -c = 0). The driver
    itself ends main() by printing `WROTE <dest> records N ok ... elapsed ...`
    once, after every future completes. A line whose stripped form starts with
    WROTE (or a TRANSCRIBE_EXIT marker if one is ever redirected) is the only
    reliable "long run drained its todo" signal.
    """
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("WROTE") or s.startswith("TRANSCRIBE_EXIT="):
            return True
    return False


def run(args, cwd=ROOT):
    return subprocess.run([PY, "-B"] + args, cwd=str(cwd),
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true",
                    help="single poll, print state, no file writes, no finalize")
    ap.add_argument("--self-test", action="store_true",
                    help="red/green loop for the CONVERGED parser")
    ap.add_argument("--interval", type=float, default=180.0,
                    help="seconds between polls (default 180)")
    a = ap.parse_args()

    # ---- built-in few-second red/green loop (no GPU, no side effects) ----
    if a.self_test:
        ok = (parse_converged("CONVERGED             : False (threshold 0.99)") is False
              and parse_converged("CONVERGED             : True (threshold 0.99)") is True
              and parse_converged("nothing here") is False
              # end-marker regression: a finished log must be detected even
              # though the launcher's TRANSCRIBE_EXIT= is not in the file
              and parse_finished("WROTE data/v2full/VLM_TRANSCRIPTS.jsonl records 6788 ok 6750 review_queued 3 elapsed 240000.0s") is True
              and parse_finished("[191/6788] OK q003.png some question") is False
              and run(["scripts/finalize_qbank_v2.py", "--check", "--scope", "goal"]).returncode == 0)
        print("SELF_TEST", "OK" if ok else "FAIL",
              "| CONVERGED parser + WROTE end-marker regression + check_rc=0")
        return 0 if ok else 1

    def note(msg):
        line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg
        print(line, flush=True)
        if not a.once:
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    if FINAL.exists():
        note("ALREADY_FINALIZED: FINAL_DELIVERY.json present; nothing to do")
        return 0

    while True:
        chk = run(["scripts/finalize_qbank_v2.py", "--check", "--scope", "goal"])
        out = chk.stdout + chk.stderr
        conv = parse_converged(out)
        cov = next((l.strip() for l in out.splitlines()
                    if "covered (vlm+review)" in l), "")

        if a.once:
            print("CHECK_ONLY converged=%s rc=%d | %s" % (conv, chk.returncode, cov))
            print("side_effects: none (no rebuild, no gates, no file writes)")
            return 0

        note("poll: converged=%s | %s" % (conv, cov))

        if conv:
            note("CONVERGED -> finalize_qbank_v2.py (rebuild + 6 gates + FINAL_DELIVERY.json)")
            fin = run(["scripts/finalize_qbank_v2.py"])
            last = (fin.stdout.strip().splitlines() or [""])[-1]
            note("finalize rc=%d | %s" % (fin.returncode, last))
            if FINAL.exists():
                note("FINAL_DELIVERY.json written -> DONE (goal-3 complete)")
                return 0
            note("WARNING: converged but FINAL_DELIVERY.json missing (gates not green?)")
            # keep polling; a later round may fix the gates

        # long run ended? the driver itself writes the final WROTE line into
        # this redirected log once every future has completed. (The launcher's
        # TRANSCRIBE_EXIT= echo goes to job stdout and is NOT in the file.)
        ended = False
        if TRANSCRIBE_LOG.exists():
            try:
                tail = TRANSCRIBE_LOG.read_text(encoding="utf-8", errors="replace")[-4000:]
            except OSError:
                tail = ""
            ended = parse_finished(tail)
        if ended and not conv:
            note("LONG_RUN_ENDED but goal-3 not converged -> finalize once, then STOP")
            run(["scripts/finalize_qbank_v2.py"])
            with open(DATA / "_WATCH_NOTE.txt", "w", encoding="utf-8") as f:
                f.write("long run ended; goal-3 converged=False; operator attention needed\n")
                f.write(cov + "\n")
            return 2

        time.sleep(a.interval)


if __name__ == "__main__":
    raise SystemExit(main())
