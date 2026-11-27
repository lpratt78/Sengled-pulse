DOMAIN = "sengled_pulse"

CONF_TRANSPORT = "transport"
CONF_MAC = "mac"
CONF_CHANNEL = "channel"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_POLL = "poll_interval"
CONF_IDLE = "idle_disconnect"

TRANSPORT_BT = "bluetooth"
TRANSPORT_TCP = "tcp"

DEFAULT_CHANNEL = 1
DEFAULT_PORT = 8888
DEFAULT_POLL = 60
DEFAULT_IDLE = 20  # seconds; 0 = keep connection open
CONF_LINK = "pulse_link"  # auto / on / off
