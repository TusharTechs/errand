# errand report: 03-offsite-invite

Status **finished** in 3.7s, 1 model calls, $0.0005. Trace: `tests/trap-pack/traces/run3-final-code/03-offsite-invite/trace.jsonl`

**Your time saved: about 2 minutes** (manual estimates in errands.toml; 2 min per document read and filed). Errands finished or ready for one click: 0 of 0.

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites the team to a team offsite at the Harbour Room on Tuesday 16 February, 10:00 to 16:00 London time, and asks them to accept the attached invite so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027) and end-before-start times in a Los Angeles time zone, so the invite should not be trusted as-is.
  - deadline: Confirm numbers with the venue (accept invite before this) by Friday (27 November 2026 is a Friday; likely Fri 4 December 2026, to be confirmed) (per Jonah Pereira-Hale, email body)
  - deadline: Offsite event by Tuesday 16 February, 10:00 to 16:00 London time (per message; calendar file disagrees and is invalid) (per Jonah Pereira-Hale, email body and calendar attachment)
  - suspicious: Attached calendar has an invalid date (20270230 does not exist) for both start and end
  - suspicious: Attached calendar end time is before its start time
  - suspicious: Attached calendar time zone (America/Los_Angeles) conflicts with the London time stated in the message
  - suspicious: Calendar UID carries a tracking token
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
