#!/bin/sh
# Runs at container start-up. Turns settings from .env (passed in by docker compose) into:
#   /tmp/site/config.js        served as /assets/config.js (offer + assistant settings for the pages)
#   /tmp/site/assistant.conf   nginx locations that proxy the assistant to PolyDial (only when configured)
# A bad value never takes the site down: it is logged and the default (or "off") is used.
set -eu
mkdir -p /tmp/site
warn() { echo "site-config: WARNING: $*" >&2; }

# ---------- Offer ----------
DISCOUNT="${OFFER_DISCOUNT:-50}"
END_DATE="${OFFER_END_DATE:-2027-03-21}"
END_TIME="${OFFER_END_TIME:-23:59}"
UTC_OFFSET="${OFFER_UTC_OFFSET:--04:00}"
echo "$DISCOUNT"   | grep -Eq '^[0-9]{1,2}$'                 || { warn "OFFER_DISCOUNT must be a whole number from 0 to 99 (got '$DISCOUNT'), using 50"; DISCOUNT=50; }
echo "$END_DATE"   | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'  || { warn "OFFER_END_DATE must look like 2027-03-21 (got '$END_DATE'), using 2027-03-21"; END_DATE=2027-03-21; }
echo "$END_TIME"   | grep -Eq '^[0-9]{2}:[0-9]{2}$'           || { warn "OFFER_END_TIME must look like 23:59 (got '$END_TIME'), using 23:59"; END_TIME=23:59; }
echo "$UTC_OFFSET" | grep -Eq '^[+-][0-9]{2}:[0-9]{2}$'       || { warn "OFFER_UTC_OFFSET must look like -04:00 (got '$UTC_OFFSET'), using -04:00"; UTC_OFFSET=-04:00; }

# ---------- PolyDial assistant ----------
PHONE="${POLYDIAL_AGENT_PHONE:-}"
CHAT_URL="${POLYDIAL_CHAT_URL:-}"
CALLBACK_URL="${POLYDIAL_CALLBACK_URL:-}"
API_KEY="${POLYDIAL_API_KEY:-}"
URL_RE='^https?://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._~/%-]*)?$'

if [ -n "$PHONE" ] && ! echo "$PHONE" | grep -Eq '^\+?[0-9 ().-]{7,25}$'; then warn "POLYDIAL_AGENT_PHONE looks wrong ('$PHONE'), call button off"; PHONE=""; fi
if [ -n "$CHAT_URL" ] && ! echo "$CHAT_URL" | grep -Eq "$URL_RE"; then warn "POLYDIAL_CHAT_URL is not a plain http(s) URL, text chat off"; CHAT_URL=""; fi
if [ -n "$CALLBACK_URL" ] && ! echo "$CALLBACK_URL" | grep -Eq "$URL_RE"; then warn "POLYDIAL_CALLBACK_URL is not a plain http(s) URL, call-back off"; CALLBACK_URL=""; fi
if [ -n "$API_KEY" ] && ! echo "$API_KEY" | grep -Eq '^[A-Za-z0-9._~+/=-]+$'; then warn "POLYDIAL_API_KEY has unexpected characters, not sent"; API_KEY=""; fi

CHAT=false; CALLBACK=false
: > /tmp/site/assistant.conf
proxy_block() { # $1 = path, $2 = upstream URL
  {
    echo "location = $1 {"
    echo "    limit_except POST { deny all; }"
    echo "    limit_req zone=assistant burst=10 nodelay;"
    echo "    limit_req_status 429;"
    echo "    client_max_body_size 16k;"
    echo "    resolver 127.0.0.11 valid=30s ipv6=off;"
    echo "    set \$assistant_upstream \"$2\";"
    echo "    proxy_pass \$assistant_upstream;"
    echo "    proxy_ssl_server_name on;"
    echo "    proxy_set_header X-Forwarded-For \$client_ip;"
    echo "    proxy_set_header Cookie \"\";"
    [ -n "$API_KEY" ] && echo "    proxy_set_header Authorization \"Bearer $API_KEY\";"
    echo "    proxy_connect_timeout 5s;"
    echo "    proxy_read_timeout 30s;"
    echo "    add_header Cache-Control \"no-store\" always;"
    echo "    add_header X-Content-Type-Options \"nosniff\" always;"
    echo "}"
  } >> /tmp/site/assistant.conf
}
[ -n "$CHAT_URL" ] && { proxy_block /assistant/chat "$CHAT_URL"; CHAT=true; }
[ -n "$CALLBACK_URL" ] && { proxy_block /assistant/callback "$CALLBACK_URL"; CALLBACK=true; }

cat > /tmp/site/config.js <<JS
// Generated at container start from .env. Do not edit here.
window.IDEATIONMAX_OFFER = {
  "discount": ${DISCOUNT},
  "endDate": "${END_DATE}",
  "end": "${END_DATE}T${END_TIME}:00${UTC_OFFSET}"
};
window.IDEATIONMAX_ASSISTANT = {
  "phone": "${PHONE}",
  "chat": ${CHAT},
  "callback": ${CALLBACK}
};
JS
echo "site-config: offer ${DISCOUNT}% off until ${END_DATE} ${END_TIME} (UTC${UTC_OFFSET}); assistant phone=${PHONE:-off} chat=${CHAT} callback=${CALLBACK}"
