FROM ghcr.io/astral-sh/uv:0.11.1 AS uv
FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm
COPY --from=uv /uv /uvx /usr/local/bin/
WORKDIR /app
COPY backend ./backend
RUN --mount=type=cache,target=/root/.cache/uv cd backend && UV_HTTP_TIMEOUT=150 UV_LINK_MODE=copy uv sync --locked --no-dev --extra redis --extra postgres
EXPOSE 8001
COPY deploy/flows-v1/templates/flows_gateway.py deploy/flows-v1/templates/create_user.py /app/backend/
COPY deploy/flows-v1/templates/reports_tool.py deploy/flows-v1/templates/reports_bridge.py /app/backend/
