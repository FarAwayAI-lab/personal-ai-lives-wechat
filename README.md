# wechat-ilink-bridge-skill

把微信接到你的 AI 助手上：扫一次码，助手就能在微信里收发消息 —— 文字、语音、图片、视频都行，还能同时接多个微信号、每个号严格隔离隐私。

Connect WeChat to your AI agent via Tencent's iLink (ClawBot) gateway: one QR scan, then your assistant can exchange text, voice, image and video messages in WeChat — for multiple accounts, each strictly isolated.

This repository is an agent **skill** (SKILL.md + working scripts + the operations playbook), distilled from a production deployment that ran four accounts for a family. It includes the parts that are usually learned the hard way:

- **Protocol reference** — endpoints, item types, media upload, the exact voice format (SILK, 16 kHz, `0x02` prefix) that actually renders on the phone.
- **Duplicate-proof reply pipeline** — atomic claim-before-send, ambiguous-failure discipline, ETA claim markers, wake suppression, a persisted dedup registry.
- **Latency design** — local fast path for simple questions, keyword templates with information checklists, one reply lane per account.
- **Self-healing** — a 15-minute health check that restores the service after VM replacements and only speaks up when a human must rescan a QR code.

## Layout

- `SKILL.md` — the skill itself: architecture, setup, non-negotiable rules.
- `scripts/` — bridge, login, senders (text/media/voice), fast path, watchdog, hook and systemd templates.
- `references/` — `protocol.md`, `operations.md`, `lane-prompt.md`, `healthcheck.md`.

## Quick start

```bash
pip install pycryptodome qrcode pilk   # plus ffmpeg for video frames
cp -r scripts/ /opt/weixin-ilink && cd /opt/weixin-ilink
python3 login.py main                  # scan the QR with WeChat
# install weixin-ilink-bridge.service, start it, wire a wake hook per account
```

Then read `references/operations.md` before going live — every rule in it corresponds to a real incident.

## Security

Bot tokens live only in `accounts/<label>.json` (mode 600). They are never logged, committed, or pasted into chats. The `.gitignore` here excludes all runtime state (credentials, queues, logs, media) — keep it that way.

## License

MIT
