#!/usr/bin/env python3
# Queue watchdog: list queue items older than THRESHOLD seconds (still unprocessed).
# Prints a JSON array; appends a detection line to watchdog.log for each stale item.
import os, json, time, glob

D = os.path.dirname(os.path.abspath(__file__))
THRESHOLD = 90

def main():
    now = time.time()
    stale = []
    qroot = os.path.join(D, "queue")
    labels = sorted(d for d in os.listdir(qroot) if os.path.isdir(os.path.join(qroot, d))) if os.path.isdir(qroot) else []
    for label in labels:
        for p in sorted(glob.glob(os.path.join(D, "queue", label, "*.json"))):
            try:
                age = now - os.path.getmtime(p)
            except Exception:
                continue
            if age > THRESHOLD:
                try:
                    q = json.load(open(p))
                    qid, frm, kind = q.get("id", "?"), q.get("from", "?"), q.get("kind", "?")
                except Exception:
                    qid, frm, kind = os.path.basename(p), "?", "?"
                stale.append({"account": label, "id": qid, "from": frm, "kind": kind,
                              "age_secs": int(age), "path": p})
    if stale:
        try:
            with open(os.path.join(D, "watchdog.log"), "a") as f:
                for s in stale:
                    f.write(json.dumps({"ts": now, "event": "stale_detected", **s}, ensure_ascii=False) + "\n")
        except Exception:
            pass
    print(json.dumps(stale, ensure_ascii=False))

if __name__ == "__main__":
    main()
