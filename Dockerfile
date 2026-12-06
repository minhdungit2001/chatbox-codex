FROM node:22-bookworm-slim AS build
WORKDIR /build
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
COPY backend/chatbox/models.json /backend/chatbox/models.json
RUN npm run build && npm install --global --no-audit --no-fund @openai/codex@0.173.0

FROM python:3.12-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates ffmpeg git libstdc++6 ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 chatbox \
    && useradd --uid 10001 --gid 10001 --create-home chatbox \
    && install -d -o chatbox -g chatbox -m 0700 /state/chat /state/codex /runtime-data

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CODEX_HOME=/state/codex CHATBOX_APP_SERVER=/usr/local/bin/chatbox-codex
COPY --from=build /usr/local/bin/node /usr/local/bin/node
COPY --from=build /usr/local/lib/node_modules/@openai /usr/local/lib/node_modules/@openai
RUN ln -s /usr/local/lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex \
    && ln -s "$(find /usr/local/lib/node_modules/@openai/codex -path '*/vendor/*/bin/codex' -type f -print -quit)" /usr/local/bin/chatbox-codex \
    && /usr/local/bin/chatbox-codex --version \
    && codex --version
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/chatbox ./chatbox
COPY docker/ ./docker/
COPY skills/interview/ /etc/codex/skills/interview/
COPY skills/teacher/ /etc/codex/skills/teacher/
COPY skills/editor/SKILL.md /app/agents/editor.md
COPY --from=build /build/dist ./web
USER chatbox:chatbox
EXPOSE 8000
ENTRYPOINT ["/bin/sh", "/app/docker/start.sh"]
CMD ["uvicorn", "chatbox.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
