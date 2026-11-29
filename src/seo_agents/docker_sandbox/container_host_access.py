"""How code inside the sandbox container reaches a service that runs on the HOST machine (Langfuse on localhost:3000).

Inside a container `localhost` is the container itself, so a URL such as http://localhost:3000 that works on the host
points at nothing there. Docker names the host `host.docker.internal`: Docker Desktop (macOS, Windows) defines that
name by itself; on Linux it exists only when the container is started with
`--add-host=host.docker.internal:host-gateway` (harmless where the name already exists).

    HOST_NAME_INSIDE_CONTAINER          'host.docker.internal'
    DOCKER_RUN_HOST_GATEWAY_FLAG        the `docker run` flag above (command_runners/docker_container_command_runner.py)
    url_reachable_from_container(url)   'http://localhost:3000' -> 'http://host.docker.internal:3000' (main.py)
"""

from urllib.parse import urlsplit, urlunsplit

HOST_NAME_INSIDE_CONTAINER = 'host.docker.internal'
DOCKER_RUN_HOST_GATEWAY_FLAG = '--add-host=' + HOST_NAME_INSIDE_CONTAINER + ':host-gateway'

# Host names that mean "this machine". From inside the container they mean the container.
LOOPBACK_HOST_NAMES = {'localhost', '127.0.0.1', '0.0.0.0', '::1'}


def url_reachable_from_container(url):
    """`url` with a loopback host (localhost, 127.0.0.1, 0.0.0.0, ::1) replaced by host.docker.internal; the scheme,
    port, path and query stay as they are. Any other URL, and text that is not a URL, is returned unchanged."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:  # e.g. a port that is not a number: leave the value alone, the client will report it
        return url
    if (parts.hostname or '').lower() not in LOOPBACK_HOST_NAMES:
        return url
    credentials = parts.netloc.rpartition('@')[0]
    netloc = (credentials + '@' if credentials else '') + HOST_NAME_INSIDE_CONTAINER + (':' + str(port) if port else '')
    return urlunsplit(parts._replace(netloc=netloc))
