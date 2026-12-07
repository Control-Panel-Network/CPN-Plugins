# EmailThing companion for CPN

Install **EmailThing (external webmail)** from the Plugin Store with **Host** as the target and **Email** as the category. This copies the guide and checker to `$CPN_DATA_DIR/host-plugins/emailThingWebmail/` (normally `/var/lib/cpn/host-plugins/emailThingWebmail/`). It does not create a panel route, run a daemon, deploy containers or change mail delivery. Removing the plugin removes only the companion.

For an existing CPN mailbox, use Roundcube or Tachyon. Those clients sign in to the host mail service. EmailThing is a separate application: its React PWA syncs to a Bun API with its own users and stored messages. Installing this package neither imports Maildirs nor turns Dovecot or Postfix into an EmailThing backend.

## Connecting a separately operated deployment

1. Review the [upstream project](https://github.com/RiskyMH/EmailThing/tree/8692d874448f9d4de524933d98079aff070d8fd8) and its [Compose configuration](https://github.com/RiskyMH/EmailThing/blob/8692d874448f9d4de524933d98079aff070d8fd8/docker-compose.yml). It defines PWA and API services, not an entire mail stack. The API configuration references PostgreSQL, Redis, S3-compatible storage, signing/encryption keys and a sending endpoint. These are not supplied by this plugin.
2. Before connecting mail, configure the [application origins](https://github.com/RiskyMH/EmailThing/blob/8692d874448f9d4de524933d98079aff070d8fd8/packages/const/urls.ts) and check the receiving worker's destination. Upstream code references the public EmailThing domains. Use your own HTTPS endpoints and test with a separate mail domain; do not replace MX records for existing Host mail.
3. Configure and test inbound routing separately. The [upstream worker guide](https://github.com/RiskyMH/EmailThing/tree/8692d874448f9d4de524933d98079aff070d8fd8/cloudflare-workers) describes Cloudflare Email Routing and an authenticated worker. For outbound mail the API expects a compatible HTTP sender (`EMAIL_SEND_URL`); upstream marks its old sending worker as no longer functional. An SMTP hostname and password are not a substitute. Keep deployment credentials outside the catalog.
4. From the installed plugin folder, run `bash install-host.sh --check https://webmail.example.org https://mail-api.example.org`, substituting your actual origins. No root access, API keys or mailbox login are needed. The checker requests the two health paths used in upstream Compose, requires valid TLS and HTTP 200 on each, and exits nonzero on failure. It checks HTTP reachability only. Verify sign-in and actual sending and receiving separately using a test account.

## License

The CPN metadata, checker and this guide are covered by the catalog's MIT license. No upstream code, logos, images or containers are included. The reviewed upstream revision does not declare a repository-wide license; do not assume MIT or AGPL rights for the application. Clarify terms with upstream before redistributing it.
