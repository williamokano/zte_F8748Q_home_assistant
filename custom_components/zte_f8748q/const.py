"""Constants."""

from datetime import timedelta

DOMAIN = "zte_f8748q"
CONF_NETWORKS = "networks"

# Every refresh logs in, which ends any open session in the router's web pages.
UPDATE_INTERVAL = timedelta(minutes=5)
