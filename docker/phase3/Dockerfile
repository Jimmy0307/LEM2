# Phase 3 remote image (feature scaling & Centralized vs Fed-IID), 2026-12-03.
#
# Extends the verified Spark image (python 3.12.3, OpenJDK 17 inside the image, pyspark 4.0.5, numpy 2.3.5,
# pandas 2.2.3, scipy 1.18.1, pytest 9.0.2; docker/spark/requirements-spark.lock) by the three packages the
# full-feature loader needs: pyarrow 26.0.1 (OpenML parquet + evidence files), ucimlrepo 0.0.7 and certifi
# 2026.11.20 (UCI downloads, FETCH stage only).  Same versions as lem2_venv (the local smoke environment).
#
# Build on the remote host (after loading or rebuilding the base image from docker/spark/Dockerfile):
#   docker build -t lem2-spark:4.0.5-20261202 docker/spark
#   docker build --build-arg BASE=lem2-spark:4.0.5-20261202 -t lem2-phase3:v1-20261203 docker/phase3
ARG BASE=lem2-spark:4.0.5-20261202
FROM ${BASE}

USER root
COPY requirements-phase3.lock /opt/phase3-lock/requirements-phase3.lock
RUN pip install --no-cache-dir --disable-pip-version-check --require-hashes --no-deps --no-build-isolation \
        -r /opt/phase3-lock/requirements-phase3.lock \
 && pip check
USER spark
WORKDIR /work
ENV PYTHONPATH=/work \
    LEM2_PHASE3_IMAGE=lem2-phase3:v1-20261203
