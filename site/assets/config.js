// Site settings. This file is the fallback for previews without Docker.
// In the container it is replaced at start-up with the values from .env
// (OFFER_* and POLYDIAL_*), see docker/40-site-config.sh.
window.IDEATIONMAX_OFFER = {
  "discount": 50,
  "endDate": "2027-03-21",
  "end": "2027-03-21T23:59:00-04:00"
};
window.IDEATIONMAX_ASSISTANT = {
  "phone": "",
  "chat": false,
  "callback": false
};
