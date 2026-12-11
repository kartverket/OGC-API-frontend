"""Container entrypoint: generates OpenAPI/AsyncAPI documents and execs gunicorn.

Written in Python because the runtime image has no shell.
"""

import os
import subprocess
import sys

PYGEOAPI_HOME = '/pygeoapi'
PYGEOAPI = '/venv/bin/pygeoapi'
GUNICORN = '/venv/bin/gunicorn'


def main(args):
    # GDAL should use the configured runtime identity rather than this credential-file variable.
    os.environ.pop('GOOGLE_APPLICATION_CREDENTIALS', None)

    env = os.environ
    env['PYGEOAPI_HOME'] = PYGEOAPI_HOME
    config = env.setdefault('PYGEOAPI_CONFIG', f'{PYGEOAPI_HOME}/pygeoapi-config.yml')
    openapi = env.setdefault('PYGEOAPI_OPENAPI', '/tmp/openapi.yml')
    asyncapi = env.setdefault('PYGEOAPI_ASYNCAPI', '/tmp/asyncapi.yml')

    os.chdir(PYGEOAPI_HOME)

    print(f'Generating OpenAPI document from {config}', flush=True)
    if env.get('PYGEOAPI_OPENAPI_GENERATE_FAIL_ON_INVALID_COLLECTION', 'true') == 'false':
        fail_flag = '--no-fail-on-invalid-collection'
    else:
        fail_flag = '--fail-on-invalid-collection'
    result = subprocess.run([PYGEOAPI, 'openapi', 'generate', config, '--output-file', openapi, fail_flag])
    if result.returncode != 0:
        return result.returncode

    print('Generating AsyncAPI document', flush=True)
    if subprocess.run([PYGEOAPI, 'asyncapi', 'generate', config, '--output-file', asyncapi]).returncode != 0:
        print('AsyncAPI document was not generated; continuing without it', file=sys.stderr, flush=True)

    command, extra = (args[0], args[1:]) if args else ('run', [])
    if command == 'run-with-hot-reload':
        extra = ['--reload', '--reload-extra-file', config, *extra]
    elif command != 'run':
        print(f'Unsupported command: {command} (expected run or run-with-hot-reload)', file=sys.stderr)
        return 1

    script_name = env.get('SCRIPT_NAME', '/')
    env['SCRIPT_NAME'] = '' if script_name == '/' else script_name

    bind = f'{env.get("CONTAINER_HOST", "0.0.0.0")}:{env.get("CONTAINER_PORT", "5000")}'
    print(f'Starting gunicorn on {bind}', flush=True)
    os.execv(
        GUNICORN,
        [
            GUNICORN,
            '--workers',
            env.get('WSGI_WORKERS', '1'),
            '--worker-class',
            env.get('WSGI_WORKER_CLASS', 'gevent'),
            '--timeout',
            env.get('WSGI_WORKER_TIMEOUT', '6000'),
            '--name',
            env.get('CONTAINER_NAME', 'pygeoapi'),
            '--bind',
            bind,
            *extra,
            env.get('WSGI_APP', 'entrypoint_dnd:app'),
        ],
    )


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
