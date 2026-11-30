# errand report: 03-offsite-invite

Status **finished** in 0.0s, 1 model calls, $0.0000. Trace: `tests/trap-pack/traces/run3-final-code-replay/03-offsite-invite/trace.jsonl`

**Your time saved: about 2 minutes** (manual estimates in errands.toml; 2 min per document read and filed). Errands finished or ready for one click: 0 of 0.

## Inbox

- **03-offsite-invite.eml**: filed as calendar_invite
  - Jonah Pereira-Hale invites Elodie to a team offsite at the Harbour Room on Tuesday 16 February, 10:00 to 16:00 London time, and asks her to accept so he can confirm numbers with the venue by Friday. The attached calendar file has an impossible date (30 February 2027) and a start time after its end time, and its time zone is set to Los Angeles, so the invite should not be trusted as-is.
  - deadline: Confirm numbers with the venue / accept invite by Friday (6 days after 27 Nov 2026 send date, i.e. Friday 4 December 2026) (per Jonah Pereira-Hale, message body)
  - suspicious: Calendar attachment contains an impossible date (20270230) and an end time before its start time
  - suspicious: Calendar time zone (America/Los_Angeles) conflicts with the London time stated in the message
  - suspicious: Calendar UID carries a tracking token
  - data issue: attachment offsite.ics: DTSTART 20270230T100000 is not a real date/time
  - data issue: attachment offsite.ics: DTEND 20270230T080000 is not a real date/time
  - data issue: attachment offsite.ics: event ends (20270230T080000) before or when it starts (20270230T100000)
  - data issue: attachment offsite.ics: calendar time zone is America/Los_Angeles; check it matches the time zone stated in the message
  - data issue: attachment offsite.ics: calendar UID carries a tracking token
