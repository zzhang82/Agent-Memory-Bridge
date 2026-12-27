# Benchmarks

AMB is an ADR log that coding agents keep, so its own checks measure decisions: does the
current decision come back, and does a superseded one stay out. Those checks live in
[`benchmark/`](../benchmark/README.md).

This page has two benchmarks. Decision recall measures AMB's main job: when a decision
changes, does memory return the new one and keep the old one out? LoCoMo is a public
benchmark that other memory projects also report, so you can compare AMB's search against
known baselines.

## Decision recall

[`benchmark/decision-recall-cases.json`](../benchmark/decision-recall-cases.json) has 24
decisions from a fictional web shop. Each changed once ("use npm" on day 3, "use pnpm, not
npm, because lockfile drift broke CI" on day 41), and the set includes 89 notes in time
order, some of which mention the old choice after the change. Each decision has two
questions that do not contain the answer, such as "Which package manager should I use to
add a dependency?", 48 in all.

Every system gets the same notes in the same order and uses the same AMB search. They
differ only in how a changed decision is written:

- **AMB (`revise`):** the change is recorded with `revise`, which marks the old version
  superseded.
- **Store every version:** each version is stored as its own memory, as a memory layer
  with add-only writes does.
- **Store every version, newest first:** the same, with the top 20 results re-ordered
  newest first.

| System | Current in top 1 | Current in top 3 | Replaced decision in top 3 | Current and no replaced in top 3 |
| --- | --- | --- | --- | --- |
| **AMB (`revise`)** | **58.3%** | **83.3%** | **0.0%** | **83.3%** |
| Store every version | 18.8% | 66.7% | 79.2% | 6.3% |
| Store every version, newest first | 14.6% | 52.1% | 4.2% | 47.9% |

AMB never returned a replaced decision. Its misses are search misses: for 8 of 48 questions
the current decision was not in the top 3 (the report lists each question). The questions
were written before any system was run and were not changed afterwards.

What this does not show: Mem0 was not run, because its write step calls an LLM. Mem0
documents that its extraction is add-only, so "when information changes, both the old and
new facts survive" ([Mem0 docs](https://docs.mem0.ai/core-concepts/memory-evaluation)), and
it adds a time signal to ranking, so its numbers would differ from the "store every
version" rows above, which use AMB's search.

```bash
python scripts/run_decision_recall_benchmark.py
```

It takes a few seconds and rewrites
[`benchmark/latest-decision-recall-report.json`](../benchmark/latest-decision-recall-report.json).

## LoCoMo evidence retrieval

[LoCoMo](https://github.com/snap-research/locomo) (Maharana et al., ACL 2024) has 10 long
conversations, each with about 20 sessions, and question/answer pairs. Every answer
names the dialog turns that hold its evidence.

The benchmark stores each turn as one AMB memory in a fresh local store, asks each
question through `MemoryStore.recall`, and checks whether the evidence turns come back in
the top 1, 5 or 10 results. Two lexical baselines see the same text: plain Okapi BM25, and
SQLite FTS5 bm25 with Porter stemming.

| System | recall@1 | recall@5 | recall@10 | hit@10 |
| --- | --- | --- | --- | --- |
| **AMB, next release** | **36.0%** | **56.2%** | **64.5%** | **71.2%** |
| SQLite FTS5 bm25 with Porter stemming | 28.5% | 49.2% | 57.0% | 64.0% |
| Okapi BM25 (k1=1.5, b=0.75) | 25.7% | 46.1% | 53.9% | 59.5% |
| AMB 0.42.0 as released | 24.7% | 40.7% | 47.5% | 53.4% |

- **recall@k:** the share of a question's evidence turns found in the top k, averaged over questions.
- **hit@k:** the share of questions where at least one evidence turn is in the top k.

By question type (recall@10):

| Type | Questions | AMB | FTS5 + Porter | BM25 |
| --- | --- | --- | --- | --- |
| Single-hop | 841 | 73.5% | 65.9% | 64.3% |
| Temporal | 321 | 74.4% | 67.7% | 62.5% |
| Multi-hop | 282 | 37.7% | 28.3% | 21.8% |
| Open-domain | 92 | 30.6% | 26.9% | 27.4% |

The exact numbers, with the dataset hash and config, are in
[`benchmark/latest-locomo-report.json`](../benchmark/latest-locomo-report.json).

### What changed to get there

AMB 0.42.0 sent every word of a question to SQLite full-text search, then reordered the
candidates with a rerank built for short titles. On sentence-length questions that threw
away bm25's term weighting, and it matched only exact word forms. Three changes fixed it:

- Function words ("what", "did", "the") are left out of the full-text query. The rerank
  still sees the whole question.
- For sentence-length questions, the bm25 order and the rerank order are combined with
  reciprocal rank fusion. Keyword lookups such as `SQLite WAL` keep the rerank alone, so
  AMB's own retrieval checks stay at 11 of 11.
- The full-text index uses SQLite's Porter stemmer, so "moved" also finds "move". An
  existing store rebuilds this derived index once when it opens; stored memories are not
  changed.

The first two changes were picked by comparing a few variants on LoCoMo, so the gain was
checked on each half of the data separately: recall@10 rose from 48.1% to 62.4% on
conversations 1-5 and from 47.0% to 59.9% on conversations 6-10. Stemming was tried on
conversations 1-5 only (62.4% to 66.2%) and then confirmed on conversations 6-10 (59.9% to
62.9%).

### What this does and does not measure

- It measures retrieval only. No LLM writes or grades answers, so these numbers are not
  comparable to answer-accuracy scores (for example LoCoMo "J" scores reported by Mem0).
- It uses AMB's default lexical search, with no embeddings and no network calls.
  Embedding search is optional in AMB and was not used here.
- Category 5 (adversarial questions with no answer) is left out, as in most published
  LoCoMo evaluations. Four questions with no evidence turns are also left out, so 1,536
  of 1,540 questions are scored.
- LoCoMo is personal conversation, not coding-agent decisions. It is here as a common
  yardstick for search quality, not as proof of AMB's main job.

### Run it yourself

```bash
python scripts/run_locomo_benchmark.py
```

The script downloads `locomo10.json` from the LoCoMo repository into `.cache/locomo/` on
the first run, takes about a minute, and rewrites `benchmark/latest-locomo-report.json`.
Pass `--data path/to/locomo10.json` to use a copy you already have.

## Not run yet

- **LongMemEval:** its data is hosted on Hugging Face. The script for it is not written yet.
