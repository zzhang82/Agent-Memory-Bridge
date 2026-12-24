# Docker deployment

Deploy one official AMB server with Compose. This is a new authority unless the operator explicitly mounts an existing local home. It is not a migration or a license to replace production.

## Official shape

The published image is `ghcr.io/zzhang82/agent-memory-bridge:0.44.1`. It runs `agent-memory-bridge serve --transport streamable-http` as UID/GID `10001`, exposes port `8000`, and uses `/readyz` as its health check.

Use the `compose.yml` of the same release:

```bash
curl -fsSLO https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/v0.44.1/compose.yml
```

It uses a read-only root filesystem, drops all capabilities, keeps the database in the named volume `amb-home`, reads the bearer token from the file in `AMB_HTTP_TOKEN_FILE`, and publishes `127.0.0.1:${AMB_HTTP_PORT:-8000}`.

The process listens on all container interfaces. Compose still publishes `8000` to host loopback only. Token and Host/Origin checks remain required.

## Prepare the token

On the authority host, outside the checkout and outside the volume:

```bash
umask 077
install -d -m 0700 /private/amb
openssl rand -base64 32 > /private/amb/http-token
chmod 0600 /private/amb/http-token
install -m 0600 /private/amb/http-token /private/amb/http-token.server
sudo chown 10001:10001 /private/amb/http-token.server
```

The container runs as UID `10001` and AMB refuses a token file that grants group or world access, so on Linux the server needs its own copy. Keep the first file for the client commands. Export the host path only:

```bash
export AMB_HTTP_TOKEN_FILE=/private/amb/http-token.server
docker compose -f compose.yml up -d
```

Compose fails configuration when `AMB_HTTP_TOKEN_FILE` is missing. The token value is not an environment variable and not image metadata.

## Network

- Local clients use `http://127.0.0.1:8000/mcp`.
- Remote clients reach that loopback port through a protected tunnel or reverse proxy.
- If the published host port changes, set `AMB_ALLOWED_HOSTS` and `AMB_ALLOWED_ORIGINS` to the externally presented values.
- Do not remove the `127.0.0.1:` bind prefix to expose the container directly.
- Plain HTTP is only for loopback or an already protected transport.

## Volume rules

- The named `amb-home` volume holds the database, WAL, metadata, and local receipt secret.
- Do not run `docker compose down --volumes` against an authority.
- Replacing the container is not a restore and must not rotate the database epoch.
- Do not put this volume on an NFS or CIFS driver.
- A bind mount is allowed only when the operator replaces `amb-home:/data/agent-memory-bridge` with an explicit local host directory owned for UID/GID `10001`. The image will not chown arbitrary host data. Check the real filesystem with `findmnt -T` before startup.

## Optional service process

Basic MCP does not need the background service. If the operator enables it, run `agent-memory-bridge service` as a separate container or process with the same image and the same local volume. Do not start a second authority.

## After startup

From the host:

```text
uvx agent-memory-bridge doctor --url http://127.0.0.1:8000/mcp --token-file /private/amb/http-token --json
uvx agent-memory-bridge verify --url http://127.0.0.1:8000/mcp --token-file /private/amb/http-token --json
```

Then connect clients with [remote_http_recipe.md](remote_http_recipe.md).
