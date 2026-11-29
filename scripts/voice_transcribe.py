# Fallback: download a queued voice message from the WeChat CDN, AES-decrypt,
# SILK -> WAV. (Normally unnecessary: inbound voice items already carry
# WeChat's own ASR transcript in voice_item.text, which the bridge uses.)
# Usage: python3 voice_transcribe.py --id <queue_id>  -> prints WAV path.
# Requires: pip install pilk   (NOT "pysilk" — the PyPI pysilk 0.0.1 package
# is an empty placeholder with no module.)
import json, os, sys, base64, argparse, urllib.request, urllib.parse, glob
D = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser(); ap.add_argument("--id", required=True); a = ap.parse_args()
_c = [os.path.join(D, "queue", a.id + ".json")] + glob.glob(os.path.join(D, "queue", "*", a.id + ".json"))
_qp = next((c for c in _c if os.path.exists(c)), None)
if not _qp: print("ERROR queue item not found"); sys.exit(2)
q = json.load(open(_qp))
vm = q.get("voice_media") or {}
eqp = vm.get("encrypt_query_param")
if not eqp: print("ERROR no encrypt_query_param"); sys.exit(2)
def parse_key(raw):
    b = base64.b64decode(raw)
    if len(b) == 16: return b
    if len(b) == 32: return bytes.fromhex(b.decode())
    raise ValueError(f"unexpected key len {len(b)}")
key = parse_key(vm["aes_key"])
url = "https://novac2c.cdn.weixin.qq.com/c2c/download?encrypted_query_param=" + urllib.parse.quote(eqp, safe="")
with urllib.request.urlopen(url, timeout=30) as r: cipher = r.read()
from Crypto.Cipher import AES
plain = AES.new(key, AES.MODE_ECB).decrypt(cipher)
pad = plain[-1]
if 1 <= pad <= 16: plain = plain[:-pad]
silk_path = os.path.join(D, "media", a.id + ".silk"); wav_path = os.path.join(D, "media", a.id + ".wav")
os.makedirs(os.path.join(D, "media"), exist_ok=True)
open(silk_path, "wb").write(plain)
import pilk
pilk.silk_to_wav(silk_path, wav_path)  # handles the 0x02 prefix WeChat adds
print(wav_path)
