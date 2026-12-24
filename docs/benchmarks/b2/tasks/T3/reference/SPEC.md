# SPEC: T3 - JSON Sanitizer
Requirements:
- R1: Sanitize nested JSON dicts to maximum depth 5.
- R2: Strip forbidden keys (__proto__, constructor, prototype) at any depth.
