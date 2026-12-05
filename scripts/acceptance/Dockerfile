FROM node:22-bookworm AS node
FROM python:3.11-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN node /usr/local/lib/node_modules/npm/bin/npm-cli.js install -g @anthropic-ai/claude-code@2.1.337 @opencode/cli@2.4.5
WORKDIR /trial
COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-cache-dir .
COPY examples/travel-expense/ examples/travel-expense/
COPY scripts/acceptance/native.py .
COPY scripts/acceptance/three_models.json scripts/acceptance/three_vendors.py ./
COPY skills/p2b-author/SKILL.md ./skills/p2b-author/SKILL.md
ENTRYPOINT ["python", "-u", "native.py"]
