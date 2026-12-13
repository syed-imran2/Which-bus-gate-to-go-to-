# Team submission · Will Mira catch her bus?

**Team** Syed Imran R   **Members** 1. Syed Imran R

## How to reproduce the result

- **Language and setup:** Python 3.9 or later (developed on 3.13.1). Standard library only. No install step, no account, no model, no network, no cost.
- **One command that accepts any data folder** (the folder must contain `staff`, `aliases`, `mail`, `dispatch`, `notes` and `questions` as `.jsonl` files):

  ```
  python solve.py <data-folder> -o answers.jsonl
  ```

  `-o` writes clean UTF-8, which matters on Windows PowerShell where `>` adds a byte-order mark. Without `-o` the answers go to stdout.
- **Included outputs and checker results:**

  ```
  python solve.py data/1000/shuttle  -o pilot.jsonl     ->  python check.py shuttle 1000  pilot.jsonl    PASS 20.00/20
  python solve.py data/10000/shuttle -o rollout.jsonl   ->  python check.py shuttle 10000 rollout.jsonl  PASS 20.00/20
  ```
- **Other files:** `live.py` (incremental engine with dependency-tracked cache and idempotent events), `baseline.py` (naive full scan), `test_live.py` (duplicate-event and random-update tests), `test_duplicates.py` (repeated rows in the input files), `bench.py` (time and peak memory), `demo.py` (terminal demo: `python demo.py`).

## One decision in plain English

**Question** `xea9e1cec7cb9`, from `mira.sen@tamarind.example` at 08:52 on 14 Dec 2026 (small company): "I'm at Gate 4. Where should I go?"

**Answer:** route R017, **no gate yet**. Chief says "We're still checking your gate. Please ask the transport desk."

**Why:** the approved sheet (`xbc3fdffec541`, revision 5, posted 08:52) says Gate 7. But no confirmed marshal record is valid at 08:52, so the two required records cannot agree.

**One record I rejected:** marshal `xd05aec2f7ba4` (revision 4, Gate 4). It is confirmed, but its `access_ends` is 08:52, and an access cut-off is exclusive, so at 08:52 it no longer counts. The replacement marshal record (`x05a9ea6c97a7`, Gate 7) is only posted at 08:53. At 08:53 the sheet and marshal agree and the answer becomes Gate 7. An older email that says Gate 4 was right when it was sent, but an email never authorises a move.

**Duplicate and update:** replaying an identical record is ignored and recomputes 0 answers. Repeated rows inside the input files are also safe: every table is read by record id, so a row repeated any number of times counts once (a later copy with different content replaces the earlier one, like an update). `test_duplicates.py` repeats about 20% of the rows in every table, including questions, and checks that `solve.py` and `live.py` return exactly the same answers as on the original data, at both sizes. Before this fix a repeated address row made that rider's answers all null. A new marshal record for this trip invalidated 54 of 1,113 cached answers, only those for this trip, and Mira's 08:53 answer correctly changed from Gate 7 to "ask the desk" when the new record disagreed with the sheet (shown by `demo.py`).

**Privacy:** after Mira asks Chief to forget a note at 08:54, questions at 08:54 or later return no note and no text. The forget time is re-checked on every recompute. Records from other organisations are never read.

## Performance

**Machine:** Intel Core i5-9300H, 4 cores / 8 threads, 7.8 GB RAM, Windows 10, Python 3.13.1.

**Baseline:** `baseline.py`. No indexes: every question rescans every table. It does one shortcut, resolving addresses only for mail sent to one of the rider's own addresses. Without that shortcut it did not finish a 1,000-person run in ten minutes.

**Entry:** `solve.py`, which builds in-memory indexes once. "Time after one update" uses `live.py`.

**Method:** the same question files and machine for every run, each in a fresh process via `bench.py`. Total seconds is wall-clock for the whole process, including input loading and output. Peak memory is the Windows peak working set of the child process, sampled every 10 ms. Update time is from `test_live.py`: apply one changed record, then re-answer only the invalidated questions.

| People | Approach | Total seconds | Peak memory in MiB | Time after one update | Checker points |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | Baseline | 8.2 | 26.1 | 8.2 s (recompute everything) | 20/20 |
| 1,000 | Entry | 0.18 | 28.0 | median 0.26 ms, p95 2.5 ms | 20/20 |
| 10,000 | Baseline | 853.8 | 152.3 | 854 s (recompute everything) | 20/20 |
| 10,000 | Entry | 1.14 | 159.8 | median 2.75 ms, p95 5.6 ms | 20/20 |

The incremental engine `live.py` takes 0.21 s / 34.7 MiB at 1,000 and 1.67 s / 224.7 MiB at 10,000. It uses about 40% more memory than `solve.py` at the large size because it keeps the cache and the dependency index.

**Records read again after a change:** only the questions whose recorded dependencies (the login address, the employee, or the trip) include a changed record. A typical event recomputed about 12 to 14 questions, with a worst case of 61. A duplicate event recomputes none.

**What still fails or needs human judgement:**
- The spec gives no tie-break beyond pass number and latest sent time. I added the mail ID as a last resort so results do not depend on load order. The real data shows no such ties.
- The spec does not name the fields inside `note` or `decision`. I used `source`/`text` and `route`/`gate`/`sheet`/`marshal`; the checker accepted them.
- The random update tests use events I generated myself, not events from the judges' changed case.
- Timings are from one machine. Entry rows are the median of three runs; the baseline and `live.py` rows are single runs. The baseline is a version I wrote. Measured after the duplicate-row fix below (which raised `solve.py`'s large-size memory from 77 MiB to about 160 MiB, because it now holds each table's rows by id while reading).
- The four optional practice tracks are not done.
