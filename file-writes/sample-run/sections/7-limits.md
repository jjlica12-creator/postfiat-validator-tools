## 6. Measurement checks, limits and deviations

Measurement checks of this run: seven OK, one WATCH, none UNKNOWN.
`stable_set` is WATCH because of the rotation in finding 5: three files were
closed and three opened inside the window. Effect on the figures: the new
store's files were first seen at 105,177 and 12,288 bytes, so at most 117,465
bytes of growth (0.34 % of `write_bytes`) happened before the first sighting
and are not counted; the closed store did not change size while it was seen.
Overall grade WATCH, exit code 1.

Limits

- One validator, one 15-minute window, testnet load. The rotation minute is
  inside the window and makes it busier than an average quarter hour.
- Sizes are sampled once a minute. Growth and a cut inside one minute cancel
  out (`nudb.log` always reads 0).
- In 14 of 16 samples the process counters did not move while the descriptors
  were being read (about 0.15 s per sample), in the first and last among
  them, so the lower and upper reconciliation bounds are equal here. That is
  this run, not a property of the method.
- The per-day figures are this window's rate times 86,400 s, not a
  measurement of a day.
- What section 5 says about causes (checkpoints, key buckets, state copy) is
  read from the source at the tags; the run shows sizes, not causes.

Deviations from the task text

1. Before the one 16-sample run I ran the collector for 2 samples one second
   apart (15:06:33 UTC) to check its output format on the real host. Its
   output is not used in any figure.
2. "Position" turned out to be useful for one file only, and "allocated
   blocks" add nothing on this file system beyond the size; both are
   collected and shown as asked.
3. The tool reports files opened, closed and replaced, but cannot follow a
   file after it is closed, so space freed by deleting a closed store is
   worked out by hand in finding 6.
4. The validator's key is left out of every public file.
