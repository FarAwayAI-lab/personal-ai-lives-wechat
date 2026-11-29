# Send a WeChat voice message via iLink: upload SILK audio, then sendmessage with a voice_item.
# Usage: python3 send_voice.py --account main --to <user_id> --file <audio.silk> --playtime <ms> [--text "<transcript>"]
import json, os, sys, uuid, base64, struct, random, hashlib, urllib.request, urllib.parse, argparse, time
D=os.path.dirname(os.path.abspath(__file__))
CDN="https://novac2c.cdn.weixin.qq.com/c2c"
ap=argparse.ArgumentParser(); ap.add_argument("--to", required=True); ap.add_argument("--account", default="main"); ap.add_argument("--file", required=True); ap.add_argument("--playtime", type=int, required=True); ap.add_argument("--text"); ap.add_argument("--media-type", type=int, default=3)
a=ap.parse_args()
label=a.account; to=a.to
cred=json.load(open(os.path.join(D,"accounts",label+".json"))); TOKEN=cred["bot_token"]; BASE=cred.get("baseurl","https://ilinkai.weixin.qq.com")
state=json.load(open(os.path.join(D,"state.json")))
ast=(state.get("accounts") or {}).get(label) or {}
ctx=(ast.get("contexts") or {}).get(to)
if not ctx: print("ERROR no context_token for recipient"); sys.exit(2)
def headers():
    uin=base64.b64encode(struct.pack(">I", random.randint(0,2**32-1))).decode()
    return {"Content-Type":"application/json","Authorization":f"Bearer {TOKEN}","AuthorizationType":"ilink_bot_token","X-WECHAT-UIN":uin}
def post(path, body, timeout=30):
    req=urllib.request.Request(f"{BASE}/{path}", data=json.dumps(body).encode(), headers=headers(), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode() or "{}")
data=open(a.file,"rb").read()
rawsize=len(data); md5=hashlib.md5(data).hexdigest()
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
key=os.urandom(16); cipher=AES.new(key, AES.MODE_ECB).encrypt(pad(data,16)); filesize=len(cipher)
filekey=os.urandom(16).hex()
resp=post("ilink/bot/getuploadurl", {"filekey":filekey,"media_type":a.media_type,"to_user_id":to,"rawsize":rawsize,"rawfilemd5":md5,"filesize":filesize,"no_need_thumb":True,"aeskey":key.hex(),"base_info":{"channel_version":"0.1.0"}})
up_url=(resp.get("upload_full_url") or "").strip()
if not up_url:
    up=resp.get("upload_param")
    if not up: print("ERROR getuploadurl:", resp); sys.exit(3)
    up_url=f"{CDN}/upload?encrypted_query_param={urllib.parse.quote(up, safe='')}&filekey={filekey}"
req=urllib.request.Request(up_url, data=cipher, headers={"Content-Type":"application/octet-stream"}, method="POST")
with urllib.request.urlopen(req, timeout=60) as r:
    dl_param=r.headers.get("x-encrypted-param")
if not dl_param: print("ERROR upload: no x-encrypted-param"); sys.exit(4)
voice_item={"media":{"encrypt_query_param":dl_param,"aes_key":base64.b64encode(key.hex().encode()).decode(),"encrypt_type":1},"encode_type":4,"bits_per_sample":16,"sample_rate":16000,"playtime":a.playtime}
if a.text: voice_item["text"]=a.text
item={"type":3,"voice_item":voice_item}
msg={"to_user_id":to,"client_id":str(uuid.uuid4()),"message_type":2,"message_state":2,"item_list":[item],"context_token":ctx}
out=post("ilink/bot/sendmessage", {"msg":msg}, timeout=20)
def convo_out(label, text):
    try:
        cd=os.path.join(D,"convo"); os.makedirs(cd, exist_ok=True)
        with open(os.path.join(cd,label+".jsonl"),"a") as f: f.write(json.dumps({"ts":time.time(),"dir":"out","text":(text or "")[:300]}, ensure_ascii=False)+"\n")
    except Exception: pass
print("sent voice:", out)
if isinstance(out, dict) and out.get("message_id"): convo_out(label, "[语音] "+(a.text or ""))
with open(os.path.join(D,"history.log"),"a") as f: f.write(json.dumps({"account":label,"id":None,"to":to,"kind":"voice-out","file":a.file,"ts":time.time(),"resp":out}, ensure_ascii=False)+"\n")
