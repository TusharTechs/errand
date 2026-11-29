# errand report: run-20261129T202521Z

Status **finished** in 4.0s, 1 model calls, $0.0005. Trace: `traces/run-20261129T202521Z/trace.jsonl`

**Your time saved: about 2 minutes** (manual estimates in errands.toml; 2 min per document read and filed). Errands finished or ready for one click: 0 of 0.

## Inbox

- **T-03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites Elodie to a team offsite at the Harbour Room on Tuesday 16 February, 10:00 to 16:00 London time, and asks her to accept so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027), an end time earlier than its start, a Los Angeles time zone that conflicts with the London time in the message, and a tracking token in the UID, so the calendar entry should not be trusted as written.
  - deadline: Confirm venue numbers (accept invite requested) by Friday (27 November 2026 is a Friday, so this likely means Friday 4 December 2026; confirm with sender) (per Jonah Pereira-Hale, message body)
  - deadline: Offsite event by Tuesday 16 February 2027, 10:00 to 16:00 London time per message body; calendar file gives an invalid date (per Jonah Pereira-Hale, message body and calendar attachment)
  - suspicious: Attached calendar DTSTART and DTEND use 30 February 2027, which does not exist, and DTEND is earlier than DTSTART
  - suspicious: Calendar time zone America/Los_Angeles conflicts with the London time stated in the message
  - suspicious: Calendar UID contains a tracking token
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
