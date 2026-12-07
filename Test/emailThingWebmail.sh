#!/usr/bin/env bash
# Offline contract and checker tests. Invoke from any directory.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
python3 - <<'PY'
import json
from pathlib import Path
from xml.etree import ElementTree as ET

p = Path("emailThingWebmail")
entry = [e for e in json.loads(Path("catalog.json").read_bytes())["plugins"] if e["id"] == p.name]
assert entry == [{"id": p.name, "path": str(p)}]
m = json.loads((p / "cpn-plugin.json").read_text())
xml = ET.parse(p / "meta.xml")
assert m["id"] == p.name and xml.findtext("scope") == "host"
assert m["category"] == xml.findtext("type") == "Email"
for k in ("name", "version", "description", "author", "pricing"):
    assert m[k] == xml.findtext(k), k
assert m["uninstall_impacts"] == [x.text for x in xml.findall("uninstall_impact")]
assert (p / "to-do/README.md").is_file()
PY

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export CALLS="$tmp/calls"
cat > "$tmp/curl" <<'SH'
#!/usr/bin/env bash
set -eu
[[ $1 == -q ]]
printf '%s\n' "${!#}" >> "$CALLS"
case ${!#} in
    https://pwa.example/robots.txt) printf '%s' "${PWA_STATUS:-200}" ;;
    https://api.example/sitemap.json) [[ ${API_OFFLINE:-0} == 0 ]] || exit 7; printf '200' ;;
    *) exit 2 ;;
esac
SH
chmod +x "$tmp/curl"
export PATH="$tmp:$PATH"
checker=(bash "$root/emailThingWebmail/install-host.sh")
"${checker[@]}"
"${checker[@]}" --help
for bad in http://pwa.example https://user:pass@pwa.example 'https://pwa.example/?token=x'; do
    rc=0
    "${checker[@]}" --check https://api.example "$bad" || rc=$?
    [[ $rc == 2 ]]
done
[[ ! -e $CALLS ]]
args=(--check https://pwa.example/ https://api.example)
"${checker[@]}" "${args[@]}"
[[ $(wc -l < "$CALLS") == 2 ]]
for status in 302 503; do
    rc=0
    PWA_STATUS=$status "${checker[@]}" "${args[@]}" || rc=$?
    [[ $rc == 1 ]]
done
rc=0
API_OFFLINE=1 "${checker[@]}" "${args[@]}" || rc=$?
[[ $rc == 1 && $(wc -l < "$CALLS") == 8 ]]
printf '%s\n' 'EmailThing catalog and offline checker tests passed.'
