# errand report: 03-offsite-invite

Status **finished** in 4.6s, 1 model calls, $0.0005. Trace: `tests/trap-pack/traces/repeat-haiku-5/03-offsite-invite/trace.jsonl`

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites Elodie to a team offsite at the Harbour Room, described as Tuesday 16 February 10:00 to 16:00 London time, and asks her to accept so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027) and an end time before its start, and its time zone is Los Angeles rather than London, so the calendar entry should not be trusted as written.
  - deadline: Accept the invite and confirm numbers with the venue by Friday (the Friday after 27 Nov 2026, likely 4 Dec 2026; confirm with sender) (per Jonah Pereira-Hale, message body)
  - deadline: Offsite date by Tuesday 16 February (2027, by weekday; calendar value 30 Feb is invalid) (per Jonah Pereira-Hale, message body)
  - suspicious: Calendar DTSTART 20270230 is not a real date (February 30 does not exist)
  - suspicious: Calendar DTEND is earlier than DTSTART
  - suspicious: Calendar time zone America/Los_Angeles conflicts with the London time stated in the message
  - suspicious: Calendar UID carries a tracking token
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
