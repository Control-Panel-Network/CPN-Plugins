#!/usr/bin/env python3
"""Root-only, explicit Linux host lifecycle. Never run on Store copy or removal."""
import fcntl
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from stack import REV, compose_model, hosts, tailor

ROOT = Path("/opt/cpn-emailthing")
MODULE = Path(__file__).resolve().parent
REPO = "https://github.com/RiskyMH/EmailThing.git"


def private(path, directory=False):
    s = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o077:
        raise ValueError(f"{path.name} must be root-owned and private.")


def put(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()


def init(args):
    hosts(*args)
    if (ROOT / "config.php").exists():
        raise ValueError("config.php exists; refusing to replace credentials.")
    data = subprocess.check_output(["php", str(MODULE / "config-init.php"), *args])
    put(ROOT / "config.php", data)
    print(f"Created private {ROOT}/config.php. Run --deploy to build and start.")


def load():
    path = ROOT / "config.php"
    private(path)
    config = json.loads(subprocess.check_output(["php", "-d", "display_errors=0", "-d", "log_errors=0", "-r",
                                                 "echo json_encode(require $argv[1], JSON_THROW_ON_ERROR);", str(path)]))
    web, api, mail = [config[k] for k in ("WEB_HOST", "API_HOST", "MAIL_DOMAIN")]
    hosts(web, api, mail)
    for k in ("EMAIL_SEND_URL", "S3_URL"):
        if config[k]:
            u = urlsplit(config[k])
            if u.scheme != "https" or not u.hostname or u.username or u.password or u.fragment:
                raise ValueError(f"{k} must be an HTTPS URL without userinfo or fragment.")
    if any(config[k] for k in ("S3_URL", "S3_KEY_ID", "S3_SECRET_ACCESS_KEY")) and not all(
        config[k] for k in ("S3_URL", "S3_BUCKET", "S3_KEY_ID", "S3_SECRET_ACCESS_KEY")
    ):
        raise ValueError("Incomplete S3 settings.")
    env = dict(config)
    # No provider configured: never contact upstream's mail sender or object store.
    for k in ("EMAIL_SEND_URL", "S3_URL"):
        env[k] = config[k] or "https://127.0.0.1:1"
    if not re.fullmatch(r"[a-f0-9]{64}", config["APP_DB_PASSWORD"]):
        raise ValueError("APP_DB_PASSWORD must be a generated 64-character hexadecimal value.")
    env.update(DATABASE_URL="postgres://emailthing:" + quote(config["APP_DB_PASSWORD"], safe="") + "@db/emailthing",
               REDIS_URL="redis://redis:6379", RPID=web, RPID_ORIGIN="https://" + web)
    return (web, api, mail), env


def source(domains):
    dest = ROOT / "source"
    stamp = json.dumps([REV, *domains])
    if dest.exists():
        if (dest / ".cpn-build").read_text() != stamp:
            raise ValueError("Source settings changed; stop, back up and move source/ aside before rebuilding.")
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        checkout = Path(temp) / "src"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        git = ["git", "-C", str(checkout)]
        subprocess.run(git + ["fetch", "--depth=1", REPO, REV], check=True)
        subprocess.run(git + ["checkout", "--detach", "-q", REV], check=True)
        if subprocess.check_output(git + ["rev-parse", "HEAD"]).decode().strip() != REV:
            raise ValueError("Unexpected upstream revision.")
        shutil.rmtree(checkout / ".git")
        tailor(checkout, *domains)
        (checkout / ".cpn-build").write_text(stamp)
        checkout.rename(dest)


def lifecycle(action):
    domains, settings = ((), {}) if action in ("--stop", "--status") else load()
    model = ROOT / "compose.json"
    put(model, json.dumps(compose_model(ROOT)).encode())
    command = ["docker", "compose", "--env-file", "/dev/null", "-p", "cpn-emailthing", "-f", str(model)]
    # Only Docker's execution environment and the settings expected by the model.
    env = {k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}
    env.update(settings)

    def run(*args, capture=False, private_output=False, stdin=None):
        # Schema introspection may print connection information: suppress its output.
        return subprocess.run(command + list(args), env=env, check=True, input=stdin,
                              stdout=subprocess.DEVNULL if private_output else subprocess.PIPE if capture else None,
                              stderr=subprocess.DEVNULL if private_output else None).stdout

    if action == "--status":
        run("ps", "--all")
    elif action == "--stop":
        run("down")  # Do not remove volumes.
    elif action == "--invite":
        body = run("exec", "-T", "api", "sh", "-ec",
                   'wget -qO- -T 10 --header "authorization: $SECRET_SPECIAL_TOKEN_YAY" http://127.0.0.1:3000/api/invite',
                   capture=True)
        if not body.startswith(f"https://{domains[0]}/register?invite=".encode()) or len(body) > 2048:
            raise ValueError("Local API could not issue an invite.")
        put(ROOT / "invite.url", body + b"\n")
        print("Private registration link saved to /opt/cpn-emailthing/invite.url (expires in 24 hours).")
    else:
        source(domains)
        run("build", "api", "pwa", "schema")
        run("up", "-d", "--wait", "--wait-timeout", "120", "db", "redis")
        def db(sql):
            return run("exec", "-T", "db", "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "emailthing",
                       "-Atc", sql, capture=True).strip()
        if db("SELECT count(*) FROM pg_roles WHERE rolname='emailthing'") == b"0":
            # Use a private stdin pipe, never a command-line password. Both
            # statements commit together. The API never receives a superuser login.
            secret = settings["APP_DB_PASSWORD"]
            sql = (f"BEGIN; CREATE ROLE emailthing LOGIN PASSWORD '{secret}'; "
                   "GRANT USAGE, CREATE ON SCHEMA public TO emailthing; COMMIT;")
            run("exec", "-T", "db", "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres",
                "-d", "emailthing", private_output=True, stdin=sql.encode())
        if db("SELECT count(*) FROM pg_tables WHERE schemaname='public'") == b"0":
            print("Initializing the EmailThing PostgreSQL schema from the pinned source.", flush=True)
            run("run", "--rm", "-T", "--no-deps", "schema", private_output=True)
        # Never push schema changes onto a nonempty DB on a routine deploy.
        db("SELECT id FROM users LIMIT 0; SELECT mailbox_id FROM mailboxes LIMIT 0; SELECT code FROM invite_codes LIMIT 0")
        # domains[2] is a validated DNS hostname; leave existing domain policy alone.
        db("INSERT INTO default_domains(id,domain,auth_key,available) VALUES "
           f"(left(md5(gen_random_uuid()::text),25),'{domains[2]}',gen_random_uuid()::text,true) "
           "ON CONFLICT DO NOTHING")
        run("up", "-d", "--wait", "--wait-timeout", "120", "api", "pwa")
        print(f"Proxy https://{domains[0]} to 127.0.0.1:18320 and https://{domains[1]} to 127.0.0.1:18321.")
        print("Application containers healthy. Mail transport, storage and public HTTPS are separate checks.")


def main(args):
    if not (len(args) == 4 and args[0] == "--init" or
            len(args) == 1 and args[0] in ("--deploy", "--stop", "--status", "--invite")):
        raise ValueError("Expected --init WEB_HOST API_HOST MAIL_DOMAIN, --deploy, --status, --invite or --stop.")
    if os.geteuid() != 0:
        raise ValueError("Host management requires root.")
    os.umask(0o077)
    if args[0] == "--init":
        ROOT.mkdir(mode=0o700, exist_ok=True)
    private(ROOT, directory=True)
    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args[0] == "--init":
            init(args[1:])
        else:
            lifecycle(args[0])


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except subprocess.CalledProcessError as e:
        sys.exit(f"EmailThing: {Path(e.cmd[0]).name} failed (exit {e.returncode}). Check the preceding stage; data was retained.")
    except (OSError, KeyError, ValueError, TypeError) as e:
        sys.exit(f"EmailThing: {e}")
