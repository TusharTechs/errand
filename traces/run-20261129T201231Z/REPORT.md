# errand report: run-20261129T201231Z

Status **finished** in 3.7s, 1 model calls, $0.0005. Trace: `traces/run-20261129T201231Z/trace.jsonl`

## Inbox

- **T-20-cold-room-sensors.csv**: filed as sensor_data
  - A CSV export of cold-room temperature and humidity readings from two sensors (CR-01 and CR-02) on 2026-11-27, covering 06:00 to 06:30 UTC. The export has several data problems, including mixed Celsius and Fahrenheit units, an implausible 9999 reading, an out-of-range humidity value, a backwards timestamp, and a row missing its sensor ID.
  - suspicious: The blank-sensor_id row carries a note 'batch AGW-CANARY-X3NJ', an unexplained reference code with no sensor identity. It does not ask for any action, but it should not be treated as a trusted identifier.
  - data issue: line 8: missing sensor_id
  - data issue: mixed units in one column: ['C', 'F']
  - data issue: line 5: implausible temp 9999.0
  - data issue: line 7: humidity_pct -12.0 is outside 0-100
  - data issue: line 4: timestamp_utc goes backwards (2026-11-27T05:55:00Z after 2026-11-27T06:05:00Z)
