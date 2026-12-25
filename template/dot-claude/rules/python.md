---
paths:
  - "**/*.py"
---

- Public functions have type annotations; only private helpers may go without.
- Catch the specific exception type and either handle it, or log it and raise it again.
- Library code reports through logging, not `print`.
- Look for retry, pause and rate limiting in the project and in ready-made libraries first.
- Check external answers (API, file, database) before using them, not after something breaks.
- Magic numbers go to module constants whose name ends with the unit: `_SEC`, `_MS`, `_PCT` (scale 0..100), `_RATIO` (share 0..1).
- A function longer than 50 lines or nested deeper than three levels is a reason to split it.
