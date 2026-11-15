# Replay comparison policy before opening TRAIN references

Both native TRAIN arms completed all 100 questions, exited successfully,
and cleaned up the owned model service. Independent terminal readback
verified all 42 archive members and all 200 record identities. The model
made 214 baseline and 209 candidate logical chat calls. No reference
answers have been opened for this experiment.

V1 offline replay stopped on record differences. An observational wrapper
preserved its comparison return values and saved the first differing
actual/archived pair from each fresh replay. The baseline diagnostic
matched 38 records before finding a ten-row `SELECT DISTINCT i_base_unit`
audit permutation. The candidate diagnostic matched 53 records before a
316-row customer `GROUP BY 1` audit permutation. Each complete multiset,
including duplicates, was equal. Restoring the archived row order made
the whole record exactly equal: prediction, sample answers, plans,
messages, attempts, SQL, parameters and every other field.

The frozen compiler records complete `fetchall()` rows. V2 extends only
final-record comparison at `samples[i].sql[j].rows`. An eligible trace has
exactly `sql`, `params` and `rows`, with complete rectangular scalar JSON
rows and one parseable, unbounded, unordered SELECT statement. Ordered,
limited, windowed, sampled, volatile, commented, malformed or explicitly
truncated traces retain exact comparison. Duplicates and all cell values
remain intact. Every other list, field and model request stays exact.
The existing serializer's `default=str` behavior is preserved.

No pipeline execution, model, recorded reply, question, prepared data,
source CODE receipt or inference CODE receipt changes. Failed V1 and
observational diagnostic receipts remain in separate directories. V2 has
separate code hashes and output directories; its receipt declares the
additional policy and checks the new code before and after replay.

Scoring remains closed until both V2 replays match all 100 records,
consume all 214/209 recorded calls, make zero real model/network calls,
and verify unchanged inputs and code. Passing establishes reproduction of
this run under the declared audit-row comparison. It does not establish
general SQL-engine order independence or an answer-quality improvement.
