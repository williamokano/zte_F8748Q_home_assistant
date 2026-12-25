"""Constants."""

DOMAIN = "zte_f8748q"
CONF_NETWORKS = "networks"

# In minutes, 0 is off. Every refresh logs in, which gets in the way of others who
# use the router, and usually only Home Assistant switches these networks.
CONF_POLL_INTERVAL = "poll_interval"
DEFAULT_POLL_INTERVAL = 30
MAX_POLL_INTERVAL = 24 * 60
