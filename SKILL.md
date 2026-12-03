---
name: personal-ai-lives-wechat
description: Connect WeChat to an AI agent via Tencent's iLink (ClawBot) gateway — QR login, a long-poll bridge, per-account reply lanes, text/image/video/voice messaging, and the duplicate-prevention and self-healing rules that make it reliable in production.
---

# Personal AI Lives in WeChat — the WeChat iLink Bridge

Use this skill when the user wants their AI assistant reachable inside
WeChat: scan a QR code once, and the assistant can receive and reply to
WeChat messages (text, images, video, and voice notes in) as itself, for one or several
WeChat accounts, each with strict privacy isolation. The bridge is deliberately agent-agnostic: the reply worker behind each lane can be any personal AI — nothing in the bridge, the queues or the senders is tied to one model or vendor.

The gateway is Tencent's iLink (the "ClawBot plugin") HTTP API. It is a
bot identity in 1-to-1 private chat: the bot can only reply to users who
have messaged it, echoing the incoming message's `context_token`.

## Architecture

```
WeChat user ──► iLink gateway ──► bridge.py (one long-poll thread/account)
                                     │  fast path: instant local replies
                                     │  keyword templates: ETA + checklist
                                     ▼
                              queue/<account>/*.json
                                     │  hook wakes the account's lane worker
                                     ▼
                        agent composes reply ──► send_reply.py ──► user
```

- `scripts/bridge.py` — long-poll inbox; persists the poll cursor before
  handling; dedup registry; downloads/decrypts media at intake; fast path
  and keyword templates; typing indicator; writes `status.json`.
- `scripts/send_reply.py` — text replies through the **claim path**
  (atomic claim, `--eta` marker). This is the only supported way to send.
- `scripts/send_media.py` — image/video (voice replies ride along as
  short videos; native outbound voice is silently dropped by the
  gateway — see protocol.md). `scripts/send_voice.py` is kept as a
  record of the (blocked) native-voice attempt.
- `scripts/login.py` — QR login per account label.
- `scripts/fastpath.py` — deterministic instant replies + keyword
  templates (configure name, timezone, templates at the top).
- `scripts/queue_watchdog.py` — lists items queued >90 s (stall backstop).
- `scripts/weixin-inbox-hook.sh` — example poller/waker with per-id wake
  suppression; one per account.
- `scripts/weixin-ilink-bridge.service` — systemd unit template.
- `references/protocol.md` — endpoints, item types, media upload, voice
  format, delivery semantics.
- `references/operations.md` — duplicate prevention, ambiguous-failure
  discipline, latency design, multi-account privacy, self-healing,
  silent-drop outages. **Read before operating the bridge.**
- `references/lane-prompt.md` — reply-worker prompt template.
- `references/healthcheck.md` — 15-minute health/self-heal task template.
- `references/care-plan.md` — proactive daily care: the onboarding rule
  (ask remark + relationship first), per-lane relationship stances,
  opt-in meal check-ins with photo food analysis, the two-day silence
  ladder, and a care template library by population (elderly, students,
  teachers, exam candidates, office workers, …).
- `references/weather-nightly.md` — nightly weather advisory per lane:
  the first message asks for the person's city (never assumed), the
  answer is kept in a per-lane state file, and once the city is known a
  short tomorrow-weather message goes out every evening ~22:30.
- `references/pickup-code-digest.md` — pickup-code digest: an iPhone
  Shortcuts automation forwards parcel SMS containing 取件码 to the
  assistant's mailbox, codes are aggregated in a ledger, and a
  consolidated digest is pushed to the owner's WeChat twice a day
  (18:00 and 21:00) until each pickup is confirmed.

## Setup

1. Install dependencies: `pip install pycryptodome qrcode pilk`
   (plus `ffmpeg` for video frames). Note: do NOT install PyPI `pysilk` —
   it is an empty placeholder; `pilk` is the SILK codec library.
2. Copy `scripts/` to your install directory (e.g. `/opt/weixin-ilink`)
   and create `accounts/`, `queue/`, `done/`, `media/`, `raw/` inside it.
3. For each WeChat account: `python3 login.py <label>` and have the
   account holder scan the QR. Credentials land in
   `accounts/<label>.json` (mode 600). **Tokens never go anywhere else** —
   not into chat, logs, memory files, or git.
4. Install the systemd unit (adjust paths), `daemon-reload`, enable,
   start. Verify `status.json` shows every account polling.
5. Wire one wake hook per account (template in
   `scripts/weixin-inbox-hook.sh`) to your agent runtime, with the lane
   prompt from `references/lane-prompt.md`.
6. Schedule the health check (`references/healthcheck.md`) every 15 min
   and a queue watchdog every minute.
7. Test end-to-end per account: a short question (fast, single reply), a
   long task (one ETA, one answer), an image, a voice message in and out.
   For voice replies, have a human confirm the voice-video actually
   arrives and plays on the phone — a `message_id` in the send response
   is not sufficient proof of anything (the gateway issues one even for
   voice messages it then silently drops).

## Non-negotiable rules

- Reply only with the `context_token` of the **latest** incoming message;
  a stale context silently drops or fails.
- `message_id` in the send response is the only delivery proof;
  `{"ret": 0}` without one is a silent drop.
- Claim before send — on every send path, media included; a failed or
  unconfirmed send is never returned to the queue; ETAs go through the
  claim path. (operations.md explains the incidents behind each of
  these.)
- An ETA is a placeholder, never a draft of the answer: it names only
  the task and the time. Anything whose outcome fits in one message
  (a confirmation, a settings change) gets exactly one reply — the
  result itself, with no ETA before it.
- One lane per account; accounts are fully isolated from each other.
- Long content goes as a file (host it, send one short link message) —
  never split it into a burst of text messages; bursts trip the
  platform's risk control (`ret -2 "prepare failed"`), and retrying
  makes it worse. See operations.md.
- Health checks self-heal silently and speak up only for token expiry
  (-14) or a failed repair.
