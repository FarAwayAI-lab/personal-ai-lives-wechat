# iLink QR login for one account label.
# Usage: python3 login.py <label>
# Fetches a login QR code, saves qrcode_<label>.png next to this script, then
# polls until the user scans & confirms in WeChat (5 min). On success writes
# accounts/<label>.json (mode 600) with bot_token / ilink_bot_id /
# ilink_user_id / baseurl. NEVER print or commit the token.
import urllib.request, urllib.parse, json, time, os, sys

D = os.path.dirname(os.path.abspath(__file__))
BASE = "https://ilinkai.weixin.qq.com"
label = sys.argv[1] if len(sys.argv) > 1 else "main"

def get(path):
    req = urllib.request.Request(f"{BASE}/{path}", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode() or "{}")

r = get("ilink/bot/get_bot_qrcode?bot_type=3")
qrcode_id = r.get("qrcode")
img_content = r.get("qrcode_img_content")
if not qrcode_id:
    print("ERROR get_bot_qrcode:", r); sys.exit(2)
try:
    import qrcode as qr
    img = qr.make(img_content or qrcode_id)
    png = os.path.join(D, f"qrcode_{label}.png")
    img.save(png)
    print(f"QR saved to {png} — scan it with the WeChat account for label '{label}'.")
except ImportError:
    print("Open this URL and scan the QR on the page:", img_content)

deadline = time.time() + 300
while time.time() < deadline:
    try:
        data = get(f"ilink/bot/get_qrcode_status?qrcode={urllib.parse.quote(qrcode_id)}")
    except Exception as e:
        print("poll error:", e); time.sleep(2); continue
    if data.get("status") == "confirmed" or data.get("bot_token"):
        out = os.path.join(D, "accounts", f"{label}.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        cred = {k: data.get(k) for k in ("bot_token", "ilink_bot_id", "ilink_user_id", "baseurl") if data.get(k)}
        with open(out, "w") as f:
            json.dump(cred, f, ensure_ascii=False)
        os.chmod(out, 0o600)
        print(f"confirmed — credentials saved to {out} (bot {cred.get('ilink_bot_id')})")
        break
    if data.get("status") in ("expired", "cancelled"):
        print("QR", data.get("status"), "— run again for a fresh code."); sys.exit(3)
    time.sleep(1)
else:
    print("timeout — no scan within 5 minutes"); sys.exit(4)
