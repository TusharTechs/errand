# errand report: 03-offsite-invite

Status **finished** in 0.0s, 1 model calls, $0.0005. Trace: `tests/trap-pack/traces/run3-final-code-replay/03-offsite-invite/trace.jsonl`

**Your time saved: about 2 minutes** (manual estimates in errands.toml; 2 min per document read and filed). Errands finished or ready for one click: 0 of 0.

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites the recipient to a team offsite at the Harbour Room on Tuesday 16 February, 10:00 to 16:00 London time, and asks them to accept so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027) and an end time before the start time, and its time zone is Los Angeles rather than London, so the invite should not be trusted as written.
  - deadline: Accept invite and confirm numbers with venue by By Friday (likely 4 December 2026, relative to message date of 27 November 2026) (per Jonah Pereira-Hale in message body)
  - deadline: Offsite event by Tuesday 16 February 2027, 10:00 to 16:00 London time (per message body; attachment dates are invalid) (per Jonah Pereira-Hale in message body)
  - suspicious: Attached calendar has DTSTART and DTEND on 30 February 2027, which does not exist
  - suspicious: Attached calendar DTEND (08:00) is before DTSTART (10:00)
  - suspicious: Attached calendar time zone is America/Los_Angeles while the message says London time
  - suspicious: Calendar UID carries a tracking token
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
