# Build tools stay outside the runtime. Both stages use the same pinned ABI.
FROM python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89 AS build
ARG SOURCE_DATE_EPOCH
ENV PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
COPY requirements/image-build.lock requirements/image-runtime.lock ./requirements/
RUN python -m pip install --require-hashes --only-binary=:all: --no-compile -r requirements/image-build.lock \
    && python -m venv --without-pip /opt/venv \
    && python -m pip --python /opt/venv/bin/python install --require-hashes --only-binary=:all: --no-compile -r requirements/image-runtime.lock
COPY pyproject.toml README.md ./
COPY backend ./backend
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels . \
    && python -m pip --python /opt/venv/bin/python install --no-deps --no-index --no-compile /wheels/*.whl \
    && python -m pip --python /opt/venv/bin/python check \
    && /opt/venv/bin/python -c "import psycopg, sqlalchemy, uvloop, httptools"

FROM python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89 AS runtime
ARG SOURCE_DATE_EPOCH
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:$PATH"
WORKDIR /app
# The base has its own pip, independently of our pip-free application venv.
# Runtime installs are unsupported; remove both installed and bundled installers.
RUN apk add --no-cache --upgrade busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 krb5-libs=1.22.5-r0 sqlite-libs=3.54.1-r2 musl=1.2.6-r5 musl-utils=1.2.6-r5 zlib=1.4-r0 \
    && /usr/local/bin/python -m pip uninstall --yes pip \
    && rm -rf /usr/local/lib/python3.12/ensurepip \
    && /usr/local/bin/python -c "import importlib.util; assert importlib.util.find_spec('pip') is None; assert importlib.util.find_spec('ensurepip') is None" \
    && addgroup -g 10001 appuser && adduser -D -u 10001 -G appuser appuser
COPY --from=build /opt/venv /opt/venv
COPY pyproject.toml README.md ./
COPY backend ./backend
COPY alembic ./alembic
COPY alembic.ini ./
COPY data/contracts ./data/contracts
USER appuser
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
