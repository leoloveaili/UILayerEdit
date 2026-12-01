ARG FONT_SOURCE=font-package
FROM python:3.12-slim AS font-package
RUN sed -i 's|http://deb.debian.org/|https://deb.debian.org/|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

FROM ${FONT_SOURCE} AS fonts
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /studio
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY --from=fonts /usr/share/fonts/opentype/noto/ /usr/share/fonts/opentype/noto/
COPY --from=fonts /usr/share/doc/fonts-noto-cjk/copyright /usr/share/doc/fonts-noto-cjk/copyright
COPY backend/ backend/
COPY skills/game-ui-to-ugui/ skills/game-ui-to-ugui/
CMD ["python","-m","uvicorn","backend.app:app","--host","0.0.0.0","--port","8000"]

FROM runtime AS integration
ENV GAMEUI_HEADLESS=1

FROM runtime AS studio
COPY frontend/dist/ frontend/dist/
