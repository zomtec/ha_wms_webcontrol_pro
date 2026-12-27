"""Constants for the WMS WebControl pro integration."""

from datetime import timedelta

DOMAIN = "wms_webcontrol_pro"
SUGGESTED_HOST = "webcontrol"

ATTRIBUTION = "Data provided by WMS WebControl pro API"
MANUFACTURER = "WAREMA Renkhoff SE"

# Option: minutes in which the hub and each destination are asked once, evenly
# spread. The hub is a radio gateway, a long interval keeps the radio traffic low.
CONF_POLL_INTERVAL = "poll_interval"
DEFAULT_POLL_INTERVAL = 30
MIN_POLL_INTERVAL_MINUTES = 1
# The poll success rate covers 24 hours, a longer interval leaves it without data.
MAX_POLL_INTERVAL_MINUTES = 1440
# Shortest time between two regular requests, for hubs with many destinations.
MIN_POLL_INTERVAL = timedelta(seconds=10)
# Time between two requests while a destination was not asked yet after the start.
STARTUP_POLL_INTERVAL = timedelta(seconds=15)
# A hub that did not answer is asked again after this many seconds.
RETRY_AFTER_FAILURE = 60.0
# Pause between two status requests to the hub. Requests after a scene or after
# commands for several destinations fall together and are spread by it.
STATUS_REQUEST_SPACING = 10.0

# Option: ask over the interface of the web page when the radio channel is busy.
CONF_WEB_INTERFACE_FALLBACK = "web_interface_fallback"
DEFAULT_WEB_INTERFACE_FALLBACK = False
ISSUE_TRACKER = "https://github.com/zomtec/ha_wms_webcontrol_pro/issues"

SERVICE_SET_COVER_POSITION_AND_TILT = "set_cover_position_and_tilt"

# How often the calculated position of a running drive is written.
TRAVEL_UPDATE_INTERVAL = timedelta(seconds=1)
ATTR_POSITION_SOURCE = "position_source"

BRIGHTNESS_SCALE = (1, 100)
