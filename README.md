# WMS WebControl pro for Home Assistant

[![License](https://img.shields.io/github/license/zomtec/ha_wms_webcontrol_pro)](https://github.com/zomtec/ha_wms_webcontrol_pro/blob/main/LICENSE)
[![Release](https://img.shields.io/github/v/release/zomtec/ha_wms_webcontrol_pro)](https://github.com/zomtec/ha_wms_webcontrol_pro/releases)
[![Commit activity](https://img.shields.io/github/commit-activity/y/zomtec/ha_wms_webcontrol_pro?style=flat-square)](https://github.com/zomtec/ha_wms_webcontrol_pro/commits)
[![Home Assistant Marketplace](https://img.shields.io/badge/Home%20Assistant-Marketplace-41BDF5?style=flat-square)](https://www.home-assistant.io/integrations/marketplace/)

Custom integration (HACS) for the [Warema](https://www.warema.com) WMS WebControl pro
gateway. The gateway connects the WMS radio system of Warema (awnings, roller shutters,
blinds, lights and other components) to the network. This integration controls these
components from Home Assistant through the local API of the gateway, without a cloud.

The integration uses the library
[`pywmswebcontrolpro`](https://github.com/zomtec/pywmswebcontrolpro). All device logic
lives in the library, the integration only maps it to Home Assistant entities.

## Breaking changes

> [!WARNING]
> **After version 0.8.0, open and closed are swapped for awnings**, like in the core
> integration. `cover.open_cover` now **extends** an awning, `cover.close_cover`
> retracts it, and position 100 is fully extended. Check your wind, rain and frost
> automations, scenes, target positions and triggers before you rely on them. An
> automation that retracted an awning with `cover.open_cover` now extends it. Details
> are under [Covers](#covers).

## Disclaimer

This is an independent community project and is not affiliated with, endorsed by, or sponsored by Warema Renkhoff SE, the manufacturer of the WMS WebControl pro. Warema, WMS and related product names are trademarks of their respective owners.

## Why this integration exists next to the core integration

Home Assistant Core has an integration for the same gateway, `wmspro`. This integration
is a continuation of it with a different focus:

- **Less radio traffic.** The core integration asks every component for its status every
  10 to 15 seconds. This integration asks rarely and once after each command, see
  [Data updates](#data-updates).
- **A position while the cover moves.** The gateway reports no position during a drive.
  This integration calculates it from configurable travel times, also for the valance
  of an awning.
- **Devices are controlled only through Home Assistant.** The integration assumes that
  the Warema WMS devices are controlled exclusively through Home Assistant. The state is
  read back from the gateway only very rarely, because a status request (`getStatus`)
  often fails with an error, see [Known limitations](#known-limitations). The shown state
  therefore comes from the commands that Home Assistant sent. Changes made with a wall
  transmitter or another app are not noticed reliably.

The last two points are the reason why these changes would most likely not be accepted
in the core integration. They contradict a principle of Home Assistant: the controlled
device determines its current state and Home Assistant only takes it over. That way the
state is always correct, even when a device is controlled from several sources. This
integration works the other way round, the shown state comes from the commands and the
calculation, and the gateway cannot deliver the state reliably enough to do it differently.

Both integrations can be installed at the same time, but only one of them should control
a gateway.

## Requirements

- Home Assistant 2026.12.0 or newer.
- A WMS WebControl pro reachable from Home Assistant by host name or IP address.
- The domain is `wms_webcontrol_pro`. It can be installed next to the core
  integration [`wmspro`](https://github.com/home-assistant/core/tree/dev/homeassistant/components/wmspro), but both must never control the same gateway at the same time.

## Supported devices and functions

The integration supports the gateway with all components that it announces with one of
these functions:

- awnings, valances, roller shutters, blinds and slat drives (with and without tilt)
- switchable lights, dimmers and loads
- scenes of the gateway
- the identify function of components that offer it

Other functions of a component, for example sensors, are not supported. Which entities
a component gets is described in [Entities](#entities).

## Use cases

- Open, close and position awnings, shutters and blinds from the dashboard, with the
  slats of blinds tilted separately.
- Shade a room automatically by sun, temperature or time.
- Switch the lights and loads that are connected to the WMS system.
- Start the scenes that are configured in the gateway.

## Installation

### Marketplace

The integration is installed from the Home Assistant Marketplace (formerly HACS). It is
not part of the default catalog yet, so the repository has to be added as a custom
repository first.

[![Open your Home Assistant instance and open this repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=zomtec&repository=ha_wms_webcontrol_pro&category=integration)

1. Click the button above, or add `https://github.com/zomtec/ha_wms_webcontrol_pro` as a
   custom repository of type *Integration*.
2. Search for *WMS WebControl pro*, choose *Download* and confirm.
3. Restart Home Assistant if asked.
4. Continue with [Set up the integration](#set-up-the-integration).

Updates appear under *Settings, Updates*.

### Manual installation

Copy the folder `custom_components/wms_webcontrol_pro` of this repository into the
`custom_components` folder of your Home Assistant configuration and restart Home
Assistant.

## Set up the integration

[![Open your Home Assistant instance and start setting up the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wms_webcontrol_pro)

1. Click the button above, or go to *Settings, Devices & services, Add integration* and
   search for *WMS WebControl pro*.
2. Enter the host name or IP address of the gateway. The setup checks that the gateway
   answers.
3. Finish the dialog. The gateway and its components appear as devices.

### Installation parameters

| Parameter | Description |
| --- | --- |
| Host | Host name or IP address of the WMS WebControl pro, `webcontrol` is suggested. |

A gateway that is set up once cannot be set up a second time.

### Options

| Option | Description |
| --- | --- |
| Use the web interface when the radio channel is busy | Asks a blind for its status once more over the interface of the web page of the gateway, off by default. Also reads the rotation limits of the slats there. See [Radio channel busy](#radio-channel-busy) and [Slat rotation](#slat-rotation). |
| Polling interval | Time in which the gateway and each destination are asked once, from 1 to 1440 minutes, 30 by default. A shorter time means more radio traffic. See [Data updates](#data-updates). |

All other settings (travel times, rotation limits) are number entities. With the web
interface turned on, the rotation limits have none.

A changed option reloads the integration. *Last successful poll* and *Last answer time*
are then unknown until the next answer.

To change the host later, use *Reconfigure* in the menu of the entry. The setup refuses
a gateway that has none of the components and rooms of the entry.

The API of the gateway has no serial number. A gateway that was set up by hand is
therefore recognized by its components and rooms, a gateway found by DHCP also by its
MAC address.

### Discovery

A gateway is found by DHCP (MAC address prefix `0023D5`) and shown as *Discovered* in
*Settings, Devices & services*. Choose *Add* to set it up. If the gateway is already set
up with an IP address and gets a new one, the host of the entry is updated. A host name
stays as it is.

### Removal

1. Go to *Settings, Devices & services*, open *WMS WebControl pro* and choose *Delete*
   in the menu of the entry. The devices and entities are removed and the stored data
   (see [Stored data](#stored-data)) is deleted.
2. Remove the integration in the Marketplace (or HACS) if it is not needed any more.

## Entities

The gateway is a device of its own. Each destination of the gateway (a drive, a light,
a load) is a device that is connected to it.

| Platform | Entities |
| --- | --- |
| Cover | Awning, valance, roller shutter or blind, slat drive and slat drive with tilt |
| Number | Travel times, slat turn times, rotation limits and rotation of slat drives |
| Button | Identify, reset of the rotation limits |
| Light | Switchable lights and dimmers |
| Switch | Loads |
| Scene | Scenes of the gateway, attached to the device of their room, without a room to the gateway |
| Binary sensor | Connectivity of the gateway, problem of each destination |
| Sensor | Polling statistics of the gateway and of each destination, missed drives of each cover |

An awning with a valance has two covers, one for each drive, the second one is named
*Valance*. The valance has its own travel times. A stop of either cover stops both, and
a command to one of them sends a running drive of the other again. This is an
assumption of the library that has not been tested on a hub; please open an issue if
your awning and valance behave differently.

### Diagnostic entities

The device of the gateway has three diagnostic entities:

- *Connectivity* is on while the gateway answers the regular requests. A gateway that
  does not answer is asked again every minute.
- *Poll success rate* is the share of the status requests of the last 24 hours that
  delivered data, over all destinations.
- *Last successful poll* is the time of the last status request that delivered data.

Each destination has a *Problem* sensor. It is on while the gateway reports a blocked
drive or a heartbeat error for the component, the attributes `blocking` and
`heartbeat_error` tell which one. It is unknown until the gateway reported one of them.
The other entities of the component stay usable, commands such as *Stop* are sent as
usual. A reported problem is checked again after 1, 5 and 15 minutes, then with the
regular requests only. Status requests after commands count as these extra checks, so
after some commands the end of a problem may only show with the next regular request,
up to one [polling interval](#options) later.

The *Identify* button of a component that offers it is a diagnostic entity as well.

Each destination has its own *Poll success rate* and *Last successful poll*, and in
addition *Last answer time*: the time the gateway took to answer the last status
request for this destination, whatever the answer was. Its history shows how the
radio path to a component behaves over time. It is unknown when the gateway did not
answer at all. These sensors are disabled by default, enable them to look into radio
problems of one component. A request counts as not successful when the radio channel
was busy, the gateway had no data for the destination or did not answer. The
success rate covers the last 24 hours, also across a restart of Home Assistant. The
other statistics start again with every restart. All of them stay available while the
gateway does not answer.

Each destination with a cover has the sensor *Missed drives*, enabled by default. It
counts the drives of the last 30 days after which the next status shows that nothing has
moved, neither the position nor the slats. The log then contains a warning and the
diagnostics list the last 20 of them. The drive is not repeated. A drive that a wind
alarm blocks looks the same and is counted as well. Only drives of 10 % or more from a
measured position are checked, and only if a status follows within five minutes. The
count goes on after a restart of Home Assistant and falls when a drive is older than 30
days.

### Covers

Position 0 is closed and 100 is open. The gateway does not report a position while a
drive is running, so the integration calculates the position from the travel times
while the drive runs and takes the measured position from the gateway afterwards. The
attribute `position_source` shows where the position comes from (`measured`,
`calculated` or `restored`).

Without travel times the target position is shown at once and checked later. Set the
travel times for a smooth position display and for the opening and closing states.

**Awnings:** for an awning, *open* (position 100) is the extended awning and *closed*
(position 0) the retracted one. `cover.open_cover` extends it, `cover.close_cover`
retracts it, and the position is the percentage of the gateway. Valances, roller
shutters and blinds count the other way round, their position 100 is fully up. The
gateway has one type for all awnings, so a vertical awning follows the same rule. This
rests on the gateway counting a retracted awning as 0 %, as
[reported by users](https://github.com/home-assistant/core/issues/197393) of the
WebControl pro app. No Warema document confirms it, and it has not been verified with
this integration on an awning. Test both directions on your awning before you rely on
an automation to protect it from wind or rain.

Up to version 0.8.0 awnings were shown the other way round, see
[Breaking changes](#breaking-changes). The core integration
`wmspro` [changes to the same direction](https://github.com/home-assistant/core/pull/197432),
versions of Home Assistant without that change still show awnings the other way round.

Covers with tilt (slat drive with rotation) support the tilt position. Tilt 100 is the
minimum rotation and tilt 0 the maximum rotation, see [Slat rotation](#slat-rotation).
Opening or closing such a cover also turns the slats to that end, like the WMS
WebControl pro does, unless a tilt was set just before. The rotation of the hub is the slat angle in degrees, 0 is
horizontal.

- *Open tilt* turns the slats horizontal (rotation 0), which lets the most light
  through and is tilt 50 with the limits -75 and 75. If 0 lies outside the limits, the
  limit closest to 0 is open.
- *Close tilt* turns the slats to the end where they lie the flattest, the largest
  absolute rotation. With equal ends, such as -75 and 75, both count as closed and the
  slats close at the maximum rotation (tilt 0), like the WMS WebControl pro does. A slat
  roof with uneven limits, such as -100 and 50, closes at one end only.
- From Home Assistant 2026.12 on, the cover reports this as the attributes
  `open_tilt_position`, `closed_tilt_positions`, `tilt_start_angle` (the slat angle at
  tilt 0) and `tilt_end_angle` (at tilt 100). They follow the rotation limits in use.
  *Toggle tilt*, scenes and, in later releases, the frontend and voice assistants use
  them.

*Stop tilt* sends the same stop command as *Stop*: the hub has one stop for the drive
and the rotation of a destination. It helps with slat roofs, which turn slowly. A status
request 2 seconds later shows where the slats stopped. A cover whose destination has no
stop command offers neither *Stop* nor *Stop tilt*.

### Drive and tilt one after the other

The gateway runs only the last command of a component: a tilt sent while a blind
drives would stop the blind. The integration therefore sends the tilt together with the
running drive, so the blind drives on and turns its slats at the end. This makes scenes
and automations that set the position and then the tilt work without a special action.

- A command counts as running while the calculated drive or turn of the slats runs and
  up to 0.5 seconds after it. Without travel or turn times it counts as running up to
  0.5 seconds after the gateway accepted it.
- A tilt during a drive is sent with the drive to its target.
- A drive while a tilt runs sends the tilt again. This also applies to *Open* and
  *Close*, which otherwise turn the slats to the end like the WMS WebControl pro does.
- A new position during a drive with a tilt keeps that tilt.
- After *Stop* nothing is repeated.

Each of these cases sends a second command to the gateway, no more. A drive started
with a wall switch or the WMS app is not known and not taken along.

While a blind drives, its tilt shows where the drive turns the slats. A drive has two
parts: one motor drives the blind and turns the slats, so the slats turn to the end of
the direction while the blind drives (tilt 100 up, tilt 0 down), and at the target they
turn to the tilt that was sent. Without one the motor turns them back to the tilt they
had before the drive, also when the drive was changed while it ran. A tilt alone turns
over time as well. *Stop* leaves position and tilt where they are. The status request
after a command comes 2 seconds after the whole movement, so it does not catch the slats
while they turn.

### Travel times

Every drive action has two number entities, *Opening time* and *Closing time* (in the
configuration category). They hold the time of a full drive in seconds, 0 means unknown.
Measure the time of a full drive with a stopwatch and enter it. The values are stored by
the library. For an awning, *Opening time* is the time to extend it and *Closing time*
the time to retract it.

Slat drives with rotation also have *Slat turn time when opening* and *Slat turn time
when closing*, the time in seconds the slats take for a full turn to the minimum and to
the maximum rotation, like the two turn times in the device settings of the hub, in
steps of 0.1 seconds. Both are 1.6 seconds by default. A smaller turn takes its share of
the time of its direction, 0 turns the slats at once.

### Slat rotation

The slat drives with rotation have the number entities *Minimum rotation* and *Maximum
rotation* and the button *Reset rotation range*, unless the option *Use the web interface
when the radio channel is busy* is turned on.

**Firmware bug of the gateway:** the WMS WebControl pro reports the rotation limits of
slat drives as -127 and 127, but the drives turn from -75 to 75. With the reported
limits closed slats would be shown as 21 % open. Warema knows the bug, a fixed firmware
has not been announced.

The library `pywmswebcontrolpro` works around it, the integration only shows the result:

- While the gateway reports exactly -127 and 127, the limits are -75 and 75. The number
  entities show the limits that the cover really uses.
- A rotation that is measured beyond the limits widens them.
- A limit that is set in a number entity is stored and used at once. The button returns
  to -75 and 75.
- A limit that was widened by a measurement is stored like a limit that was set, the
  two cannot be told apart. The button removes both.
- The rotation that is sent is a whole number within the limits.

The workaround ends by itself when a firmware reports other limits, and will then be
removed from the library. Limits that were set or learned before still apply, press
*Reset rotation range* to remove them.

With the option *Use the web interface when the radio channel is busy* the limits do not
have to be set. The web interface of the gateway has the real ones:

- The three entities are removed. They come back when the option is turned off.
- The limits are read in the background after the option is turned on and after each
  start. They replace the limits that were set or learned and are stored like them, so
  they also apply while the web interface does not answer, and after the option is
  turned off again.
- Until they are read for the first time, or if the gateway stores no usable limits, the
  limits stay as they are.
- A device with several drives gets the limits of its first drive.

## Actions

### `wms_webcontrol_pro.set_cover_position_and_tilt`

Moves a slat drive and its tilt to the target values with one request. Position and
tilt one after the other work as well (see
[Drive and tilt one after the other](#drive-and-tilt-one-after-the-other)), this action
needs only one command and does not depend on travel times or timing. Fields:
`position` and `tilt_position`, both 0 to 100.

## Data updates


The gateway is a radio gateway, every status request puts traffic on the radio channel.
One coordinator per gateway therefore asks each destination only rarely, every 30
minutes unless another [polling interval](#options) is set.

The gateway handles one radio job at a time. While a cover drives, no component is asked
for its status, the position is calculated. A request that is due waits for the end of
the drive, or two minutes after a drive without a travel time and after a scene.
Commands do not wait for it. A drive that was started with a wall transmitter is not
known and holds nothing back.

If the gateway delivers no status after a command to a cover, it is asked once more after
about a minute. A new command to the cover replaces this request. If that fails as well,
the next regular request confirms the position.

The regular requests never come in a burst. The polling interval is shared evenly by the
gateway (its configuration) and the destinations, and each time one of them is asked,
the one whose last request is the longest ago. With six destinations and an
interval of 30 minutes a request is sent every 4 minutes and 17 seconds. The time
between two requests is never shorter than 10 seconds. A destination that was asked
after a command takes its next turn last, and one that is driving or about to be asked
is left out. The device of a destination that is disabled in Home Assistant is not asked
at all.

The setup only reads the configuration. After it every destination is asked once,
one every 15 seconds, until then a cover shows its stored position. Status requests
that fall together, for example after a scene or after commands for several
destinations, are sent 10 seconds apart.

After a command
the integration asks the affected destination once for its status: after the calculated
drive time for covers, after a few seconds for lights, switches and the rotation. If a
cover reports a position that differs from the calculated one, it is asked again up to
three times in a 30 seconds interval. The awning and the valance of one destination
each get their own request after a command; a deviation of either is asked again with
one request for both. A new command replaces a pending repeated request. The library
takes the status over itself, so the position stays current also while a cover entity
is disabled.

The status is also asked after a command that failed or that Home Assistant cancelled,
for example when a script is stopped, because the gateway may still have run it. After a
failed or cancelled scene every component is asked, as after a successful one.

### Radio channel busy

A status request that the gateway answers with "radio busy" is not repeated. With the
option *Use the web interface when the radio channel is busy* the integration asks once
over the interface of the web page of the gateway instead, only for blinds. This gets an
answer far more often, above all for blinds that are reached through another device. It
only reads the position and the rotation, commands always use the official API. The
*Poll success rate* counts such an answer as a success, the diagnostics show how many
there were.

The option is off by default. After you turn it on, the key of this interface is read
from the web page of the gateway in the background, which takes about 25 seconds, and
stored. It is only read again when it does not work any more, for example after a
firmware update.

This interface is not documented and a firmware update can change it. If it rejects
three requests in a row or its answers are not understood, also with a key that was
read again, a notice under *Settings > Repairs* explains how to report it. The
integration goes on without it, and the notice disappears once it works again. Turn
the option off to stop using the interface.

### Ask at once

The action `homeassistant.update_entity` asks for the status, during a drive after its
end. Use it to get the state after an operation with a wall transmitter or the WMS app,
for example in an automation:

```yaml
triggers:
  - trigger: time
    at: "08:00:00"
actions:
  - action: homeassistant.update_entity
    target:
      entity_id: cover.living_room_blind
```

Every call costs radio time, so do not call it in a short cycle. An entity of a
component asks that component, several entities of one component in one call send one
request. If the radio channel is busy, nothing is reported and the known state stays.
An entity of the gateway runs the next regular request instead, a scene sends nothing.
While the gateway is known to be unreachable, the action asks the gateway and not the
component, so the entities are back as soon as it answers.

The gateway does not tell which components a scene moves or for how long. Two minutes
after a scene every destination is asked once.

A command that the gateway rejects, for example because the radio channel is busy, or
does not answer is reported as an error of the action. It is not sent again.

If a single request for the configuration fails, the known configuration stays in use.
The entities only become unavailable when the gateway does not answer at all, it is
then asked again every minute. A status request that fails is followed by a ping, so
a gateway that stopped answering is noticed with the next request.

The library counts the results per destination and logs a warning only if a destination
stays silent for a long time. The counters are part of the diagnostics download,
separately for regular requests and requests after a command, together with the state
of the regular requests (interval, next target and the time since the last request
for each target). The success rate, the time of the last successful request and the
last answer time are also shown by [diagnostic entities](#diagnostic-entities). The
host is redacted in the diagnostics.

## Examples

Move a blind and tilt its slats with one request:

```yaml
actions:
  - action: wms_webcontrol_pro.set_cover_position_and_tilt
    target:
      entity_id: cover.living_room_blind
    data:
      position: 60
      tilt_position: 30
```

Raise a slat blind when the wind picks up, with your own wind sensor and limit:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.wind_speed
    above: 40
actions:
  - action: cover.open_cover
    target:
      entity_id: cover.living_room_blind
```

This does not replace the wind protection of the Warema system: a command can fail, for
example when the radio channel is busy, and is not sent again. For awnings read
[Covers](#covers) first.

## Known limitations

- The gateway reports no position while a drive is running. Changes that are made
  outside Home Assistant, for example with a wall transmitter, are noticed with the
  next status request, the regular request is made once per polling interval (30
  minutes by default). See
  [Data updates](#data-updates) for how to ask at once.
- The radio channel can be busy. If the web interface has no answer either, the
  position is checked again after the next command or the next regular request.
- Without travel times the position of a moving cover is not shown. The target position
  is shown at once.
- Only one Home Assistant integration should control a gateway. Do not set up the gateway
  with this integration and with the core integration `wmspro` at the same time.
- The configuration of the gateway is read again once per polling interval. New components then
  get their entities. A component or scene that the gateway no longer reports loses its
  entities at once and its device when the next reading confirms it, so one incomplete
  answer deletes nothing. A component that is renamed in the gateway keeps its
  entities and entity ids, its device takes over the new name unless the device was
  renamed in Home Assistant. Changed functions of a known component and renamed scenes
  and rooms are not taken over, reload the integration for that.
- The gateway offers its API only over HTTP without authentication. Run it in a
  trusted network.
- After a scene the state of the components is unknown for up to two minutes, and up
  to a minute longer for the last of several components.
- After a restart the measured state of the components arrives within the first
  minutes, one component every 15 seconds.

## Troubleshooting

- **Setup fails with "Failed to connect":** check the host name or IP address and that
  the gateway is reachable from Home Assistant. Open `http://<host>/control` in a browser.
- **A cover shows the wrong position:** enter the travel times of the drive. The next status
  request corrects the position. A cover that moved on its own
  is asked again up to three times.
- **A destination shows a problem:** the gateway reports a heartbeat error or a blocked
  drive for it, for example when the component is out of radio range. The diagnostics
  show how often each destination answered, was busy or failed, the sensors *Poll
  success rate* and *Last successful poll* of the device show it over time.
- **An action fails with "rejected the command":** the gateway did not send the
  command, usually because the radio channel was busy. Repeat the action.
- **Download the diagnostics** in *Settings, Devices & services* with *Download
  diagnostics* when you report a problem. The host is redacted.
- **Debug logs:** add this to `configuration.yaml` and restart:

  ```yaml
  logger:
    logs:
      custom_components.wms_webcontrol_pro: debug
      pywmswebcontrolpro: debug
  ```

## Stored data

The library stores its data in the directory `.storage/wms_webcontrol_pro-<entry id>/`.
Each device has a directory of its own there, named by the id of its destination, with
two files: `settings.json` holds the travel times and the rotation limits that were set
or learned, `state.json` the last known percentage and rotation of the cover, in the
values of the gateway. A device without such data has no directory. The file
`web_interface.json` next to these directories holds the key of the web interface of the
gateway. The whole directory is removed when the config entry is removed.

## Acknowledgments

This integration was created with substantial assistance from Claude, an AI assistant by Anthropic.

## Origin and license

The integration is derived from the [`wmspro`](https://github.com/home-assistant/core/tree/dev/homeassistant/components/wmspro) integration of Home Assistant Core by
Marc Hoersken and licensed under the Apache License 2.0, see [LICENSE](LICENSE).

## Development

```bash
python -m pip install uv
uv pip install -r requirements_lint.txt -r requirements_test.txt --override requirements_test_override.txt
ruff check . && ruff format --check . && mypy
python -m pytest
```

The tests run on Home Assistant 2026.12, which brings the tilt model. The test
package `pytest-homeassistant-custom-component` still pins 2026.10, so
`requirements_test_override.txt` replaces that pin and `tests/ha_compat.py` adapts the
test package. Both go away with a test package for 2026.12.

Between two releases of the library, `requirements_test_override.txt` also installs the
library from its `master` branch, so changes in both repositories are tested together.
`manifest.json` keeps the released version until the next release of the library. Such a
change needs a `## Unreleased` section in `CHANGELOG.md`, a test rejects the library from
git under a version heading.

The manifest pins the exact version of the library.

## Release

Changes are collected in `CHANGELOG.md` under `## Unreleased`. To release, a pull
request renames that heading to the version, such as `## 1.2.3`, or `## 1.2.3pre1` for
a pre-release, and sets the same version in `manifest.json`. A final release after
pre-releases gets the complete list of changes. A new version of the library is released
first, then the pin follows here.

After the merge into `main`, the workflow `release.yml` sees that there is no tag for
the newest version, runs the validation of the repository and creates the tag and the
GitHub release with `wms_webcontrol_pro.zip` and the changelog section as text. HACS
offers it from there. Do not create tags or releases by hand. A merge that leaves a
released version or `## Unreleased` on top releases nothing. If a run fails, re-run its
failed jobs.
