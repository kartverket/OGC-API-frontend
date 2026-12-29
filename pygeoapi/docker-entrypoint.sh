#!/bin/sh
# GDAL should use the configured runtime identity rather than this credential-file variable.
unset GOOGLE_APPLICATION_CREDENTIALS
set -eu

export PYGEOAPI_HOME=/pygeoapi
PYGEOAPI_CONFIG=${PYGEOAPI_CONFIG:-${PYGEOAPI_HOME}/pygeoapi-config.yml}
PYGEOAPI_OPENAPI=${PYGEOAPI_OPENAPI:-/tmp/openapi.yml}
PYGEOAPI_ASYNCAPI=${PYGEOAPI_ASYNCAPI:-/tmp/asyncapi.yml}
export PYGEOAPI_CONFIG PYGEOAPI_OPENAPI PYGEOAPI_ASYNCAPI

cd "$PYGEOAPI_HOME"
echo "Generating OpenAPI document from ${PYGEOAPI_CONFIG}"
if [ "${PYGEOAPI_OPENAPI_GENERATE_FAIL_ON_INVALID_COLLECTION:-true}" = "false" ]; then
    /venv/bin/pygeoapi openapi generate "$PYGEOAPI_CONFIG" \
        --output-file "$PYGEOAPI_OPENAPI" --no-fail-on-invalid-collection
else
    /venv/bin/pygeoapi openapi generate "$PYGEOAPI_CONFIG" \
        --output-file "$PYGEOAPI_OPENAPI" --fail-on-invalid-collection
fi

echo "Generating AsyncAPI document"
if ! /venv/bin/pygeoapi asyncapi generate "$PYGEOAPI_CONFIG" \
    --output-file "$PYGEOAPI_ASYNCAPI"; then
    echo "AsyncAPI document was not generated; continuing without it" >&2
fi

command=${1:-run}
if [ "$#" -gt 0 ]; then
    shift
fi

case "$command" in
    run)
        ;;
    run-with-hot-reload)
        set -- --reload --reload-extra-file "$PYGEOAPI_CONFIG" "$@"
        ;;
    *)
        echo "Unsupported command: $command (expected run or run-with-hot-reload)" >&2
        exit 1
        ;;
esac

script_name=${SCRIPT_NAME:-/}
if [ "$script_name" = "/" ]; then
    script_name=
fi
export SCRIPT_NAME=$script_name

echo "Starting gunicorn on ${CONTAINER_HOST:-0.0.0.0}:${CONTAINER_PORT:-5000}"
exec /venv/bin/gunicorn \
    --workers "${WSGI_WORKERS:-1}" \
    --worker-class "${WSGI_WORKER_CLASS:-gevent}" \
    --timeout "${WSGI_WORKER_TIMEOUT:-6000}" \
    --name "${CONTAINER_NAME:-pygeoapi}" \
    --bind "${CONTAINER_HOST:-0.0.0.0}:${CONTAINER_PORT:-5000}" \
    "$@" \
    "${WSGI_APP:-entrypoint_dnd:app}"
