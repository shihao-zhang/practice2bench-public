# Run the synthetic travel-expense Oracle in Harbor

Use the repository's preparation script to produce a standalone Linux task. It packages the current checkout's CLI and frozen synthetic rubric. The following commands run from the repository root on a Docker host with uv and Harbor installed. Select a new directory for the output.

~~~sh
uv run python scripts/harbor_bundle.py --out .local/harbor-travel-expense
harbor run --path .local/harbor-travel-expense --agent oracle
~~~

The image build downloads the Python base image and Python package dependencies. Runtime dependency versions come from uv.lock. The trial sets its environment network mode to no-network. The Oracle and recorded judge use the supplied synthetic files and require no provider credentials. Harbor's installation guide lists Python and Docker prerequisites. [Harbor quickstart](https://docs.harborframework.com/quickstart)

The Docker build context contains the synthetic policy and ledger plus the generic CLI source. The Oracle receives a separate solution directory and replays the published should_pass document into /app/artifacts/review.md. Harbor stages the verifier under /tests. Its script runs p2b verify with the frozen rubric, four deterministic checks and two recorded judgment results. The original synthetic failure output is available to validate the rubric's defect evidence. [Harbor task layout](https://docs.harborframework.com/tasks/overview) · [Oracle solutions](https://docs.harborframework.com/tasks/solution)

Inspect the trial's verifier logs. A successful replay yields outcome pass in verdict.json and 1 in reward.txt. An unrecorded answer needs a live or separately calibrated judge for the judged criteria. The recorded judge supports regression testing against the supplied documents.

The checkout's offline test prepares a fresh bundle, checks the agent image inputs and runs the packaged verifier against the Oracle document. The v0.2 Linux rehearsal used Docker and Harbor 0.28.0 on the primary and adjacent tasks. For each task, the correct artifact received reward 1 and the original erroneous artifact received 0. The job retained criterion decisions alongside the rewards. These observations cover the two synthetic packs and the tested image. [Four Docker trials](https://github.com/shihao-zhang/practice2bench/actions/runs/47495996267) · [Harbor verifier output](https://docs.harborframework.com/tasks/verifier)

~~~sh
uv run pytest tests/e2e/test_harbor_bundle.py -q
~~~
