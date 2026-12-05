# Model and harness regression report

An A/B direction requires at least 5 eligible observations per group, 4 eligible A/A observations, and a two-sided Fisher p-value ≤ 0.05. The absolute difference must also exceed the spread between the chronological A/A halves (a descriptive heuristic).

## improves

- cfgA — passed 0/5 eligible, 5 runs, 5 valid failures, 0 timeout, 0 infrastructure error, 0 undecidable
- cfgB — passed 5/5 eligible, 5 runs, 0 valid failures, 0 timeout, 0 infrastructure error, 0 undecidable

### A/A observations

cfgA — early 0/2, late 0/3, observed spread 0/1

Baseline source — repeated runs in the supplied set.

### A/B comparison

cfgA → cfgB — 0/5 → 5/5. B 更好 (B better).

Two-sided Fisher p = 0.00793651.

### Critical failures

- improves-cfgA-1 — limit
- improves-cfgA-2 — limit
- improves-cfgA-3 — limit
- improves-cfgA-4 — limit
- improves-cfgA-5 — limit

### Run details

#### improves-cfgA-1 · cfgA · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### improves-cfgB-1 · cfgB · task v1 · pass

- limit v1 — met. Within limit.

#### improves-cfgA-2 · cfgA · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### improves-cfgB-2 · cfgB · task v1 · pass

- limit v1 — met. Within limit.

#### improves-cfgA-3 · cfgA · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### improves-cfgB-3 · cfgB · task v1 · pass

- limit v1 — met. Within limit.

#### improves-cfgA-4 · cfgA · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### improves-cfgB-4 · cfgB · task v1 · pass

- limit v1 — met. Within limit.

#### improves-cfgA-5 · cfgA · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### improves-cfgB-5 · cfgB · task v1 · pass

- limit v1 — met. Within limit.

## regresses

- cfgA — passed 5/5 eligible, 5 runs, 0 valid failures, 0 timeout, 0 infrastructure error, 0 undecidable
- cfgB — passed 0/5 eligible, 5 runs, 5 valid failures, 0 timeout, 0 infrastructure error, 0 undecidable

### A/A observations

cfgA — early 2/2, late 3/3, observed spread 0/1

Baseline source — repeated runs in the supplied set.

### A/B comparison

cfgA → cfgB — 5/5 → 0/5. B 更差 (B worse).

Two-sided Fisher p = 0.00793651.

### Critical failures

- regresses-cfgB-1 — limit
- regresses-cfgB-2 — limit
- regresses-cfgB-3 — limit
- regresses-cfgB-4 — limit
- regresses-cfgB-5 — limit

### Run details

#### regresses-cfgA-1 · cfgA · task v1 · pass

- limit v1 — met. Within limit.

#### regresses-cfgB-1 · cfgB · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### regresses-cfgA-2 · cfgA · task v1 · pass

- limit v1 — met. Within limit.

#### regresses-cfgB-2 · cfgB · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### regresses-cfgA-3 · cfgA · task v1 · pass

- limit v1 — met. Within limit.

#### regresses-cfgB-3 · cfgB · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### regresses-cfgA-4 · cfgA · task v1 · pass

- limit v1 — met. Within limit.

#### regresses-cfgB-4 · cfgB · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### regresses-cfgA-5 · cfgA · task v1 · pass

- limit v1 — met. Within limit.

#### regresses-cfgB-5 · cfgB · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

## within-noise

- cfgA — passed 1/2 eligible, 2 runs, 1 valid failures, 0 timeout, 0 infrastructure error, 0 undecidable
- cfgB — passed 1/1 eligible, 4 runs, 0 valid failures, 1 timeout, 1 infrastructure error, 1 undecidable

### A/A observations

cfgA — early 0/1, late 1/1, observed spread 1/1

Baseline source — repeated runs in the supplied set.

### A/B comparison

cfgA → cfgB — 1/2 → 1/1. 差异不足以判断 (inconclusive).

Two-sided Fisher p = 1.

样本不足。A/B 各需 5 次有效运行，A/A 至少 4 次。

### Critical failures

- within-noise-cfgA-1 — limit

### Run details

#### within-noise-cfgA-1 · cfgA · task v1 · valid\_fail

- limit v1 — unmet. Limit exceeded.

#### within-noise-cfgB-1 · cfgB · task v1 · pass

- limit v1 — met. Within limit.

#### within-noise-cfgA-2 · cfgA · task v1 · pass

- limit v1 — met. Within limit.

#### within-noise-timeout · cfgB · task v1 · timeout

Synthetic timeout

#### within-noise-infra\_error · cfgB · task v1 · infra\_error

Synthetic infra\_error

#### within-noise-undecidable · cfgB · task v1 · undecidable

Synthetic undecidable
