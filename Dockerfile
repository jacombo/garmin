FROM debian:bookworm-slim

ARG MKGMAP_VERSION=r4924
ARG SPLITTER_VERSION=r654

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    JAVA_XMX=4G \
    PATH="/opt/venv/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    gdal-bin \
    openjdk-17-jre-headless \
    osmium-tool \
    python3 \
    python3-pip \
    python3-pyproj \
    python3-requests \
    python3-shapely \
    python3-venv \
    tar \
    tzdata \
    unzip \
    zip \
 && rm -rf /var/lib/apt/lists/*

# Install pyhgtmap in a venv inheriting apt-provided shapely/pyproj/requests
# g++ and python3-dev are needed on aarch64 where pybind11-rdp builds from source
RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ \
    python3-dev \
 && python3 -m venv --system-site-packages /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir pyhgtmap==4.1 \
 && apt-get purge -y --auto-remove g++ python3-dev \
 && rm -rf /var/lib/apt/lists/*

# Install mkgmap and splitter
RUN mkdir -p /opt/mkgmap /opt/splitter \
 && curl -fsSL "https://www.mkgmap.org.uk/download/mkgmap-${MKGMAP_VERSION}.tar.gz" \
    | tar -xz --strip-components=1 -C /opt/mkgmap \
 && curl -fsSL "https://www.mkgmap.org.uk/download/splitter-${SPLITTER_VERSION}.tar.gz" \
    | tar -xz --strip-components=1 -C /opt/splitter

WORKDIR /app

COPY config/ /app/config/
COPY scripts/ /app/scripts/
COPY styles/ /app/styles/

RUN mkdir -p /data /output /work

ENTRYPOINT ["python3", "/app/scripts/entrypoint.py"]
CMD ["--help"]
