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

# Install mkgmap and splitter (strip docs/examples to keep image small)
RUN mkdir -p /opt/mkgmap /opt/splitter \
 && curl -fsSL "https://www.mkgmap.org.uk/download/mkgmap-${MKGMAP_VERSION}.tar.gz" \
    | tar -xz --strip-components=1 -C /opt/mkgmap \
 && curl -fsSL "https://www.mkgmap.org.uk/download/splitter-${SPLITTER_VERSION}.tar.gz" \
    | tar -xz --strip-components=1 -C /opt/splitter \
 && rm -rf /opt/mkgmap/doc /opt/mkgmap/examples /opt/splitter/doc /root/.cache

WORKDIR /app

COPY config/ /app/config/
COPY scripts/ /app/scripts/
COPY styles/ /app/styles/
COPY screenshots/ /app/screenshots/

# Validate mkgmap styles and TYP generation at build time
RUN java -jar /opt/mkgmap/mkgmap.jar --style-file=/app/styles/mtb --check-styles \
 && java -jar /opt/mkgmap/mkgmap.jar --style-file=/app/styles/road --check-styles \
 && java -jar /opt/mkgmap/mkgmap.jar --style-file=/app/styles/gravel --check-styles \
 && python3 /app/scripts/generate_typ.py --variant mtb --family-id 6311 --out /tmp/mtb.txt \
 && python3 /app/scripts/generate_typ.py --variant road --family-id 6312 --out /tmp/road.txt \
 && python3 /app/scripts/generate_typ.py --variant gravel --family-id 6313 --out /tmp/gravel.txt \
 && python3 /app/scripts/generate_typ.py --variant gravel_lite --family-id 6314 --out /tmp/gravel_lite.txt \
 && python3 /app/scripts/generate_typ.py --variant mtb_lite --family-id 6315 --out /tmp/mtb_lite.txt \
 && python3 /app/scripts/generate_typ.py --variant road_lite --family-id 6316 --out /tmp/road_lite.txt \
 && java -cp /opt/mkgmap/mkgmap.jar uk.me.parabola.mkgmap.main.TypCompiler /tmp/mtb.txt /tmp/mtb.typ \
 && java -cp /opt/mkgmap/mkgmap.jar uk.me.parabola.mkgmap.main.TypCompiler /tmp/road.txt /tmp/road.typ \
 && java -cp /opt/mkgmap/mkgmap.jar uk.me.parabola.mkgmap.main.TypCompiler /tmp/gravel.txt /tmp/gravel.typ \
 && java -cp /opt/mkgmap/mkgmap.jar uk.me.parabola.mkgmap.main.TypCompiler /tmp/gravel_lite.txt /tmp/gravel_lite.typ \
 && java -cp /opt/mkgmap/mkgmap.jar uk.me.parabola.mkgmap.main.TypCompiler /tmp/mtb_lite.txt /tmp/mtb_lite.typ \
 && java -cp /opt/mkgmap/mkgmap.jar uk.me.parabola.mkgmap.main.TypCompiler /tmp/road_lite.txt /tmp/road_lite.typ \
 && rm -f /tmp/mtb.txt /tmp/mtb.typ /tmp/road.txt /tmp/road.typ /tmp/gravel.txt /tmp/gravel.typ /tmp/gravel_lite.txt /tmp/gravel_lite.typ /tmp/mtb_lite.txt /tmp/mtb_lite.typ /tmp/road_lite.txt /tmp/road_lite.typ

RUN mkdir -p /data /output /work

ENTRYPOINT ["python3", "/app/scripts/entrypoint.py"]
CMD ["--help"]
