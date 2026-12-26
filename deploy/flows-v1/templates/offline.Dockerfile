FROM ghcr.io/astral-sh/uv:0.11.1 AS uv
FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm
COPY --from=uv /uv /uvx /usr/local/bin/
WORKDIR /app
COPY backend ./backend
RUN --network=none --mount=from=wheels,target=/wheels cd backend && uv venv && uv export --frozen --no-dev --extra redis --extra postgres --no-emit-workspace --no-annotate -o /tmp/requirements.txt >/dev/null && uv --no-config pip install --no-index --find-links /wheels setuptools packaging && uv --no-config pip install --require-hashes --no-index --find-links /wheels --no-build-isolation --no-deps -r /tmp/requirements.txt && printf '/app/backend/packages/harness\n/app/backend/packages/extension-api\n' > .venv/lib/python3.12/site-packages/flows.pth
EXPOSE 8001
COPY deploy/flows-v1/templates/flows_gateway.py deploy/flows-v1/templates/create_user.py /app/backend/
COPY deploy/flows-v1/templates/reports_tool.py deploy/flows-v1/templates/reports_bridge.py /app/backend/
