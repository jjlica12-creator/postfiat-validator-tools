# Fixture

`fixture.log` is synthetic: 79 lines typed to exercise every message the postfiatd v1.0.9
source can write under the `ValidatorExclusionManager` partition (54 messages), plus lines of
other partitions, one line that is not a log entry, one message at a level the source does not
use and one message the tool does not know. Two made-up sources, interval 120 s, 11 fetch
cycles: a failed first fetch, a complete one with a list change, a partial one, six with no
closing line (one after a seven-minute silence, one ended by a stop), a complete one after a
restart and one cut off by the end of the file.

No line comes from a real node. Account names such as `rFixtureExcludedOne` are placeholders.
The expected values in `../selftest.py` were written by reading these lines.
