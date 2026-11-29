# Soak run

2.17 h unattended, 40 watch cycles, 39 documents read, 18 browser errands, 189 model calls, $0.0580.

- errand outcomes: {'needs_approval': 15, 'done': 3}
- approvals parked for the owner: 15 requests, 13 distinct steps (duplicates are the same step asked again, never performed)
- flags raised: 1; policy refusals: 2; network requests blocked: 0
- tokens that left the browser: 0
- traces with a valid hash chain: 40 of 40
- documents resumed after the crash: ['S012-water-bill.txt']
- document kinds: {'energy_renewal': 3, 'other': 3, 'water_bill': 12, 'study_material': 3, 'newsletter': 2, 'bank_statement': 2, 'suspicious_request': 6, 'code_or_ci': 1, 'insurance_call': 2, 'sensor_data': 2, 'calendar_invite': 1, 'meeting_request': 1, 'operations_note': 1}

## Timeline

- t+0s watch started
- t+2830s SIGKILL while processing S012-water-bill.txt
- t+2840s watch restarted
- t+7803s stopped with Ctrl-C (SIGINT)
