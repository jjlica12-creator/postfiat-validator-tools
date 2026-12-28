## 7. Limits and deviations, stated plainly

1. Claude Code (an AI coding agent) wrote the note, the scripts and this
   report and ran the commands, under the node operator's direction.
2. Before the 15-minute run, the collector was run once on the host for two
   samples two seconds apart (17:00:16 UTC) to check its output format. That
   output is not used here. So the files were read 18 times, not 16.
3. Not every thread could be tied to a source line. The three gRPC library
   names are mapped to gRPC v1.50.1, the version the build recipe pins; the
   version inside the running binary was not checked. Three threads named
   `postfiatd`, the second `io svc #0` and the extra `SHAMapStore` threads are
   unnamed threads; the note gives candidates and says what is not established.
4. Kernel references are to upstream Linux v7.0; the host runs a distribution
   build (7.0.0-1018-aws). glibc 2.39 is the version found in this container on
   2026-12-26 for another tool; it was not looked up again.
5. The reconciliation tolerances are this note's own (NOTE.md section 4).
6. Samples are a minute apart. A thread that lived for less than that is not
   in the tables; its CPU time is inside the 14 unattributed ticks.
7. One 15-minute window on one two-CPU testnet validator at an ordinary time.
   It says nothing about startup, catch-up, online-delete rotation or load
   spikes.
8. Test history: the first self-test run had 5 failed checks out of 301, all
   wrong expected values typed by the author (a skew not carried into three
   cases, a miscounted line total); one of four checks added later also had a
   wrong expected value. The first error-injection run killed 109 of 111: one
   survivor showed an untested case (a check was added), the other a line with
   no effect (removed, with its mutant). Three more pieces of code with
   no effect were found while writing the list and removed or simplified.
9. The request for this work said no operator-facing explanation of these
   names is known. A search of the `.md`, `.txt` and `.cfg` files at tag
   v1.0.9 for the names found none.
