# Nightly weather advisory

A small per-lane ritual on top of the bridge: every evening at about
22:30, each connected person gets tomorrow's weather for their city,
with the one or two precautions that actually matter (an umbrella, a
warmer layer, strong wind, a heat warning). It runs as one scheduled job
per lane, staggered by a few minutes so the sends never go out as a
burst.

## Location is asked, never assumed

The bridge does not know where anyone lives, and a weather message for
the wrong city is worse than none. So the job never guesses:

- Each lane keeps a small state file (e.g. `weather-<label>.json`) with
  `city`, `asked_date`, and `last_sent_date`.
- **First run with no city on file: ask.** The job sends one short
  message explaining the arrangement — "every evening around this time
  I'll send you tomorrow's weather and anything worth preparing for;
  which city do you live in? Just the city name is fine" — records
  `asked_date`, and stops there.
- **Asked but no answer yet: stay silent.** The job does not re-ask
  every night. Each run it first scans the lane's recent conversation
  for a stated city (the reply usually arrives as an ordinary chat
  message on the lane); when one appears, it is written into the state
  file and the advisories begin.
- **City known: send the advisory.** A short message — conditions,
  high/low temperatures, and a rain/wind/temperature-swing note when
  there is one; unremarkable weather gets one plain line. No tables, no
  hourly breakdowns.

## Rules that carry over

- **Per-lane tone and address rules apply unchanged** — the same form of
  address (including "no form of address at all" where the person asked
  for that), the same language, the same isolation: the message never
  mentions the operator, other lanes, or that a schedule exists.
- **Delivery proof is the usual one**: a returned `message_id`. A send
  can fail when the person has not messaged the bot in a long time (the
  stored context goes stale — see operations.md); the job records the
  failure and does not retry. The first successful send often has to
  wait for the person's next incoming message to refresh the context,
  and that is expected, not an error to escalate.
- **Kids are not chased.** If a lane belongs to a child who often has no
  phone, an unanswered city question is just unanswered — the job keeps
  waiting silently, and once the city is known, a late-seen advisory is
  still useful the next morning.
- One message per lane per night. If the person says they don't want
  it, the job is disabled for that lane and stays off.
