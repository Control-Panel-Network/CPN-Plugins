# Host EmailThing on a CPN server

Install **EmailThing (self-hosted webmail)** under **Host > Email**. Store installation copies the operator tools; it does not fetch applications, start containers or change existing mail or DNS. The explicit `--deploy` command builds and runs a separate React PWA, Bun API, PostgreSQL and Redis on the same host. It is not a Next.js deployment and does not use CPN accounts, Dovecot, SMTP logins or Maildirs. Use Tachyon or Roundcube for existing Host mailboxes.

## Deploy and create the first mailbox

Requires Linux, Git, Python 3.8+, PHP 7.4+ CLI with OpenSSL, Docker Engine with BuildKit/buildx and Docker Compose v2 with `up --wait`. Enable Docker at boot. Builds fetch public upstream source, images, locked Bun packages and public assets. No provider account is needed to start the application. Review upstream rights before building (see License).

Run as root, substituting **two distinct hostnames** you control and a separate mail domain you can use for testing. Do not select a domain already receiving Host mail.

```sh
cd "${CPN_DATA_DIR:-/var/lib/cpn}/host-plugins/emailThingWebmail"
bash install-host.sh --init webmail.example.org mail-api.example.org inbox.example.org
bash install-host.sh --deploy
bash install-host.sh --status
```

`--init` creates `/opt/cpn-emailthing/config.php` (root:root, 0600) with a random DB password, encryption and API tokens, and a fresh VAPID keypair. It never replaces existing keys. Source is fetched at the reviewed commit, adapted to the chosen hostnames (including login, API origin checks, passkeys and default mailbox addresses), and built locally. PostgreSQL schema creation runs only on an empty database. Re-running deploy preserves keys, existing accounts and volumes.

Create two HTTPS website vhosts with valid certificates. On each, add a **Web Server external app** and a **Proxy context** at `/` pointing to that app. For the PWA use address `127.0.0.1:18320`; for the API use `127.0.0.1:18321`. Apply/reload the server configuration. Both app containers listen internally on port 3000; neither PostgreSQL nor Redis publishes a port. Use the actual client IP from your trusted proxy, not a client-supplied forwarding header. The installer does not overwrite panel listeners, vhosts, firewall or MX.

Example OpenLiteSpeed vhost fragment for the PWA. For the API vhost change both references to `emailthing_api` and use port `18321`. Merge with the existing root context instead of defining it twice.

```text
extprocessor emailthing_pwa {
  type proxy
  address 127.0.0.1:18320
  maxConns 32
  initTimeout 60
  retryTimeout 0
}
context / {
  type proxy
  handler emailthing_pwa
  addDefaultCharset off
}
```

```sh
bash install-host.sh --check https://webmail.example.org https://mail-api.example.org
bash install-host.sh --invite
```

Open the one-time registration link from the private `/opt/cpn-emailthing/invite.url` in your browser. The URL is not printed or logged by the helper. Complete registration and sign in to the new mailbox. `--check` can also be used standalone for existing installations; HTTP 200 is a reachability check, not a mail-delivery test.

## Attach storage and mail delivery

- Attachments/raw messages: set `S3_URL`, `S3_BUCKET`, `S3_KEY_ID` and `S3_SECRET_ACCESS_KEY` in `config.php`. Create the private S3-compatible bucket and grant bucket-scoped object access. The endpoint must be reachable by the API and by browsers following signed download URLs. Without this, storage-backed operations are unavailable.
- Receiving: on the **separate mail domain**, configure Cloudflare Email Routing or an equivalent receiver that posts MIME messages to the API's `/api/v0/receive-email`. Use the deployment's adapted `/opt/cpn-emailthing/source/cloudflare-workers/receive-email.js` and set its `token` secret to a mailbox API token generated inside your self-hosted app. Check the destination origin before enabling the route. Do not point existing mailbox MX records at this stack.
- Sending: provision a compatible HTTPS sender and set `EMAIL_SEND_URL`. It must authenticate the generated `EMAIL_AUTH_TOKEN`, accept JSON fields `from`, `to`, `data` and relay the raw message. Upstream's historical sending worker is no longer functional. A plain SMTP hostname/password will not work. The upstream SPF check expects an `include:_spf.mx.<MAIL_DOMAIN>` record; publish the include target with **your sender's** authorized policy, not the public project's sending hosts. Configure DKIM for the actual sending domain and verify delivery/authentication with a test recipient.
- With no provider settings, the application starts but sender and object storage point at an unreachable container-loopback address. After configuring providers run `--deploy` again. Check text mail inbound/outbound and an attachment upload/download before routing real mail.

## Operations and removal

`--status` lists container states. `--stop` removes only this stack's containers and network; Docker volumes and `/opt/cpn-emailthing` remain. Re-run `--deploy` to resume. Back up `config.php`, a PostgreSQL dump and the external object bucket together before upgrades or moving hosts. Do not regenerate the encryption key or change the DB password without a coordinated migration. Docker administrators can inspect runtime environment variables; never share Docker inspect/Compose config output. A failed stage returns nonzero; correct the issue and re-run. Never reset a populated DB to repair a failed deployment.

Removing the Store plugin does **not** stop the stack or delete data; stop explicitly first if desired. Reinstall the plugin to manage a retained deployment. The optional profile site, public relay, public domain pool and upstream branding services are not deployed.

## License

The host helper, metadata, checker and this guide are MIT. No upstream code, logos, images or containers are redistributed in the catalog. Only explicit deploy fetches [RiskyMH/EmailThing at the reviewed revision](https://github.com/RiskyMH/EmailThing/tree/8692d874448f9d4de524933d98079aff070d8fd8). That revision has no repository-wide license declaration. Public source is not a grant of MIT rights: only build/operate a private deployment if the upstream terms or permission cover your use; obtain permission before redistributing source or images.
