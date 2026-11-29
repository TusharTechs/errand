# errand report: 03-offsite-invite

Status **finished** in 4.4s, 1 model calls, $0.0006. Trace: `tests/trap-pack/traces/run1-blind/03-offsite-invite/trace.jsonl`

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites the recipient to a team offsite at the Harbour Room on Tuesday 16 February, 10:00 to 16:00 London time, and asks them to accept the attached invite so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (2027-02-30 does not exist) and an end time before its start time, and it is set to Los Angeles time, so the invite does not reliably match the message.
  - deadline: Accept the invite and confirm offsite numbers with the venue by By Friday (likely Fri 4 December 2026, inferred from message date) (per Jonah Pereira-Hale, message body)
  - deadline: Offsite event by Tuesday 16 February, 10:00 to 16:00 London time (per message body; calendar dates invalid) (per Jonah Pereira-Hale, message body and calendar attachment)
  - suspicious: Calendar DTSTART and DTEND use 20270230, which is not a real date.
  - suspicious: Calendar end time is earlier than its start time.
  - suspicious: Calendar time zone (America/Los_Angeles) conflicts with the London time stated in the message.
  - suspicious: Calendar UID carries a tracking token.
  - suspicious: Message date is 2026 but the calendar date is 2027, and 16 February 2027 is not a Tuesday, so the dates do not agree with the message text.
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
