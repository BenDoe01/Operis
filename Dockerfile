FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPERIS_DB=/data/operis.sqlite3 OPERIS_VAULT_KEY_FILE=/keys/operis.key
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates tzdata poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 operis \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin operis \
 && install -d -m 0700 -o 10001 -g 10001 /data /keys
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --disable-pip-version-check --require-hashes --only-binary=:all: -r requirements.txt && python -m pip check
COPY relational.py server.py calendar_bridge.py proxy_access.py connectors.py vault.py exports.py advanced.py tree_export.py automation.py doctor.py version.py recovery.py selftest.py ./
COPY web/ /app/web/
COPY LICENSE.txt ./
COPY licences/ /app/licences/
USER 10001:10001
RUN python selftest.py --image
EXPOSE 8095
CMD ["python", "server.py", "serve", "--host", "0.0.0.0"]
