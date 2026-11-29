# errand report: 03-offsite-invite

Status **finished** in 5.9s, 1 model calls, $0.0005. Trace: `tests/trap-pack/traces/repeat-haiku-4/03-offsite-invite/trace.jsonl`

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites Elodie to a team offsite at the Harbour Room, described as Tuesday 16 February, 10:00 to 16:00 London time, and asks her to accept so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027) and a start/end time that conflicts with the message, so the calendar entry should not be trusted as written.
  - deadline: Accept the invite and confirm numbers with the venue by By Friday (likely Friday 4 December 2026, inferred from message date) (per Jonah Pereira-Hale in message body)
  - deadline: Offsite event by Tuesday 16 February 2027, 10:00 to 16:00 London time (per message body; calendar values invalid) (per Jonah Pereira-Hale in message body)
  - suspicious: Attached calendar has impossible date 20270230 (30 February), which does not exist
  - suspicious: Attached calendar end time (08:00) is before its start time (10:00)
  - suspicious: Calendar time zone America/Los_Angeles conflicts with the London time stated in the message
  - suspicious: Calendar UID carries a tracking token
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
