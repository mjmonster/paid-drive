FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Tencent's mirrors: the server is a Tencent CVM, and downloads from debian.org and pypi.org
# crawl there. apt still verifies Debian's own signatures.
RUN sed -i 's#http://deb.debian.org#https://mirrors.cloud.tencent.com#' /etc/apt/sources.list.d/debian.sources
ENV PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple

# ffmpeg converts uploaded videos (app/videos.py); libjxl-tools packs uploaded photos (app/image_storage.py).
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libjxl-tools && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 paiddrive \
    && useradd --system --uid 10001 --gid paiddrive --no-create-home paiddrive

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --timeout 120 --retries 10 -r requirements.txt

COPY --chown=10001:10001 app/ ./app/
COPY --chown=10001:10001 content/ ./content/
COPY --chown=10001:10001 scripts/ ./scripts/
RUN mkdir -p /data && chown 10001:10001 /data

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).read()"

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
