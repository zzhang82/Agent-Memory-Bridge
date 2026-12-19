# Benchmarks

AMB is a decision log for coding agents, so its own checks measure decisions: does the
current decision come back, and does a superseded one stay out. Those checks live in
[`benchmark/`](../benchmark/README.md).

This page adds a public benchmark that other memory projects also report, so you can
compare AMB's search against a known baseline.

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
