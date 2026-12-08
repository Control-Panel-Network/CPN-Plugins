#!/usr/bin/env bash
# Optional read-only post-install check. No root privileges or credentials required.
set -euo pipefail

usage() {
    printf '%s\n' \
        'EmailThing companion: no mail service is installed by this package.' \
        'See to-do/README.md in the installed plugin folder for deployment requirements.' \
        'Usage: bash install-host.sh --check PWA_HTTPS_ORIGIN API_HTTPS_ORIGIN'
}

if (( $# == 0 )) || { (( $# == 1 )) && [[ $1 == --help ]]; }; then
    usage
    exit 0
fi
if (( $# != 3 )) || [[ $1 != --check ]]; then
    usage >&2
    exit 2
fi

# Accept a hostname and optional port, never credentials, path, query or fragment.
origin='^https://[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?(:[0-9]{1,5})?/?$'
for value in "$2" "$3"; do
    if ! [[ $value =~ $origin ]]; then
        printf '%s\n' 'Expected an HTTPS origin with a hostname and no credentials or path.' >&2
        exit 2
    fi
done
command -v curl >/dev/null || { printf '%s\n' 'The endpoint check requires curl.' >&2; exit 1; }

probe() {
    local role=$1 url=$2 status
    # Ignore user curlrc, discard bodies, verify TLS and do not follow redirects.
    if ! status=$(curl -q --silent --show-error --proto '=https' --connect-timeout 4 \
        --max-time 8 --retry 1 --retry-max-time 16 --output /dev/null \
        --write-out '%{http_code}' -- "$url"); then
        printf '%s: HTTPS request failed.\n' "$role" >&2
        return 1
    fi
    if [[ $status != 200 ]]; then
        printf '%s: expected HTTP 200, got %s.\n' "$role" "$status" >&2
        return 1
    fi
    printf '%s: HTTP 200.\n' "$role"
}

result=0
probe 'PWA /robots.txt' "${2%/}/robots.txt" || result=1
probe 'API /sitemap.json' "${3%/}/sitemap.json" || result=1
exit "$result"
