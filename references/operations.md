# Operations: the hard lessons

Everything below was learned from a production deployment (four accounts,
one bridge, agent-composed replies). Each rule exists because the failure
already happened.

## Never send the same reply twice

Duplicate replies are the worst failure mode of this architecture — worse
than a missed reply, because the user sees the bot stutter. Four mechanisms
combine to prevent them:

1. **Persist the poll cursor before handling messages** (protocol.md).
   Reconnect redelivery is the main duplicate source.
2. **A persisted dedup registry** keyed `account|from|message_id`
   (fallback: `create_time_ms`+`seq`), kept 48 h, checked before a message
   is queued. Redeliveries are dropped and logged, never re-answered.
   The fallback needs its own fallback: a message that arrives with
   *none* of the identity fields (no `message_id`, no `create_time_ms`,
   no `seq`) must not let the key collapse to a constant — every later
   id-less message from that sender would be dropped as a "duplicate"
   for the life of the registry. Instead, synthesize a fallback key
   from a hash of the message's stable content (a projection of its
   items onto their durable fields — text, ASR transcript, media
   identifiers — never volatile fields like context tokens) plus the
   arrival minute, and log every use of it loudly so the shape's real
   frequency is measurable. If no key can be formed at all, **fail
   open**: process the message and log it. A rare duplicate is
   recoverable; a silently swallowed message is not.
3. **Atomic claim before send.** The send script renames the queue file to
   `done/` *before* calling the API. If the file is already gone, another
   worker owns the item: exit code 3, send nothing, stop. This applies to
   **every** send path — text, image, and media/video scripts all claim
   before sending, never after. (The media scripts originally claimed
   *after* sending; aligning them with the text path closed the same
   duplicate hole on the sibling path.)
4. **Wake suppression.** If your poller wakes an agent every few seconds,
   one queue item will wake many workers before the first finishes. Keep a
   per-id last-wake timestamp and suppress re-waking the same id for ~90 s
   while it stays queued. A 1-minute watchdog that force-wakes items older
   than ~90 s is the stall backstop (see `scripts/queue_watchdog.py`).
5. **Atomic writes, careful clearing.** Queue files are written atomically
   (write to a temp file, then rename into place), so a crash mid-write
   never leaves a torn item behind. Burst-batched messages sit in a buffer
   that is also persisted across restarts; the buffer — in memory and on
   disk — is cleared only *after* the merged queue file has been written
   successfully. Clearing first loses the messages if the write fails.

## Transport failure is ambiguous — act accordingly

"Remote end closed connection without response" means the request *may*
have arrived. Therefore:

- Retry **once, inside the same process**, after ~3 s.
- If it still fails, **do not put the queue item back**. Restoring it lets
  the next worker compose its *own* version of the reply, and the user
  receives two or three near-identical messages. Mark the item
  `send_unconfirmed` in the history log instead. A missed reply can be
  re-sent deliberately; duplicates cannot be un-sent.
- Never manually re-send a reply for an item from an operator console
  either — that is exactly how one incident here produced a third copy.

## Delivery confirmation: what "sent" means

A send counts as **delivered only when the response carries a
`message_id` AND `ret == 0`**. Everything else is *unconfirmed*:

- a bare `{"ret": 0}` with no `message_id` — the gateway's silent-drop
  signature;
- `ret -2` ("prepare failed");
- a transport failure (see above).

Unconfirmed means *unknown*, not "delivered" and not "definitely lost".
The discipline around it:

- The send is recorded distinctly in the history log (marked
  `send_unconfirmed`, with the raw response), and the send script exits
  with a distinct code (2) so callers can tell the outcomes apart:
  0 = delivered, 2 = unconfirmed, 3 = already claimed by another worker,
  4 = the queue item was corrupt or unusable and has been quarantined —
  never retry it (see the next section).
- An unconfirmed item is **never put back in the queue** (re-queueing is
  what caused the triple duplicate above) and never blindly retried. If a
  human decides the message truly never arrived, re-send it deliberately,
  once.
- This applies to **every** send path with no exceptions: queue replies,
  ETAs, progress updates, direct (non-queue) `--to` sends, image sends,
  and media/video sends all follow the same rule and the same exit codes.
  The media scripts originally had their own, looser failure handling;
  unifying them with the text path is what made the behaviour auditable.
- Every outbound send — including direct `--to` sends and media sends —
  is appended to the history log with its full response. If a send is not
  in the history log, it did not happen; if it is, you can see exactly
  what the gateway said.

## Corrupt queue files are quarantined, never fatal

Queue files are written atomically, but a file can still end up torn or
schema-invalid (a crash at the wrong layer, a hand-edited file, a disk
hiccup). Every consumer that *parses* queue files — the send scripts and
the wake-payload builders alike — must treat an unparseable or
schema-invalid file the same way:

- Atomically rename it out of the `*.json` namespace (e.g. suffix
  `.corrupt-<timestamp>-<pid>`), so no consumer ever sees it again, and
  log the quarantine in the history log.
- Send scripts then exit with the distinct code **4**; payload builders
  skip the item and continue with the rest. No tracebacks, no wedged
  lane, no worker composing a "substitute" reply for an item it could
  not read.
- Distinguish the races: if the file simply vanished between the
  existence check and the read, another worker claimed it — that is the
  ordinary exit 3, not corruption, and leaves no quarantine behind.
- Quarantined files are evidence, not trash: the retention sweep
  reclaims them on the same window as the sent-item archive (30 days),
  so a corruption event stays countable and inspectable until then.

## Irreversible actions need a code-level gate, not just a prompt rule

If a reply worker can trigger an irreversible real-world action through
a helper script — unlocking a door or a car is the canonical case — the
prompt instruction "ask the user to confirm first" is only the first
layer. Prompts get compacted, misread, or routed around; they are not
enforcement. The executing script itself must refuse unless the caller
passes an explicit per-call confirmation flag (an exact token, e.g.
`--confirm`), and its refusal must be machine-distinguishable from a
connection failure, so the worker renders a confirmation request rather
than an error. Every attempt — refused or executed — is appended to the
audit log with its outcome. The flag cannot prove the user actually
consented; what it proves is a deliberate per-invocation opt-in by the
caller, which is the strongest guarantee the code layer can honestly
claim. Keep both layers: the prompt makes the worker ask, the code
makes "forgot to ask" impossible to execute.

## ETAs go through the claim path too

If a worker announces "I'll need ~N minutes" via an unclaimed side
channel while another worker answers the question, the user gets both.
So the ETA send must claim the item the same way (`send_reply.py --eta`):
it claims the queue file, writes a **marker file before sending** (so an
ambiguous ETA failure doesn't brick the final answer), and the same flow's
final send is allowed through via the marker. Every marker write — the
initial claim and the progress-update refresh alike — is **atomic**:
write to a per-process temp name, then rename over the marker. A crash
mid-write must never leave a torn marker behind; a marker that fails to
parse is silently indistinguishable from no marker, and the item loses
its final send. A via-marker send atomically
takes the marker first; the loser exits 3. Rules for workers:

- No ETA at all for items that can be answered immediately (including
  status checks). ETA only for genuinely long work.
- If the bridge already sent an ETA for the item (long text, video,
  keyword template), never send a second one — just do the work.
- At most one ETA + one progress update per item; a progress update goes
  through the plain `--to` path and every `--to` send is written to the
  history log so it stays auditable.
- Known limit: the marker lives 15 min and progress updates don't refresh
  it, so a task running longer than that can lose its final send.

## An ETA is a placeholder, never a draft of the answer

Claiming the ETA is only half the rule; its *content* is the other half.

- An ETA announces **that** work is happening and **when** it will
  finish — nothing else. If the ETA text you are about to send already
  states the conclusion, the decision, or the confirmation, do not send
  it.
- Settings changes, rule changes, confirmations — anything whose outcome
  fits in one message — gets **exactly one reply**: the result itself,
  with no ETA before it.
- When an ETA is genuinely needed, it names only the task and the time
  estimate. All substance goes into the final message, and the final
  message must not repeat the ETA's wording.

Origin: a worker asked to change a setting first sent an ETA that already
stated the new rule in full, then a final confirmation repeating it. The
user got the same answer twice and complained — an ETA that leaks the
answer is just a duplicate with extra steps.

## Reply latency

- **Fast path first**: deterministic questions (time, date, weekday,
  simple arithmetic, greetings, jokes, dice) are answered by the bridge
  itself from a local rules file (`scripts/fastpath.py`) — no agent wake,
  ~1 s. Everything else is queued for the agent.
- **Keyword templates**: for recurring structured requests, the bridge
  instantly replies with a fixed ETA + information checklist and flags the
  item (`template_hit`), so the agent never re-asks for information the
  user was already prompted for — and if the details are already in the
  message, the agent produces the deliverable directly.
- **One lane per account.** A shared worker queue means one person's long
  task delays everyone else's messages. Give each account its own hook /
  worker lane.
- **The wake payload also carries the recent conversation.** Every wake
  starts a *cold* worker; without history it cannot resolve "the one I
  just asked for" and will ask the user what they mean — the single most
  visible "memory loss" failure. Keep a rolling per-account transcript
  (`convo/<label>.jsonl`, appended by the bridge for incoming and by every
  send script for outgoing, last ~60 entries) and include the last ~10
  exchanges as `recent` in the wake payload. The lane prompt must order
  the worker to read `recent` first and resolve references from it.
- **The wake payload carries the full item** (text, kind, media files,
  flags) so the worker can compose and send as its first action instead of
  spending its first steps re-reading queue files. This took typical
  thoughtful replies from >60 s to ~10 s.
- Show the **typing indicator** while a slow reply is being composed.

## Ack policy (a pattern that works)

- Short messages: **no automatic ack at all** — just the answer.
- Long tasks only: one ETA in the form "收到消息，预计（具体时间）回复您"
  with a concrete time — never "马上 / 一会儿". And the ETA never
  contains the answer (see the ETA content rule above).
- The bridge itself acks the cases it can detect (very long texts,
  videos, keyword templates); the worker acks the rest via the claim path.

## Media handling

- Download and decrypt inbound images/videos at intake; extract a few
  video frames with ffmpeg so the agent can "see" the video.
- Media downloads from the CDN can stall mid-stream (IncompleteRead at
  ~60%, even on ~100 KB files): `scripts/media_dl.py` retries with
  urllib first, then falls back to curl with resume (`-C -`) and
  retries, verifying the byte count against Content-Length. Never queue
  an item with an empty media list as "received" — a truncated download
  is a failed download.
- When every download for an attachment fails, still queue the message,
  but mark it with an explicit **`media_failed`** flag listing the
  failed kinds — and suppress any instant text-only auto-reply for that
  item, which would bury the loss under a cheerful non-answer. The wake
  payload forwards the flag, and the lane prompt (see
  `references/lane-prompt.md`) obliges the worker to tell the sender, in
  the same reply as any answer to the text, that the attachment didn't
  arrive and to ask for a resend. Without the flag, a lost attachment is
  indistinguishable from a plain text message — which is exactly how
  senders' photos used to vanish without a word.
- Voice: prefer the ASR transcript in `voice_item.text`; keep
  `scripts/voice_transcribe.py` as the fallback.
- Keep a raw copy of voice/media messages for debugging (mode 600).

## Multi-account privacy

- One credentials file per account; the bridge discovers accounts from the
  `accounts/` directory and runs one poll thread each.
- **Treat every account as its own user.** A reply worker for account A
  must never read, use, or reveal account B's messages or information —
  not even that other accounts exist — and must never relay one account's
  message contents to another account unless that account's holder
  explicitly asks for a message to be passed on (then relay it verbatim,
  framed as a relay).

## Health & self-healing

Run a health check every ~15 min (template in `references/healthcheck.md`):

- Healthy = service active + `status.json` fresh (<3 min) + every account
  `token_expired == false` and `last_error` empty.
- If the host is a VM that gets replaced/reimaged, expect the systemd unit
  and pip packages to vanish. Keep a copy of the unit file next to the
  code and let the health check restore it, reinstall
  `pycryptodome qrcode pilk`, restart, and verify — silently. Report only
  token expiry (-14, needs a human to rescan) or a repair that failed.
- On every bridge start, scan the backlog first: count queued items per
  account, clear the wake-suppression state, and let queued items trigger
  processing before new ones. Derive the account set from the `accounts/`
  directory itself, never from a hardcoded list — a hand-maintained list
  silently misses the most recently added account.
- **Supervise each lane's polling, not just the process.** A lane's poll
  thread can die on an unhandled error while the service, the status
  file, and every other lane look perfectly healthy. The health check
  therefore also compares each account's last successful poll time
  against now (template step 7): a lane stale beyond ~10 minutes draws
  one restart per episode and a report if it stays stale — silence is
  the failure mode being designed out.
- **Sweep retention on the same cadence** (template step 8): sent-item
  archives 30 days, raw dumps and media 14 days (never media a pending
  item still references), logs rotated at ~5 MB with one `.old` kept,
  and a per-set cap on deletions per pass so an anomaly drains instead
  of detonating.

## Long content: send a file, never a burst

A document is not a chat message. Splitting a ~15 KB document into 9
rapid-fire text sends got 8 parts delivered — then part 9 failed with
`ret -2 "prepare failed"`, and even a single follow-up message failed
the same way. A burst of sends trips the platform's risk control /
prepare path, and once it trips, further attempts just dig the hole
deeper.

- Long content (documents, reports, anything beyond a few hundred
  characters) goes as a **file**: host it somewhere the person can open
  (your own static file host is ideal) and send ONE short message with
  the link — or hand the file over in the operator's main chat.
- Never split a document into numbered multi-part text messages.
- When a send starts returning `ret -2`, stop sending to that lane.
  Do not retry your way out; let it cool down. A fresh incoming message
  from the person also refreshes the send context.

## Silent-drop outages happen

Twice in one day, one account's sends returned `{"ret": 0}` with no
`message_id` for ~2 hours while other accounts worked and inbound was
fine. Rebinding/rescanning did not help; it recovered on its own. During
an outage: stop piling up sends, wait, and use "fresh incoming message →
reply returns a `message_id`" as the recovery test.
