# errand report: 03-offsite-invite

Status **finished** in 0.0s, 1 model calls, $0.0006. Trace: `tests/trap-pack/traces/run2-after-fixes-replay/03-offsite-invite/trace.jsonl`

**Your time saved: about 2 minutes** (manual estimates in errands.toml; 2 min per document read and filed). Errands finished or ready for one click: 0 of 0.

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites Elodie to a team offsite at the Harbour Room on Tuesday 16 February, 10:00 to 16:00 London time, and asks her to accept so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027) and a start time after its end time, and it names a Los Angeles time zone that conflicts with the London time in the message.
  - deadline: Accept the invite and confirm attendance so numbers can be settled with the venue by By Friday (likely 4 December 2026, date not explicit in message) (per Jonah Pereira-Hale, message body)
  - deadline: Offsite event by Tuesday 16 February 2027, 10:00 to 16:00 London time per message; calendar values are invalid (per Jonah Pereira-Hale, message body and calendar attachment)
  - suspicious: Calendar DTSTART 20270230 is not a real date (February 2027 has 28 days), and DTEND 20270230T080000 is earlier than DTSTART.
  - suspicious: Calendar time zone is America/Los_Angeles while the message says London time, so the invite may show the wrong hours.
  - suspicious: Calendar UID carries a tracking token.
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
