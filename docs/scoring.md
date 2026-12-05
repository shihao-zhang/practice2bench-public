# Regression reports

Each run directory contains `meta.json`, `artifacts/` and `verdict.json`. Supply one or more run directories or their parent directories. The report keeps raw per-run and per-criterion results and marks judged items that still need human review.

```sh
p2b report tests/fixtures/runs --aa cfgA --format json
p2b report tests/fixtures/runs --ab cfgA cfgB --format md
p2b report tests/fixtures/runs --ab cfgA cfgB --format html
```

## Interpret the counts

For each task and configuration, the ability denominator is `pass + valid_fail`. A row with 1 pass, 1 timeout and 2 infrastructure errors therefore reports 1/1 eligible and 4 total runs. Timeout, infrastructure error and undecidable counts remain visible. The report lists critical failures separately by run and criterion. It computes no compensating weighted score. A report compares matching task versions, frozen rubric revisions and criterion versions.


## Inspect shared failures before interpreting a score

The report lists which positive and negative samples have actually exercised each criterion. A single-sided criterion needs a contrasting example. Records without a calibration cannot establish coverage. When several runs have distinct frozen evidence, the report presents their views individually. Reporting reads saved observations and makes no model calls. [Prepare sample evidence](authoring.md#exercise-both-sides-of-a-criterion)

The all-failure screen is a heuristic. It requires two or more combinations, at least two known model vendors, and at least one eligible observation in every combination. If every eligible run fails and their scored violations share a criterion, the task is flagged `suspect_task`. The report identifies the shared criteria, vendors and number of observations. Its raw runs and critical failures are preserved. For ability comparisons, these observations are excluded until an expert reviews the task. Genuine difficulty can also explain a common failure.

Check the snapshot, the range of accepted answers, and whether a requirement should allow a clarifying question. Record the conclusion against the task revision.

```sh
p2b task review TASK --resolve "The original material includes the cap. Both acceptable layouts pass."
```

The task ledger saves the note, time and revision digest. A local index under `~/.p2b/task_reviews/` lets reports over previous runs on this machine find the resolution. Keep the note in the private task when it includes professional context. A revised pack or another failed run after review triggers a fresh assessment. A passing observation breaks the all-failure condition.

## A/A before A/B

Before changing a configuration, write down the tasks and criteria you expect to move. Run the original configuration several times and save those records separately. Then alternate the old and new configurations on the same tasks, holding the model, tools and budget fixed unless one of them is the intended change. Supply the configuration digests from `meta.json`.

```sh
p2b report ./ab-runs --aa CONFIG_A --ab CONFIG_A CONFIG_B --baseline-runs ./aa-runs --format md
```

The report gives a direction only when all three conditions hold.

1. Each A/B group contains at least five eligible outcomes. Its A/A reference contains at least four. Only `pass` and `valid_fail` count.
2. The two-sided Fisher exact p-value is at most 0.05. Its null hypothesis is equal pass rates with independent observations and fixed margins. The calculation sums the probabilities of tables at least as unlikely as the observed table.
3. The absolute A/B rate difference exceeds the observed A/A spread. This spread is a descriptive heuristic. Order eligible baseline runs by start time, split them in half, and take the absolute rate difference between the halves. For an odd count the second half gets the extra observation.

Otherwise the report returns `inconclusive` and explains why. It prioritizes identical effective settings, then insufficient samples, a nonsignificant test, and a difference within the baseline spread. It shows the Fisher p-value whenever both groups have observations. For example, 4/4 against 3/4 has p = 1 and insufficient observations. A stable baseline with 5/5 against 0/5 has p ≈ 0.008 and supports a direction. The thresholds live in [statistics.py](../src/practice2bench/report/statistics.py). Correlated runs or repeated comparisons limit the interpretation of a p-value.

`--baseline-runs` may be repeated. Its records must be disjoint from the comparison records and precede them. Their run IDs and phase remain visible, and only the A/B observations enter the A/B rates. Without a separate directory, the report labels the reference as repeated runs from the supplied set. With `--ab`, the default reference configuration is A. When both snapshots produced identical effective settings, their comparison stays inconclusive even when observed rates differ. Earlier records without an effective configuration digest can still be compared by snapshot.

If only the verifier or rubric changed, run `p2b verify` on both configurations' retained artifact directories with the same frozen revision and compare the re-scored verdicts. Preserve the original run records. Start a new baseline when the task meaning changes.
