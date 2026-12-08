"""Operator-side Compose model. No credentials in the Compose document."""
import re

REV = "8692d874448f9d4de524933d98079aff070d8fd8"
API_KEYS = ("DATABASE_URL REDIS_URL RPID RPID_ORIGIN EMAIL_AUTH_TOKEN EMAIL_SEND_URL "
            "EMAIL_DKIM_PRIVATE_KEY WEB_NOTIFICATIONS_PRIVATE_KEY S3_KEY_ID S3_SECRET_ACCESS_KEY "
            "S3_URL S3_BUCKET NEXT_PUBLIC_NOTIFICATIONS_PUBLIC_KEY ENCRYPT_SECRET SECRET_SPECIAL_TOKEN_YAY").split()


def hosts(web, api, mail):
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    for host in (web, api, mail):
        if not isinstance(host, str) or len(host) > 253 or not re.fullmatch(rf"(?:{label}\.)+[a-z]{{2,63}}", host):
            raise ValueError("Expected lowercase DNS hostnames without ports or paths.")
        if any(host == d or host.endswith("." + d) for d in ("emailthing.app", "emailthing.xyz", "emailthing.pages.dev")):
            raise ValueError("Use operator-owned domains.")
    if api == web:
        raise ValueError("PWA and API require distinct hostnames.")


def tailor(source, web, api, mail):
    """Local private build only. Replace compiled destinations, not just runtime env."""
    hosts(web, api, mail)
    roots = ["apps/api", "apps/pwa", "packages/const", "packages/emailthing", "cloudflare-workers", "scripts"]
    for root in roots:
        for path in (source / root).rglob("*"):
            if not path.is_file() or path.suffix not in {".ts", ".tsx", ".js", ".html", ".json", ".webmanifest"} and path.name not in {"_headers", "_redirects"}:
                continue
            text = path.read_text(encoding="utf-8")
            # Some receiving-worker examples send to the public frontend's API proxy.
            base = text.replace("https://emailthing.app/api/", "https://api.emailthing.app/api/")
            new = re.sub(r"(?:api\.|pwa\.)?emailthing\.app|emailthing\.xyz", lambda m: {
                "api.emailthing.app": api, "emailthing.xyz": mail,
            }.get(m[0], web), base)
            if new != text:
                path.write_text(new, encoding="utf-8")
    cors = source / "apps/api/src/routes/internal/tools.ts"
    text = cors.read_text()
    start, end = text.index("export const allowedOrigins"), text.index("export const getSession")
    cors.write_text(text[:start] + f'export const allowedOrigins = ["https://{web}"];\n'
                    'export const isValidOrigin = (origin: string) => allowedOrigins.includes(origin);\n\n' + text[end:])
    keys = source / "apps/api/src/utils/passkeys.ts"
    text = keys.read_text()
    start, end = text.index("const HOST_SETTINGS"), text.index("export async function")
    keys.write_text(text[:start] + f'const HOST_SETTINGS = {{ expectedOrigin: "https://{web}", expectedRPID: "{web}" }};\n\n' + text[end:])


def compose_model(root):
    def app(role, port):
        return {
            "build": {"context": str(root / "source"), "dockerfile": f"apps/{role}/Dockerfile"},
            "ports": [f"127.0.0.1:{port}:3000"], "restart": "unless-stopped",
            "init": True, "cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"],
            "environment": {"NODE_ENV": "production", "PORT": "3000"},
        }
    api, pwa = app("api", 18321), app("pwa", 18320)
    api["environment"].update(dict.fromkeys(API_KEYS))
    api["depends_on"] = {s: {"condition": "service_healthy"} for s in ("db", "redis")}
    api["networks"] = ["default", "data"]
    pwa["build"]["args"] = {"GIT_SHA": REV}
    schema = {"build": dict(api["build"], target="builder"), "profiles": ["tools"],
              "environment": ["DATABASE_URL"], "working_dir": "/app/packages/db", "networks": ["data"],
              "command": ["bun", "run", "drizzle-kit", "push", "--config=drizzle.config.ts"]}
    def health(test):
        return {"test": ["CMD"] + test, "interval": "3s", "timeout": "3s", "retries": 30}
    return {"services": {
        "pwa": pwa, "api": api, "schema": schema,
        "db": {"image": "postgres:16-alpine", "restart": "unless-stopped",
               "environment": {"POSTGRES_DB": "emailthing", "POSTGRES_PASSWORD": None},
               "networks": ["data"], "volumes": ["pg:/var/lib/postgresql/data"],
               "healthcheck": health(["pg_isready", "-U", "postgres", "-d", "emailthing"])},
        "redis": {"image": "redis:7-alpine", "restart": "unless-stopped", "networks": ["data"],
                  "volumes": ["cache:/data"], "healthcheck": health(["redis-cli", "ping"])},
    }, "volumes": {"pg": {}, "cache": {}}, "networks": {"default": {}, "data": {"internal": True}}}
