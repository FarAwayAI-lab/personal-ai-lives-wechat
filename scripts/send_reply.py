# Send a text reply through the claim path (see references/operations.md):
# --id claims the queue item atomically BEFORE sending; --eta claims and
# leaves a marker so the same flow can still send the final answer.
import json, os, sys, uuid, base64, struct, random, urllib.request, argparse, time
D=os.path.dirname(os.path.abspath(__file__))
ap=argparse.ArgumentParser(); ap.add_argument("--id"); ap.add_argument("--to"); ap.add_argument("--account", default="main"); ap.add_argument("--text", required=True); ap.add_argument("--eta", action="store_true")
a=ap.parse_args()
label=a.account; to=a.to; qpath=None; via_marker=False; _taken=None
ETA_DIR=os.path.join(D,"eta_claims")
if a.id:
    import glob as _g
    _c=[os.path.join(D,"queue",a.id+".json")]+_g.glob(os.path.join(D,"queue","*",a.id+".json"))
    _found=next((c for c in _c if os.path.exists(c)), None)
    if _found is None:
        # Queue file already claimed. Only the flow that sent the --eta for this
        # item (it holds a fresh eta marker) may still send the final answer.
        _mp=os.path.join(ETA_DIR,a.id+".json"); _m=None
        if not a.eta and os.path.exists(_mp):
            try: _m=json.load(open(_mp))
            except Exception: _m=None
        if _m and time.time()-_m.get("ts",0)<900 and _m.get("account")==label:
            # Atomically take the marker so only one worker can send the
            # final answer; a second worker racing for the same item finds
            # it gone and exits 3 instead of sending a duplicate answer.
            _taken=_mp+f".taken-{os.getpid()}"
            try: os.replace(_mp, _taken)
            except FileNotFoundError:
                print(f"already claimed or gone: {a.id}; skipping"); sys.exit(3)
            via_marker=True; to=_m["to"]
        else:
            print(f"already claimed or gone: {a.id}; skipping"); sys.exit(3)
    else:
        qpath=_found; q=json.load(open(qpath)); to=q["from"]; label=q.get("account","main")
cred=json.load(open(os.path.join(D,"accounts",label+".json"))); TOKEN=cred["bot_token"]; BASE=cred.get("baseurl","https://ilinkai.weixin.qq.com")
state=json.load(open(os.path.join(D,"state.json")))
ast=(state.get("accounts") or {}).get(label) or {}
ctx=(ast.get("contexts") or {}).get(to)
if not to or not ctx: print("ERROR no context_token for recipient"); sys.exit(2)
uin=base64.b64encode(struct.pack(">I", random.randint(0,2**32-1))).decode()
headers={"Content-Type":"application/json","Authorization":f"Bearer {TOKEN}","AuthorizationType":"ilink_bot_token","X-WECHAT-UIN":uin}
body={"msg":{"to_user_id":to,"client_id":str(uuid.uuid4()),"message_type":2,"message_state":2,"item_list":[{"type":1,"text_item":{"text":a.text}}],"context_token":ctx}}
claimed=None
if qpath:
    claimed=os.path.join(D,"done", a.id+".json")
    try: os.replace(qpath, claimed)
    except FileNotFoundError: print("ERROR queue file already claimed by another worker"); sys.exit(3)
    if a.eta:
        # Leave the marker before sending: a transport failure is ambiguous
        # (the ETA may still have arrived) and must not brick the final
        # answer, which goes through via this marker.
        os.makedirs(ETA_DIR, exist_ok=True)
        with open(os.path.join(ETA_DIR,a.id+".json"),"w") as f: json.dump({"account":label,"to":to,"ts":time.time()}, f)
req=urllib.request.Request(f"{BASE}/ilink/bot/sendmessage", data=json.dumps(body).encode(), headers=headers, method="POST")
resp=None; last_err=None
for attempt in (1, 2):
    try:
        with urllib.request.urlopen(req, timeout=20) as r: resp=json.loads(r.read().decode() or "{}")
        last_err=None; break
    except Exception as e:
        last_err=e; resp=None
        if attempt==1: time.sleep(3)
if last_err is not None:
    # Transport failure is ambiguous (the request may have arrived before the
    # connection broke). Do NOT restore the queue file: restoring lets successive
    # workers each compose and deliver their own version -> duplicate replies.
    # The item stays claimed in done/ and is logged as unconfirmed instead.
    if _taken:
        # Give the marker back so the final answer can still be sent.
        try: os.replace(_taken, os.path.join(ETA_DIR,a.id+".json"))
        except OSError: pass
    if claimed or via_marker or (a.to and not a.id):
        with open(os.path.join(D,"history.log"),"a") as f: f.write(json.dumps({"account":label,"id":a.id,"to":to,"text":a.text,"ts":time.time(),"resp":{"send_unconfirmed":str(last_err)[:120]}}, ensure_ascii=False)+"\n")
    print("ERROR send failed after 2 attempts, item NOT restored (avoids duplicate recompositions):", last_err); sys.exit(2)
def convo_out(label, text):
    try:
        cd=os.path.join(D,"convo"); os.makedirs(cd, exist_ok=True)
        with open(os.path.join(cd,label+".jsonl"),"a") as f: f.write(json.dumps({"ts":time.time(),"dir":"out","text":(text or "")[:300]}, ensure_ascii=False)+"\n")
    except Exception: pass
print("sent:", resp)
convo_out(label, a.text)
if a.eta and a.id:
    os.makedirs(ETA_DIR, exist_ok=True)
    with open(os.path.join(ETA_DIR,a.id+".json"),"w") as f: json.dump({"account":label,"to":to,"ts":time.time()}, f)
if via_marker:
    try: os.remove(_taken or os.path.join(ETA_DIR,a.id+".json"))
    except OSError: pass
if claimed or via_marker or (a.to and not a.id):
    with open(os.path.join(D,"history.log"),"a") as f: f.write(json.dumps({"account":label,"id":a.id,"to":to,"text":a.text,"ts":time.time(),"resp":resp}, ensure_ascii=False)+"\n")
