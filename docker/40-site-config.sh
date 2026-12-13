#!/bin/sh
# Runs at container start-up. Turns the OFFER_* settings from .env (passed in by docker compose)
# into /tmp/site/config.js, served as /assets/config.js.
# A bad value never takes the site down: it is logged and the default is used.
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

cat > /tmp/site/config.js <<JS
// Generated at container start from .env. Do not edit here.
window.IDEATIONMAX_OFFER = {
  "discount": ${DISCOUNT},
  "endDate": "${END_DATE}",
  "end": "${END_DATE}T${END_TIME}:00${UTC_OFFSET}"
};
JS
echo "site-config: offer ${DISCOUNT}% off until ${END_DATE} ${END_TIME} (UTC${UTC_OFFSET})"
