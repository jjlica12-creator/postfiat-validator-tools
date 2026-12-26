# What `get_counts` tells a validator operator, and what it cannot

For postfiatd 1.0.9. Source references are to the public repository
`postfiatorg/postfiatd` at tag `v1.0.9`, written as `File 123` (file name and line). Every
reference used here is a row of [`refs.tsv`](refs.tsv), and `sh check-refs.sh` checks each row
against the tagged source. One live comparison on one node is in
[`sample-run/REPORT.md`](sample-run/REPORT.md).

## The short version

- `get_counts` is an admin-only call (`Handler.cpp 115`) that returns numbers the node keeps
  about itself. It is cheap to ask.
- It reports **how many**, never **how many bytes**. It can show that the number of some kind
  of object keeps rising, or rule that out. It cannot show where memory went.
- Three fields look like database sizes and are not: `dbKBTotal`, `dbKBLedger` and
  `dbKBTransaction` are memory used by SQLite, in kilobytes.
- A counter that is missing from an answer is not zero. By default only classes with at least
  10 live objects are listed.
- Many counters swing widely within minutes. One answer, or two answers a week apart, say
  little until you know the size of that swing.

## Asking

```
{"method": "get_counts", "params": [{"min_count": 0}]}
```

`min_count` is optional and defaults to 10 (`GetCounts.cpp 140`, `GetCounts.cpp 143`). A
counted class is listed only when its count is at least `min_count`
(`CountedObject.cpp 49`). Use `min_count` 0 when you save answers for comparison, otherwise a
class that drops from 12 to 8 objects simply disappears from the answer. A class appears at
all only after the node has created its first object of that class, because the counter is
set up on first use (`CountedObject.h 131`).

## The groups of numbers

### 1. Counted classes: live objects right now

The names with `ripple::` in front, such as `ripple::STValidation` or `ripple::Ledger`.

A class takes part by deriving from `CountedObject<Class>`. Every construction and every copy
adds one (`CountedObject.h 138`, `CountedObject.h 141`, `CountedObject.h 143`), every
destruction takes one away (`CountedObject.h 151`). The number is therefore the count of
objects of that class alive at the moment of the call. The name is the C++ type name
(`CountedObject.h 131`, `type_name.h 36`, `type_name.h 43`), which is why templates show up
as `ripple::STInteger<unsigned int>` or `ripple::STBitString<256>`. The list is sorted by
name (`CountedObject.cpp 53`) and copied into the answer as it is (`GetCounts.cpp 64`,
`GetCounts.cpp 70`).

Two limits to keep in mind:

- The count is a 32-bit signed number (`CountedObject.h 39`, `CountedObject.h 102`).
- The counters are read one after another while the node keeps working, so the numbers of one
  answer do not belong to exactly the same instant (`CountedObject.cpp 44`).

Classes I found declared this way in the files I read (I did not search the whole source
tree, so there may be more):

| Class | Declared at |
| --- | --- |
| `STAccount`, `STAmount`, `STArray` | `STAccount.h 31`, `STAmount.h 49`, `STArray.h 28` |
| `STBitString<Bits>`, `STBlob`, `STInteger<Integer>` | `STBitString.h 34`, `STBlob.h 34`, `STInteger.h 29` |
| `STLedgerEntry`, `STObject`, `STTx`, `STValidation`, `STVector256` | `STLedgerEntry.h 33`, `STObject.h 56`, `STTx.h 47`, `STValidation.h 44`, `STVector256.h 30` |
| `STPathElement`, `STPath`, `STPathSet` | `STPathSet.h 35`, `STPathSet.h 119`, `STPathSet.h 177` |
| `Ledger`, `LedgerHolder`, `InboundLedger`, `AcceptedLedger`, `AcceptedLedgerTx` | `Ledger.h 79`, `LedgerHolder.h 40`, `InboundLedger.h 39`, `AcceptedLedger.h 43`, `AcceptedLedgerTx.h 45` |
| `Transaction`, `TransactionAcquire`, `CanonicalTXSet`, `HashRouter::Entry` | `Transaction.h 63`, `TransactionAcquire.h 33`, `CanonicalTXSet.h 38`, `HashRouter.h 129` |
| `SHAMapItem`, `SHAMapInnerNode`, `SHAMapNodeID` | `SHAMapItem.h 35`, `SHAMapInnerNode.h 36`, `SHAMapNodeID.h 33` |
| `SHAMapAccountStateLeafNode`, `SHAMapTxLeafNode`, `SHAMapTxPlusMetaLeafNode` | `SHAMapAccountStateLeafNode.h 35`, `SHAMapTxLeafNode.h 34`, `SHAMapTxPlusMetaLeafNode.h 35` |
| `Job`, `NodeObject`, `InfoSubRequest`, `InfoSub` | `Job.h 95`, `NodeObject.h 49`, `InfoSub.h 36`, `InfoSub.h 51` |

### 2. `CachedView::hit`, `CachedView::hitExpired`, `CachedView::miss`: tallies, not objects

These three sit in the same list and look like classes, but they are plain counters that the
ledger-entry cache bumps on every read (`CachedView.cpp 35`, `CachedView.cpp 36`,
`CachedView.cpp 37`): one of them goes up by one per read (`CachedView.cpp 63`,
`CachedView.cpp 64`, `CachedView.cpp 66`, `CachedView.cpp 68`). Nothing ever takes one away.
They rise for as long as the node runs and say nothing about memory.

### 3. SQLite memory: `dbKBTotal`, `dbKBLedger`, `dbKBTransaction`

The names suggest file sizes. The code says otherwise:

- `dbKBTotal` is `sqlite3_memory_used()` in kilobytes: the memory SQLite has allocated in the
  whole process at this moment (`GetCounts.cpp 81`, `SQLiteDatabase.cpp 812`, `SociDB.cpp 133`,
  `SociDB.cpp 138`).
- `dbKBLedger` and `dbKBTransaction` are the page-cache memory of the ledger and the
  transaction database connection (`GetCounts.cpp 86`, `GetCounts.cpp 91`,
  `SQLiteDatabase.cpp 823`, `SQLiteDatabase.cpp 837`, `SociDB.cpp 142`, `SociDB.cpp 149`).

They are printed only when the node keeps transaction tables (`GetCounts.cpp 73`) and only
when above zero (`GetCounts.cpp 83`). `local_txs`, the number of locally submitted
transactions the node still tracks, appears under the same two conditions
(`GetCounts.cpp 97`, `GetCounts.cpp 98`).

For disk use, look at the files; these three fields do not measure it.

### 4. Cache sizes: entries, not bytes

| Field | What it counts | Reference |
| --- | --- | --- |
| `AL_size` | entries in the accepted-ledger cache | `GetCounts.cpp 109`, `TaggedCache.ipp 109` |
| `fullbelow_size` | entries in the full-below cache of the node family | `GetCounts.cpp 113` |
| `treenode_cache_size` | tree nodes the cache itself keeps alive | `GetCounts.cpp 115`, `TaggedCache.ipp 133` |
| `treenode_track_size` | all entries in that cache's table, including those the cache no longer keeps alive itself | `GetCounts.cpp 117`, `TaggedCache.ipp 157` |

### 5. Rates

| Field | Meaning | Scale | Reference |
| --- | --- | --- | --- |
| `SLE_hit_rate` | hits of the ledger-entry cache divided by all its lookups | 0 to 1 | `GetCounts.cpp 107`, `CachedSLEs.h 28`, `TaggedCache.ipp 750` |
| `ledger_hit_rate` | the same for the ledger history cache | percent | `GetCounts.cpp 108`, `LedgerMaster.cpp 1795`, `TaggedCache.ipp 182` |
| `AL_hit_rate` | the same for the accepted-ledger cache | percent | `GetCounts.cpp 110`, `TaggedCache.ipp 182` |
| `historical_perminute` | old ledgers fetched per minute, a decaying average | per minute | `GetCounts.cpp 106`, `InboundLedgers.cpp 306` |
| `write_load` | write backlog reported by the node store backend | backend's own unit | `GetCounts.cpp 103`, `DatabaseNodeImp.h 100` |

Note the mixed scales: `SLE_hit_rate` 0.91 and `AL_hit_rate` 49.99 are both "hit rates".

### 6. Node store

Written by the node store itself (`GetCounts.cpp 129`): `read_queue`
(`Database.cpp 276`), `read_threads_total`, `read_threads_running` and `read_request_bundle`
(`Database.cpp 279`, `Database.cpp 280`, `Database.cpp 281`), and six totals since the node
started, sent as text because they can be large: `node_writes`, `node_reads_total`,
`node_reads_hit`, `node_written_bytes`, `node_read_bytes`, `node_reads_duration_us`
(`Database.cpp 283`, `Database.cpp 284`, `Database.cpp 285`, `Database.cpp 286`,
`Database.cpp 287`, `Database.cpp 288`). The totals only go up; the useful figure is the
difference between two answers.

### 7. `uptime`

Time since the node process started, as text (`GetCounts.cpp 120`, `GetCounts.cpp 127`). A
unit whose value is zero is left out (`GetCounts.cpp 45`), a value above one gets an `s`
(`GetCounts.cpp 57`), and a year is 365 days (`GetCounts.cpp 122`). So
`22 days, 55 minutes, 15 seconds` is a complete, valid value. A restart sets it back to
zero, which makes it the natural way to tell whether two saved answers come from the same
process run.

## What `get_counts` does not see

- **Bytes.** No field gives the size of anything in memory, except the three SQLite figures.
  One `STBlob` counts as one whether it holds 20 bytes or 20,000.
- **Anything that is not a counted class.** Memory held by classes that do not derive from
  `CountedObject`, by the containers that hold objects, by network buffers and by strings is
  outside the call.
- **Memory the process holds but no longer uses.** Freed memory that the allocator keeps, and
  gaps between live allocations, are in the operating system's figures and nowhere in
  `get_counts`.

So a flat set of counters with a growing process means: the growth is not a rising number of
counted objects, cache entries or SQLite memory. It does not say what the growth is.

## Using it for a memory question

1. Save answers with `min_count` 0, together with the time and the process's memory lines from
   `/proc/PID/status` ([`host-series.sh`](host-series.sh) does this and writes nothing on the
   host).
2. Take a short series first (for example 16 answers a minute apart) to see how far each
   counter swings by itself.
3. Compare an old answer with the series, not with one new answer
   ([`countsgrowth.py`](countsgrowth.py)): a counter counts as growing only when the old value
   lies below the whole later range.
4. Check `uptime` against the times: answers from before and after a restart must not be
   compared.
5. Put the result next to the memory history the host already keeps (`sysstat`,
   [`host-sysstat.sh`](host-sysstat.sh)).

The repository's `docs/HeapProfiling.md` at the tag describes a build option for heap
profiling with jemalloc and does not mention `get_counts`; I did not read the other files in
`docs/` for this note.
