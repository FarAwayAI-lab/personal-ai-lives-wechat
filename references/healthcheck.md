# Health-check task template (run every ~15 minutes)

Check the health of the WeChat iLink bridge (multi-account; use the
accounts actually present in `status.json`) and self-heal in this order.
Do only this.

1. **Check**: `systemctl is-active weixin-ilink-bridge.service` and read
   `status.json` in the bridge directory. Healthy = service `active`,
   top-level `updated_at` no older than 3 minutes, and every account has
   `token_expired == false` and empty `last_error`. If fully healthy, end
   silently — send the user nothing.
2. **Heal step 1 — unit file lost** (the classic symptom of a replaced
   VM): if `systemctl is-active` reports "could not be found" or
   `/etc/systemd/system/weixin-ilink-bridge.service` is missing, run:
   `cp <bridge-dir>/weixin-ilink-bridge.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable weixin-ilink-bridge.service`
3. **Heal step 2 — Python packages lost**: run
   `python3 -c "import Crypto, qrcode, pilk"`. On `ModuleNotFoundError`,
   run `pip install --break-system-packages pycryptodome qrcode pilk` and
   verify again.
4. **Heal step 3 — restart**: `systemctl restart weixin-ilink-bridge.service`,
   wait 10 s, re-check against step 1. Healthy → end silently (never
   report a successful self-heal).
5. **Token expired (cannot self-heal)**: if any account has
   `token_expired == true` (errcode -14), do not restart repeatedly.
   Report once: which account's WeChat login expired and that a fresh QR
   scan is needed, and that you are ready to fetch a code at any time.
6. **Heal failed**: only if steps 2–4 ran and the bridge is still
   unhealthy (and it is not token expiry), report once with the concrete
   error (the account's `last_error` or the systemctl error) and the
   repairs you tried. Do not spam repeats.
7. **Lane poll staleness** (every pass, even when step 1 looked healthy):
   a whole-bridge check cannot see one dead lane — the service stays
   `active` and other accounts keep `status.json` fresh. For each
   account, compare its last successful poll time (`last_poll_at`) with
   now; an account whose entry has no successful poll yet ages from the
   bridge process start. If a lane's last successful poll is more than
   ~10 minutes old (and its token is not expired — step 5 owns that),
   restart the service once, wait ~90 s, and re-check. Still stale →
   report once, naming the lane. Keep a small state file recording the
   restart and the lanes involved, so a persistently stale lane draws
   one restart plus one report per episode (e.g. per hour), not a
   restart every pass. Silent when every lane is advancing.
8. **Retention sweep** (every pass): reclaim disk before it becomes the
   incident. Delete queued-item archives (`done/`) older than 30 days,
   raw message dumps (`raw/`) and downloaded media (`media/`) older
   than 14 days — except media still referenced by a pending queue
   item, which is never deleted. Quarantined corrupt queue files are
   reclaimed on the same 30-day window. Rotate the bridge, history, and
   watchdog logs when one exceeds ~5 MB, keeping a single `.old`. Cap
   each set's deletions per pass (e.g. the oldest 200): an over-full set
   drains over successive passes and reports the remainder, so a clock
   or timestamp anomaly can never turn housekeeping into a mass
   deletion. Silent unless the cap trips.

Never read or print any `bot_token` from the `accounts/` directory.
