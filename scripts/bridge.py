# WeChat iLink bridge: one long-poll thread per account, queues incoming
# messages to queue/<account>/<id>.json for the reply workers.
# Credentials live ONLY in accounts/<label>.json (mode 600), never in code.
import json, time, os, sys, base64, struct, random, urllib.request, hashlib, uuid, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fastpath import fast_reply, keyword_template
from media_dl import download_item_media
D=os.path.dirname(os.path.abspath(__file__))
STATE=os.path.join(D,"state.json"); STATUS=os.path.join(D,"status.json")
LOCK=threading.Lock()
def load_state():
    if os.path.exists(STATE):
        try:
            s=json.load(open(STATE))
            if "accounts" in s: return s
            # migrate v2 single-account state
            return {"accounts":{"main":{"buf":s.get("buf",""),"contexts":s.get("contexts",{})}}}
        except Exception: pass
    return {"accounts":{}}
STATE_DATA=load_state()
def save_state():
    with LOCK:
        tmp=STATE+".tmp"; json.dump(STATE_DATA, open(tmp,"w"), ensure_ascii=False); os.chmod(tmp,0o600); os.replace(tmp,STATE)
def acct_state(label):
    with LOCK:
        return STATE_DATA["accounts"].setdefault(label, {"buf":"","contexts":{}})
DEDUP_FILE=os.path.join(D,"dedup.json")
def load_dedup():
    if os.path.exists(DEDUP_FILE):
        try: return json.load(open(DEDUP_FILE))
        except Exception: pass
    return {}
DEDUP=load_dedup()
def save_dedup():
    tmp=DEDUP_FILE+".tmp"; json.dump(DEDUP, open(tmp,"w"), ensure_ascii=False); os.chmod(tmp,0o600); os.replace(tmp,DEDUP_FILE)
def dedup_is_duplicate(label, m):
    # Key on the server-side message identity so redeliveries after a poll
    # reconnect (same message, new queue id) are dropped instead of re-answered.
    frm=m.get("from_user_id") or ""
    mid=m.get("message_id")
    if mid: key=f"{label}|{frm}|mid:{mid}"
    else: key=f"{label}|{frm}|ct:{m.get('create_time_ms')}|seq:{m.get('seq')}"
    now=time.time()
    with LOCK:
        if key in DEDUP: return True
        DEDUP[key]=now
        # prune entries older than 48h, cap total size
        cutoff=now-48*3600
        for k in [k for k,v in DEDUP.items() if v<cutoff]: del DEDUP[k]
        if len(DEDUP)>5000:
            for k in sorted(DEDUP, key=lambda k: DEDUP[k])[:len(DEDUP)-5000]: del DEDUP[k]
        try: save_dedup()
        except Exception: pass
        return False
def write_status(label, **kw):
    with LOCK:
        st={}
        if os.path.exists(STATUS):
            try: st=json.load(open(STATUS))
            except Exception: st={}
        st.setdefault("accounts",{})[label]=kw; st["updated_at"]=time.time()
        qroot=os.path.join(D,"queue"); st["queue"]=sum(len([f for f in os.listdir(os.path.join(qroot,d)) if f.endswith(".json")]) for d in os.listdir(qroot) if os.path.isdir(os.path.join(qroot,d))) if os.path.isdir(qroot) else 0
        tmp=STATUS+".tmp"; json.dump(st, open(tmp,"w"), ensure_ascii=False); os.replace(tmp,STATUS)
def logline(s):
    with LOCK:
        with open(os.path.join(D,"bridge.log"),"a") as f: f.write(time.strftime("%F %T ")+s+"\n")
def convo_append(label, direction, text):
    # Rolling per-account conversation transcript (JSONL), read by the wake
    # hooks so each fresh reply worker sees the recent conversation instead
    # of starting cold. Trimmed to the last 60 entries when it grows.
    try:
        cdir=os.path.join(D,"convo"); os.makedirs(cdir, exist_ok=True)
        cp=os.path.join(cdir,label+".jsonl")
        with LOCK:
            with open(cp,"a") as f: f.write(json.dumps({"ts":time.time(),"dir":direction,"text":(text or "")[:300]}, ensure_ascii=False)+"\n")
            try:
                lines=open(cp).read().splitlines()
                if len(lines)>120:
                    with open(cp,"w") as f: f.write("\n".join(lines[-60:])+"\n")
            except Exception: pass
    except Exception: pass
# --- short-window message batching -------------------------------------
# Text/voice messages from the same sender that arrive in a burst are held
# briefly and queued as ONE combined item, so the user gets one merged
# reply instead of one reply per fragment. Media items are never held:
# they flush any pending batch and queue immediately, as before. The
# buffer is persisted on every change and flushed on startup, so a bridge
# restart inside the quiet window never loses a message (dedup has
# already consumed it by then).
BATCH_QUIET=10; BATCH_MAX_AGE=40; BATCH_MAX_N=8
PENDING_FILE=os.path.join(D,"pending_batch.json")
BATCH_LOCK=threading.Lock()
PENDING={}  # (label, frm) -> {"items":[q,...], "first":ts, "timer":Timer|None}
def save_pending():
    try:
        data={f"{k[0]}|{k[1]}": v["items"] for k,v in PENDING.items() if v["items"]}
        tmp=PENDING_FILE+".tmp"; json.dump(data, open(tmp,"w"), ensure_ascii=False); os.chmod(tmp,0o600); os.replace(tmp,PENDING_FILE)
    except Exception: pass
def write_queue_item(q):
    qdir=os.path.join(D,"queue",q["account"]); os.makedirs(qdir, exist_ok=True)
    qpath=os.path.join(qdir,q["id"]+".json")
    with open(qpath,"w") as f: json.dump(q,f,ensure_ascii=False)
    os.chmod(qpath,0o600)
def flush_batch(key):
    with BATCH_LOCK:
        ent=PENDING.pop(key, None)
        if not ent or not ent["items"]:
            save_pending(); return
        if ent.get("timer"):
            try: ent["timer"].cancel()
            except Exception: pass
        items=ent["items"]; save_pending()
    if len(items)==1:
        q=items[0]; write_queue_item(q)
        logline(f"[{q['account']}] queued {q['id']} from {q['from']}: {q['text'][:100]}")
        return
    first=items[0]
    text="\n".join(i["text"] for i in items if i["text"]).strip()
    q=dict(first)
    q["text"]=text
    q["merged"]=len(items)
    q["merged_ids"]=[i["id"] for i in items]
    q["media"]=not bool(text)
    if any(i["kind"]=="voice" for i in items):
        q["kind"]="voice"
        for i in reversed(items):
            if i.get("voice_media"): q["voice_media"]=i["voice_media"]; break
    q["fb_template"]=any(i.get("fb_template") for i in items)
    q["ts"]=items[-1]["ts"]
    write_queue_item(q)
    logline(f"[{q['account']}] batch merged {len(items)} msgs -> {q['id']} from {q['from']}: {text[:100]}")
def enqueue_or_batch(q):
    label=q["account"]; frm=q["from"]; key=(label, frm)
    if q.get("media_files"):
        flush_batch(key)
        write_queue_item(q)
        logline(f"[{label}] queued {q['id']} from {frm}: {q['text'][:100]}")
        return
    flush_now=False
    with BATCH_LOCK:
        ent=PENDING.setdefault(key, {"items":[], "first":time.time(), "timer":None})
        ent["items"].append(q)
        if ent.get("timer"):
            try: ent["timer"].cancel()
            except Exception: pass
            ent["timer"]=None
        save_pending()
        if len(ent["items"])>=BATCH_MAX_N or time.time()-ent["first"]>=BATCH_MAX_AGE:
            flush_now=True
        else:
            t=threading.Timer(BATCH_QUIET, flush_batch, args=(key,)); t.daemon=True; ent["timer"]=t; t.start()
    if flush_now: flush_batch(key)
def restore_pending():
    if not os.path.exists(PENDING_FILE): return
    try: data=json.load(open(PENDING_FILE))
    except Exception: return
    for k, items in (data or {}).items():
        if items: PENDING[tuple(k.split("|",1))]={"items":items, "first":time.time(), "timer":None}
    for key in list(PENDING.keys()): flush_batch(key)

def headers(token):
    uin=base64.b64encode(struct.pack(">I", random.randint(0,2**32-1))).decode()
    return {"Content-Type":"application/json","Authorization":f"Bearer {token}","AuthorizationType":"ilink_bot_token","X-WECHAT-UIN":uin}
def post(cred, path, body, timeout=45):
    req=urllib.request.Request(f"{cred.get('baseurl','https://ilinkai.weixin.qq.com')}/{path}", data=json.dumps(body).encode(), headers=headers(cred["bot_token"]), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode() or "{}")
def send_text(cred, to, ctx, text):
    body={"msg":{"to_user_id":to,"client_id":str(uuid.uuid4()),"message_type":2,"message_state":2,"item_list":[{"type":1,"text_item":{"text":text}}],"context_token":ctx}}
    return post(cred, "ilink/bot/sendmessage", body, timeout=20)
def send_typing(label, cred, to, ctx):
    try:
        ast=acct_state(label)
        ticket=(ast.get("typing") or {}).get(to)
        if not ticket:
            cfg=post(cred, "ilink/bot/getconfig", {"ilink_user_id":to, "context_token":ctx}, timeout=10)
            ticket=cfg.get("typing_ticket")
            if ticket: ast.setdefault("typing",{})[to]=ticket
        if ticket:
            post(cred, "ilink/bot/sendtyping", {"ilink_user_id":to, "typing_ticket":ticket, "status":1}, timeout=10)
    except Exception as e: logline(f"[{label}] typing error {e}")

def handle_msg(label, cred, m):
    frm=m.get("from_user_id"); ctx=m.get("context_token")
    if dedup_is_duplicate(label, m):
        logline(f"[{label}] dedup: dropped redelivered message_id={m.get('message_id')} from {frm}")
        return
    ast=acct_state(label)
    texts=[]; voice_media=None; has_voice=False; media_files=[]
    for it in m.get("item_list") or []:
        ti=it.get("text_item") or {}
        if ti.get("text"): texts.append(ti["text"])
        if it.get("image_item") or it.get("video_item"):
            kind0="image" if it.get("image_item") else "video"
            try:
                mp, fr = download_item_media(kind0, it, os.path.join(D,"media"), hashlib.sha1(f"{label}|{frm}|{time.time()}".encode()).hexdigest()[:16])
                media_files.append({"kind":kind0,"path":mp,"frames":fr})
            except Exception as e: logline(f"[{label}] media download error {e}")
        vi=it.get("voice_item")
        if vi:
            has_voice=True
            if vi.get("text"): texts.append(vi["text"])
            md=vi.get("media") or {}
            voice_media={"encrypt_query_param": md.get("encrypt_query_param"), "aes_key": md.get("aes_key"), "encode_type": vi.get("encode_type"), "playtime": vi.get("playtime")}
    text=" ".join(texts).strip()
    if has_voice or not text:
        try:
            rp=os.path.join(D,"raw",str(int(time.time()))+"-"+label+".json"); json.dump(m, open(rp,"w"), ensure_ascii=False); os.chmod(rp,0o600)
        except Exception: pass
    if frm and ctx: ast["contexts"][frm]=ctx
    _kind0=("voice" if has_voice else (media_files[0]["kind"] if media_files else "text"))
    convo_append(label, "in", text if text else ("[语音]" if _kind0=="voice" else ("[图片]" if _kind0=="image" else "[视频]")))
    if not frm: return
    fb=False
    if ctx and media_files and not text and any(f.get("kind")=="video" for f in media_files):
        try: send_text(cred, frm, ctx, "收到消息，预计 2 分钟左右回复您"); convo_append(label, "out", "收到消息，预计 2 分钟左右回复您")
        except Exception as e: logline(f"[{label}] media ack error {e}")
    if ctx and text:
        fbt=keyword_template(text, label)
        if fbt:
            fb=True
            try:
                r=send_text(cred, frm, ctx, fbt); convo_append(label, "out", fbt); logline(f"[{label}] keyword template sent to {frm}")
                with open(os.path.join(D,"history.log"),"a") as f: f.write(json.dumps({"account":label,"id":"keyword-template","to":frm,"q":text,"text":fbt,"ts":time.time(),"resp":r}, ensure_ascii=False)+"\n")
            except Exception as e: logline(f"[{label}] feedback template error {e}")
            send_typing(label, cred, frm, ctx)
        else:
            fr=fast_reply(text, label)
            if fr:
                try:
                    r=send_text(cred, frm, ctx, fr); convo_append(label, "out", fr); logline(f"[{label}] fast-replied to {frm}: {fr[:60]}")
                    with open(os.path.join(D,"history.log"),"a") as f: f.write(json.dumps({"account":label,"id":"fast","to":frm,"q":text,"text":fr,"ts":time.time(),"resp":r}, ensure_ascii=False)+"\n")
                except Exception as e: logline(f"[{label}] fast-reply error {e}")
                return
            if len(text) >= 150:
                try: send_text(cred, frm, ctx, "收到消息，预计 2–3 分钟回复您"); convo_append(label, "out", "收到消息，预计 2–3 分钟回复您")
                except Exception as e: logline(f"[{label}] ack error {e}")
            send_typing(label, cred, frm, ctx)
    mid=hashlib.sha1(f"{label}|{frm}|{text}|{time.time()}".encode()).hexdigest()[:16]
    kind=("voice" if has_voice else (media_files[0]["kind"] if media_files else "text"))
    q={"id":mid,"account":label,"owner_user":cred.get("ilink_user_id"),"from":frm,"text":text,"ts":time.time(),"media": not bool(text),"kind":kind,"voice_media":voice_media,"media_files":media_files,"template_hit":fb}
    enqueue_or_batch(q)
def account_loop(label, cred):
    ast=acct_state(label)
    write_status(label, running=True, token_expired=False, last_error="")
    logline(f"[{label}] bridge thread started for {cred.get('ilink_bot_id')}")
    while True:
        try:
            resp=post(cred, "ilink/bot/getupdates", {"get_updates_buf":ast.get("buf",""), "base_info":{"channel_version":"0.1.0"}}, timeout=45)
        except Exception as e:
            write_status(label, running=True, last_error=str(e)[:200]); logline(f"[{label}] getupdates error {e}"); time.sleep(5); continue
        if resp.get("errcode")==-14 or resp.get("ret")==-14:
            write_status(label, running=True, token_expired=True, last_error="errcode -14 token expired"); logline(f"[{label}] token expired -14"); time.sleep(60); continue
        if resp.get("get_updates_buf"): ast["buf"]=resp["get_updates_buf"]
        save_state()  # persist poll progress BEFORE handling, shrinking the redelivery window
        for m in resp.get("msgs") or []:
            try: handle_msg(label, cred, m)
            except Exception as e: logline(f"[{label}] handle error {e}")
        save_state()
        write_status(label, running=True, token_expired=False, last_poll_at=time.time(), last_error="")
def startup_backlog_scan():
    # On every start/restart: scan both lanes' backlog first and reset the hook
    # debounce state so queued items trigger processing immediately.
    total=0
    qroot=os.path.join(D,"queue")
    labels=sorted(d for d in os.listdir(qroot) if os.path.isdir(os.path.join(qroot,d))) if os.path.isdir(qroot) else []
    for label in labels:
        qd=os.path.join(D,"queue",label)
        try: n=len([f for f in os.listdir(qd) if f.endswith(".json")])
        except Exception: n=0
        total+=n
        if n: logline(f"[startup] backlog {label}: {n} queued item(s) pending processing")
    if total:
        sdir=os.path.join(os.path.expanduser("~"),"hooks","state")
        try:
            for sf in os.listdir(sdir):
                if sf.startswith("weixin-inbox-") and sf.endswith("-last.json"):
                    try: os.remove(os.path.join(sdir,sf))
                    except Exception: pass
        except Exception: pass
        logline(f"[startup] backlog total {total}; hook debounce reset so processing triggers now")
    else:
        logline("[startup] backlog scan: queues empty")
def main():
    os.makedirs(os.path.join(D,"queue"), exist_ok=True); os.makedirs(os.path.join(D,"raw"), exist_ok=True); os.makedirs(os.path.join(D,"media"), exist_ok=True)
    startup_backlog_scan()
    restore_pending()
    threads=[]
    adir=os.path.join(D,"accounts")
    for fn in sorted(os.listdir(adir)):
        if not fn.endswith(".json"): continue
        label=fn[:-5]; cred=json.load(open(os.path.join(adir,fn)))
        t=threading.Thread(target=account_loop, args=(label, cred), daemon=True); t.start(); threads.append(t)
    logline(f"bridge started with {len(threads)} account(s)")
    while True: time.sleep(30)
if __name__=="__main__": main()
