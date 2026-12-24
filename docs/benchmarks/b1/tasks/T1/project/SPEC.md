# Duration parser

Implement `parse_duration(text: str) -> int` in `durations.py`. It returns the total number of seconds.

- R1. The input is made of components `<integer><unit>` with units `h` (hours), `m` (minutes) and `s` (seconds); one
  or more components are allowed (e.g. `"1h"`, `"30m"`, `"45s"`, `"1h30m"`, `"2h5s"`, `"1h30m15s"`).
- R2. Units are case-insensitive (`"1H30M"` is valid).
- R3. Whitespace is allowed at the start and end, between components, and between a number and its unit
  (`"  1h 30m "`, `"1 h 30 m"`).
- R4. Invalid input raises `ValueError`: empty or blank text, an unknown unit (`"5d"`), a unit without a number
  (`"h"`), a non-integer number (`"1.5h"`), a negative number (`"-5m"`), or any other text.
- R5. Each unit may appear at most once (`"1h2h"` raises `ValueError`).
- R6. Components must appear in the order hours, minutes, seconds (`"30m1h"` raises `ValueError`).
