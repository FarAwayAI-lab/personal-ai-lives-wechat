#!/usr/bin/env bash
# Example Muse hook: poll one account's queue every few seconds and wake
# an agent (a "lane worker") with the full queue items as the payload.
# One hook per account label => per-account lanes that never block each other.
# Adapt the wake mechanism to your own agent runtime; the two ideas worth
# keeping are (1) the payload carries each item in full, so the worker can
# compose and send as its first action, and (2) per-id wake suppression.
set -euo pipefail
ACCOUNT="${WEIXIN_ACCOUNT:-main}"
ILINK_HOME="${ILINK_HOME:-/opt/weixin-ilink}"
QDIR="$ILINK_HOME/queue/$ACCOUNT"
STATE="$HOME/hooks/state/weixin-inbox-$ACCOUNT-last.json"
COUNT=$(find "$QDIR" -maxdepth 1 -name '*.json' 2>/dev/null | wc -l)
if [ "$COUNT" -eq 0 ]; then
  echo "{\"queue\":0,\"account\":\"$ACCOUNT\"}"
  exit 0
fi
PAYLOAD=$(ACCOUNT="$ACCOUNT" QDIR="$QDIR" python3 - << 'PY'
import json, glob, os
items=[]
for p in sorted(glob.glob(os.path.join(os.environ["QDIR"], "*.json"))):
    try:
        q=json.load(open(p)); items.append({"id":q["id"],"from":q["from"],"owner_user":q.get("owner_user"),"text":q.get("text",""),"ts":q.get("ts"),"kind":q.get("kind","text"),"media_files":q.get("media_files",[]),"template_hit":q.get("template_hit",False)})
    except Exception: pass
recent=[]
try:
    _cp=os.path.join(os.environ.get("ILINK_HOME","/opt/weixin-ilink"),"convo",os.environ["ACCOUNT"]+".jsonl")
    _cl=open(_cp).read().splitlines()[-10:]
    recent=[{"dir":_e.get("dir"),"text":(_e.get("text") or "")[:200]} for _e in (json.loads(_l) for _l in _cl if _l.strip())]
except Exception: recent=[]
print(json.dumps({"queue":len(items),"account":os.environ["ACCOUNT"],"items":items,"recent":recent}, ensure_ascii=False))
PY
)
# Per-id wake suppression (90s): an id woken recently is not woken again while
# still queued (the first worker owns it; the 1-min queue watchdog covers
# stalls). The wake payload carries only freshly-woken items. Without this,
# a 5s poll wakes a fresh worker every few seconds for the same item and you
# get duplicate replies (see references/operations.md).
FILTERED=$(STATE_FILE="$STATE" python3 - "$PAYLOAD" << 'PYEOF'
import json, os, sys, time
payload=json.loads(sys.argv[1]); items=payload.get("items",[])
state_path=os.environ["STATE_FILE"]
now=int(time.time()); window=90
try: seen=json.load(open(state_path))
except Exception: seen={}
if not isinstance(seen, dict): seen={}
fresh=[it for it in items if now-seen.get(it["id"],0)>=window]
if fresh:
    for it in fresh: seen[it["id"]]=now
    live={i["id"] for i in items}
    seen={k:v for k,v in seen.items() if k in live}
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    with open(state_path,"w") as f: json.dump(seen,f)
payload["items"]=fresh; payload["queue"]=len(fresh)
print(json.dumps(payload, ensure_ascii=False))
PYEOF
)
echo "$FILTERED"
