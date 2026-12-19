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
the top 1, 5 or 10 results. Plain Okapi BM25 over the same text is the baseline.

| System | recall@1 | recall@5 | recall@10 | hit@10 |
| --- | --- | --- | --- | --- |
| **AMB with sentence ranking (next release)** | **34.1%** | **53.5%** | **61.1%** | **67.7%** |
| Okapi BM25 baseline (k1=1.5, b=0.75) | 25.7% | 46.1% | 53.9% | 59.5% |
| AMB 0.42.0 as released | 24.7% | 40.7% | 47.5% | 53.4% |

- **recall@k:** the share of a question's evidence turns found in the top k, averaged over questions.
- **hit@k:** the share of questions where at least one evidence turn is in the top k.

By question type (recall@10, AMB with sentence ranking / BM25):

| Type | Questions | AMB | BM25 |
| --- | --- | --- | --- |
| Single-hop | 841 | 70.3% | 64.3% |
| Temporal | 321 | 72.3% | 62.5% |
| Multi-hop | 282 | 31.7% | 21.8% |
| Open-domain | 92 | 29.3% | 27.4% |

The exact numbers, with the dataset hash and config, are in
[`benchmark/latest-locomo-report.json`](../benchmark/latest-locomo-report.json).

### What changed to get there

AMB 0.42.0 sent every word of a question to SQLite full-text search, then reordered the
candidates with a rerank built for short titles. On sentence-length questions that threw
away bm25's term weighting. Two changes fixed it:

- Function words ("what", "did", "the") are left out of the full-text query. The rerank
  still sees the whole question.
- For sentence-length questions, the bm25 order and the rerank order are combined with
  reciprocal rank fusion. Keyword lookups such as `SQLite WAL` keep the rerank alone, so
  AMB's own retrieval checks stay at 11 of 11.

These changes were picked by comparing a few variants on LoCoMo, so the gain was checked on
each half of the data separately. Recall@10 rose from 48.1% to 62.4% on conversations 1-5
and from 47.0% to 59.9% on conversations 6-10, so the gain is not an artifact of one half.

### What this does and does not measure

- It measures retrieval only. No LLM writes or grades answers, so these numbers are not
  comparable to answer-accuracy scores (for example LoCoMo "J" scores reported by Mem0).
- It uses AMB's default lexical search, with no embeddings and no network calls.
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
