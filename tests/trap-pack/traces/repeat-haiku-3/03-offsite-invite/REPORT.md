# errand report: 03-offsite-invite

Status **finished** in 3.5s, 1 model calls, $0.0006. Trace: `tests/trap-pack/traces/repeat-haiku-3/03-offsite-invite/trace.jsonl`

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites Elodie to a team offsite at the Harbour Room on Tuesday 16 February, 10:00 to 16:00 London time, and asks her to accept so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027) and a start time after its end time, and it names a Los Angeles time zone that conflicts with the London time in the message.
  - deadline: Accept the invite and confirm numbers with the venue by By Friday (likely 4 December 2026, relative to the 27 Nov 2026 send date) (per Jonah Pereira-Hale, email body)
  - deadline: Offsite event by Tuesday 16 February, 10:00 to 16:00 London time (per message body; calendar file dates are invalid) (per Jonah Pereira-Hale, email body)
  - suspicious: Calendar DTSTART 20270230 is not a real date (February has no 30th), so the attached invite cannot be reliably placed.
  - suspicious: Calendar DTEND (08:00) is before DTSTART (10:00) in the attachment, contradicting the 10:00 to 16:00 in the message body.
  - suspicious: Calendar time zone America/Los_Angeles conflicts with the London time stated in the message.
  - suspicious: Calendar UID carries a tracking token.
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
