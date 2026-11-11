# Paired94 immutable backups

This helper preserves the root-authorized pair at
`/marimo/goal096-paired94-v1`, process 45641, service 44644. It changes neither
inference nor its inputs. The producer uses only the standard library and the
existing marimo download component; it imports no model, training or GPU code.

`PINS.json` binds the exact input manifest, serving controls, launch/service
receipts, frozen questions/metadata, evaluator and aliases. Each arm manifest
must reproduce its run ID and common identity; journal records must match that
identity, CACHE8/SEM36 and the exact frozen question context. Process PID,
start ticks, group and argv must still match when present. A legitimately
exited process can be backed up; a reused PID is rejected.

While inference runs, only metadata and inference artifacts are selected.
Journals are copied through their last complete newline without changing the
live file. Appended rows are permitted; changed/truncated prefixes are rejected.
References, scored metrics, submissions and reports are never opened until
both 94-case inference stamps match the captured canonical/journal hashes and the
evaluator's actual-request-control receipt says `matched:true`.

This is a recovery and integrity helper. It trusts that evaluator control receipt
rather than recalculating prompt equivalence or source answers. The separate
paired evaluator/analyzer owns those checks. A terminal snapshot verifies both
metrics/manifests and their payload hashes against the successful paired report.
An optional `paired-breakdown.json` is included if already present; a later
manual `--once` can capture a breakdown generated after the watcher stopped.

Every snapshot uses a fresh UUID directory. Reads reject symlinks and nonregular
files. Limits are 64 MiB per file, 128 MiB uncompressed inventory and 32 MiB compressed
archive. Archives use an exact member allowlist and are independently verified
before fresh local extraction. Prior snapshots and the live run remain intact.

## Root-owned mirroring

Inherit `MARIMO_URL` and `MARIMO_TOKEN` through the environment. Neither is
written into helper code, receipts or command arguments. The mirror uses the
existing pinned same-origin URL policy and downloader, with redirects disabled.
Raw executor output, stderr and exception text are never persisted.

```bash
.venv/bin/python -B research/goal096/finetuning/pair_backup/watch.py \
  --pins research/goal096/finetuning/pair_backup/PINS.json \
  --pins-sha256 accec90e5ab7bbeaed35687cd207795ba0e1746517f9b8b9c7b7001faaab5bac \
  --snapshot-script research/goal096/finetuning/pair_backup/snapshot-pair.py \
  --snapshot-script-sha256 6361427fa47b93307fd1aa1f92672943674e443c481e71f4a0324f029c6636f0 \
  --evidence-root research/goal096/runs/v48/paired-backups \
  --interval 90
```

Add `--once` for a single capture/download/verification. Add `--session` only
when targeting an explicit notebook session. The self-contained producer can
also be sent directly through the marimo-pair executor by root, then downloaded
with the same pinned transport.

The watcher prints only status, completed counts and failure count. It stops on
a verified terminal archive, an exited incomplete pair, or three consecutive
capture/transport failures. Concurrent file transitions can cause a conservative
retry; `WATCH_STATE.json` records the latest verified snapshot and error type.
Its polling delay is 90 seconds by default; root launches it asynchronously.

Each local UUID directory contains the archive, receipt, download pins, extracted
files and verification result. `verify.py` can independently recheck an archive
against externally pinned `PINS.json`, using a new extraction destination.

## Verification

Focused CPU tests cover the preterminal reference gate, complete-line prefixes,
foreign/changed/labeled journal rejection, inference-stamp hashes, terminal
metrics binding, immutable snapshots, archive tampering, links/traversal,
same-origin transport framing, input pins and live process identity. Tests use
fictional questions and synthetic outputs; no model, GPU or network call occurs.
The producer is compiled with top-level-await support and its embedded core is
checked byte-for-byte against `core.py`. Root performs actual notebook calls.
