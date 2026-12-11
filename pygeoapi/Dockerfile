FROM dhi.io/python:3.13-debian13-dev AS dependencies

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock /tmp/pygeoapi-dependencies/

WORKDIR /tmp/pygeoapi-dependencies
# System python (not a uv-managed one) so /venv/bin/python resolves in the final stage too.
# --system-site-packages keeps runtime packages from apt visible in the venv.
RUN uv venv /venv --python /usr/bin/python3.13 --system-site-packages \
 && uv export --locked --no-emit-project --format requirements-txt > requirements.txt \
 && uv pip install --python /venv/bin/python3 --no-deps --require-hashes -r requirements.txt

RUN uv pip uninstall --python /venv/bin/python3 fsspec

# Disable Swagger UI syntax highlighting, which crashes on large GeoJSON responses.
# Patches pygeoapi's built-in template; the grep fails the build if the sed no longer matches.
RUN sed -i "s/deepLinking: true,/deepLinking: true,\n        syntaxHighlight: false,/" \
      /venv/lib/python3.13/site-packages/pygeoapi/templates/openapi/swagger.html \
 && grep -q "syntaxHighlight: false" /venv/lib/python3.13/site-packages/pygeoapi/templates/openapi/swagger.html

# The runtime image has no shell or apt, so native packages are installed here and copied over.
FROM dhi.io/python:3.13-debian13-dev AS runtime-files

ENV USER_ID=150 \
    USER_NAME=apprunner

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates passwd \
 && rm -rf /var/lib/apt/lists/*

# The CA bundle still contains this distrusted root; disable it in the system trust store.
RUN sed -i 's#^mozilla/emSign_ECC_Root_CA_-_G3.crt#!mozilla/emSign_ECC_Root_CA_-_G3.crt#' /etc/ca-certificates.conf \
 && update-ca-certificates

RUN groupadd -g ${USER_ID} ${USER_NAME} && \
    useradd --system --no-create-home -u ${USER_ID} -g ${USER_NAME} ${USER_NAME}

# Debian 13 packages the GDAL and MapScript bindings for the image's system Python 3.13.
COPY collect-runtime-files.sh /tmp/collect-runtime-files.sh
RUN sh /tmp/collect-runtime-files.sh /runtime \
      fonts-dejavu-core \
      python3-gdal \
      python3-gevent \
      python3-mapscript \
      tzdata

FROM dhi.io/python:3.13-debian13

ENV TZ=Europe/Oslo \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

COPY --from=runtime-files /runtime/ /
COPY --from=runtime-files /etc/passwd /etc/group /etc/
COPY --from=runtime-files /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt

COPY --from=dependencies /venv /venv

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
COPY resources/definitions/tiles/EPSG3575Quad.json /venv/lib/python3.13/site-packages/pygeoapi/resources/definitions/tiles/EPSG3575Quad.json
COPY resources/definitions/tiles/EuropeanETRS89_LAEAQuad.json /venv/lib/python3.13/site-packages/pygeoapi/resources/definitions/tiles/EuropeanETRS89_LAEAQuad.json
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

COPY docker_entrypoint.py /docker_entrypoint.py

ENV USER_ID=150 \
    USER_NAME=apprunner

EXPOSE 5000

ENV CONTAINER_PORT=5000
ENV PYTHONPATH="/pygeoapi"
ENV WSGI_APP=entrypoint_dnd:app
ENV GUNICORN_CMD_ARGS="--config /pygeoapi/gunicorn_conf_dnd.py"
ENV PROMETHEUS_MULTIPROC_DIR=/tmp
ENV PYGEOAPI_CONFIG=/pygeoapi/pygeoapi-config.yml
ENV PYGEOAPI_OPENAPI=/tmp/openapi.yml
ENV PYGEOAPI_ASYNCAPI=/tmp/asyncapi.yml
# Kubernetes manages horizontal scaling. Consider more workers if pod upscaling is considered too slow.
ENV WSGI_WORKERS=1
ENV WSGI_WORKER_CLASS=gevent

WORKDIR /pygeoapi
USER ${USER_NAME}

ENTRYPOINT ["/venv/bin/python", "/docker_entrypoint.py"]
