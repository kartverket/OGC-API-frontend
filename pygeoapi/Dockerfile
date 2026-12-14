# Builds MapServer and Python MapScript against the GDAL that is already in the base image,
# so apt's python3-mapscript (and with it a second libgdal) is not needed.
FROM ghcr.io/osgeo/gdal:ubuntu-small-3.13.3@sha256:64250faf833c06d4b21afce4c27190039ba7ab58d70f0eebc87cf77d929c0b40 AS mapserver-build

ARG MAPSERVER_VERSION=8.6.7

# No libgdal-dev or libmapserver-dev here: they would pull in Ubuntu's own GDAL.
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      build-essential ca-certificates curl cmake ninja-build pkg-config swig python3-dev \
      libproj-dev libcairo2-dev libfreetype-dev libfribidi-dev libharfbuzz-dev \
      libprotobuf-c-dev protobuf-c-compiler libfcgi-dev libxml2-dev libgif-dev \
      libjpeg-dev libpng-dev libpq-dev libgeos-dev librsvg2-dev \
 && rm -rf /var/lib/apt/lists/*

RUN mkdir /mapserver-src \
 && curl -fsSL "https://github.com/MapServer/MapServer/archive/refs/tags/rel-$(echo ${MAPSERVER_VERSION} | tr . -).tar.gz" \
    | tar xz -C /mapserver-src --strip-components=1

RUN cmake -S /mapserver-src -B /mapserver-build -G Ninja \
      -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_C_FLAGS="-D_GNU_SOURCE -include sys/param.h" \
      -DCMAKE_CXX_FLAGS="-include sys/param.h" \
      -DCMAKE_INSTALL_PREFIX=/opt/mapserver \
      -DWITH_PYTHON=ON \
      -DWITH_CLIENT_WMS=ON -DWITH_CLIENT_WFS=ON -DWITH_CURL=ON \
      -DWITH_RSVG=ON \
      -DWITH_KML=ON -DWITH_SOS=ON \
 && cmake --build /mapserver-build \
 && cmake --install /mapserver-build

# Find the Python module and the apt packages (without libgdal) the new libraries need at runtime.
RUN MS_PY=/mapserver-build/src/mapscript/python \
 && test -f "${MS_PY}/mapscript.py" && ls "${MS_PY}"/_mapscript*.so \
 && mkdir -p /opt/mapscript-py \
 && cp "${MS_PY}"/mapscript.py "${MS_PY}"/_mapscript*.so /opt/mapscript-py/ \
 && export LD_LIBRARY_PATH=/opt/mapserver/lib \
 && for f in /opt/mapserver/lib/libmapserver.so* /opt/mapscript-py/_mapscript*.so; do ldd "$f"; done \
    | awk '/=> \//{print $3}' | sort -u \
    | while read -r lib; do dpkg-query -S "$(readlink -f "$lib")" 2>/dev/null; done \
    | awk '!/^diversion/ {sub(/:.*/, "", $1); sub(/:amd64$/, "", $1); print $1}' | sort -u \
    | grep -v '^libgdal' > /opt/runtime-packages.txt \
 && cat /opt/runtime-packages.txt

FROM ghcr.io/osgeo/gdal:ubuntu-small-3.13.3@sha256:64250faf833c06d4b21afce4c27190039ba7ab58d70f0eebc87cf77d929c0b40
ENV USER_ID=150 \
    USER_NAME=apprunner

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv

COPY --from=mapserver-build /opt/mapserver /opt/mapserver
COPY --from=mapserver-build /opt/mapscript-py /opt/mapscript-py
COPY --from=mapserver-build /opt/runtime-packages.txt /tmp/runtime-packages.txt

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates fonts-dejavu-core python3-gevent tzdata $(cat /tmp/runtime-packages.txt) \
 && rm -rf /var/lib/apt/lists/* /tmp/runtime-packages.txt \
 && echo /opt/mapserver/lib > /etc/ld.so.conf.d/mapserver.conf \
 && ldconfig

RUN groupadd -g ${USER_ID} ${USER_NAME} \
 && useradd --system --no-create-home -u ${USER_ID} -g ${USER_NAME} ${USER_NAME}

COPY pyproject.toml uv.lock /tmp/pygeoapi-dependencies/
WORKDIR /tmp/pygeoapi-dependencies

# --system-site-packages keeps the base image's osgeo (GDAL bindings) and python3-gevent visible in the venv.
RUN uv venv /venv --python /usr/bin/python3 --system-site-packages \
 && uv export --locked --no-emit-project --format requirements-txt > requirements.txt \
 && uv pip install --python /venv/bin/python --no-deps --require-hashes -r requirements.txt \
 && uv pip uninstall --python /venv/bin/python fsspec

# Disable Swagger UI syntax highlighting, which crashes on large GeoJSON responses.
RUN SWAGGER=$(echo /venv/lib/python3*/site-packages/pygeoapi/templates/openapi/swagger.html) \
 && sed -i "s/deepLinking: true,/deepLinking: true,\n        syntaxHighlight: false,/" "$SWAGGER" \
 && grep -q "syntaxHighlight: false" "$SWAGGER"

# Make the self-built mapscript importable from the venv.
RUN echo /opt/mapscript-py > $(echo /venv/lib/python3*/site-packages)/mapscript.pth

ENV TZ=Europe/Oslo \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

# Custom Python scripts
COPY distinct_values.py /pygeoapi/distinct_values.py
COPY modify_openapi.py /pygeoapi/modify_openapi.py
COPY schema_provider.py /pygeoapi/schema_provider.py
COPY formatter_jsonfg.py /pygeoapi/formatter_jsonfg.py

# Custom entrypoint and gunicorn config
COPY entrypoint.py /pygeoapi/entrypoint_dnd.py
COPY gunicorn_conf.py /pygeoapi/gunicorn_conf_dnd.py

# pygeoapi configuration
COPY pygeoapi-config.yml /pygeoapi/pygeoapi-config.yml
COPY schemas/ /pygeoapi/schemas/
COPY resources/definitions/tiles/ /tmp/tiles/
RUN cp /tmp/tiles/EPSG3575Quad.json /tmp/tiles/EuropeanETRS89_LAEAQuad.json \
      $(echo /venv/lib/python3*/site-packages/pygeoapi/resources/definitions/tiles/) \
 && rm -rf /tmp/tiles
COPY resources/definitions/styles/ /pygeoapi/resources/definitions/styles/

# Collection and frontpage preview assets used by frontend via /assets/...
COPY data/collection-images/ /pygeoapi/data/collection-images/
COPY data/dataset-images/ /pygeoapi/data/dataset-images/

# Process plugins
COPY processes/ /pygeoapi/processes/

# Custom templates
COPY templates/ /pygeoapi/custom_templates/

# MapServer config (fonts, styles)
COPY mapserver/fonts.txt /pygeoapi/fonts.txt
COPY mapserver/styles/ /pygeoapi/styles/

COPY --chmod=755 docker-entrypoint.sh /docker-entrypoint.sh

EXPOSE 5000

ENV CONTAINER_PORT=5000
ENV PYTHONPATH="/pygeoapi"
ENV WSGI_APP=entrypoint_dnd:app
ENV GUNICORN_CMD_ARGS="--config /pygeoapi/gunicorn_conf_dnd.py"
ENV PROMETHEUS_MULTIPROC_DIR=/tmp
ENV PYGEOAPI_CONFIG=/pygeoapi/pygeoapi-config.yml
ENV PYGEOAPI_OPENAPI=/tmp/openapi.yml
ENV PYGEOAPI_ASYNCAPI=/tmp/asyncapi.yml
ENV WSGI_WORKERS=1
ENV WSGI_WORKER_CLASS=gevent

WORKDIR /pygeoapi
USER ${USER_NAME}

ENTRYPOINT ["/docker-entrypoint.sh"]
