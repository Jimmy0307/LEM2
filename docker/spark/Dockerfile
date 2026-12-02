# Spark backend container (small-fixture exact parity only), 2026-12-02.
#
# Everything JVM/Spark lives in this image; nothing is installed on the host.  Python 3.12.3 matches lem2_venv;
# numpy / pandas / scipy match lem2_venv exactly (2.3.5 / 2.2.3 / 1.18.1 -> see requirements-spark.lock).
# pyspark 4.0.5 (PyPI upload 2026-10-27, patch release of the 4.0 line; Python >= 3.9; Java 17/21).
#
# Build : docker build -t lem2-spark:<tag> docker/spark
# Run   : see docker/spark/run_spark.sh (repo mounted read-only, output mounted read-write,
#         --memory 4g --cpus 2, Spark master local[2]).
FROM python:3.12.3-slim-bookworm@sha256:afc139a0a640942491ec481ad8dda10f2c5b753f5c969393b12480155fe15a63

ARG JDK_PKG_VERSION=17.0.21.1+2-1~deb12u1

# Debian slim drops man dirs; the JDK postinst needs man1 to exist.
RUN mkdir -p /usr/share/man/man1 \
 && apt-get update \
 && apt-get install -y --no-install-recommends "openjdk-17-jdk-headless=${JDK_PKG_VERSION}" procps \
 && rm -rf /var/lib/apt/lists/*

ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 \
    PYTHONHASHSEED=0 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYSPARK_PYTHON=/usr/local/bin/python \
    PYSPARK_DRIVER_PYTHON=/usr/local/bin/python \
    TZ=UTC \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

COPY requirements-spark.lock /opt/spark-lock/requirements-spark.lock
RUN pip install --no-cache-dir --disable-pip-version-check --require-hashes --no-deps --no-build-isolation \
        -r /opt/spark-lock/requirements-spark.lock \
 && pip check

# Unprivileged user with the host uid so the read-write output mount stays owned by the host user.
ARG RUN_UID=1000
RUN useradd --create-home --uid "${RUN_UID}" spark
USER spark
WORKDIR /work
ENV PYTHONPATH=/work \
    HOME=/home/spark
