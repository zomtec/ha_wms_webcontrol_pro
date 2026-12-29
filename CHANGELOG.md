# Changelog

## 1.3.0pre4

Changed:

- *Missed drives* goes on after a restart and only counts the drives of the last 30 days,
  so the value can fall. The state class is now `measurement` instead of
  `total_increasing`. The count starts at 0 once with this update.
- *Poll success rate* goes on after a restart, it still covers the last 24 hours. The
  other polling statistics start again as before.
- Requires `pywmswebcontrolpro` 1.3.0rc3.

## 1.3.0pre3

Added:

- New option *Polling interval*: the time in which the gateway and each destination are
  asked once, from 1 to 1440 minutes. The default stays at 30 minutes.

## 1.3.0pre2

Added:

- A missing confirmation after a command to a cover is asked for once more after about a
  minute, instead of only with the next regular request up to 30 minutes later. A new
  command replaces this request.
- New diagnostic sensor *Missed drives* for each destination with a cover. It counts the
  drives after which nothing has moved, neither the position nor the slats. Each one is
  also logged as a warning and listed in the diagnostics. The drive is not repeated. It
  was part of 1.3.0pre1 but not of 1.2.0.

Changed:

- Requires `pywmswebcontrolpro` 1.3.0rc2.

## 1.2.0

Changed:

- With the option *Use the web interface when the radio channel is busy* the rotation
  limits of the slats are read from the web interface of the gateway and stored. The
  entities *Minimum rotation*, *Maximum rotation* and *Reset rotation range* are removed
  while the option is turned on. Limits that were set before are replaced.
  Automations and scripts that use these entities have to be adapted.
- Requires `pywmswebcontrolpro` 1.2.0.

## 1.1.0

Added:

- New option *Use the web interface when the radio channel is busy*, off by default. A
  blind whose status request is answered with radio busy is then asked once more over
  the interface of the web page of the gateway, which gets an answer far more often. It
  only reads, commands are not affected. The key of this interface is read from the
  gateway once in the background after the option is turned on, and again when a
  firmware update has changed it.
- A repair issue tells when this interface does not work any more, also with a key that
  was read again, and how to report it.

Changed:

- Requires `pywmswebcontrolpro` 1.1.0.
- No status is requested from any component while a cover drives. The request waits for
  the end of the calculated drive, or two minutes after a drive without a travel time
  and after a scene.

## 1.0.0

First stable version. It contains all changes since 0.8.0, from now on the versions
follow semantic versioning.

Breaking changes:

- **Open and closed are swapped for awnings.** Open now means extended. Check your wind,
  rain and frost automations before you rely on them. `cover.open_cover` extends and
  `cover.close_cover` retracts, position 100 is fully extended, and *opening* and
  *closing* follow. This is the direction of the core integration after
  [home-assistant/core#197432](https://github.com/home-assistant/core/pull/197432). An
  automation that retracted an awning with `cover.open_cover` now extends it. Check
  scenes, target positions, state triggers, dashboards and voice commands as well.
  Valances, roller shutters and blinds are unchanged. The new direction has not been
  tested on a real awning.
- *Opening time* of an awning is the time to extend and *Closing time* the time to
  retract. The stored times stay correct, their values swap places between the two
  entities.
- A heartbeat error or a blocked drive that the gateway reports no longer makes the
  entities of a component unavailable, so it can be operated and stopped meanwhile. A new
  diagnostic binary sensor *Problem* for each component shows the fault. Automations
  that reacted to the entities becoming *unavailable* have to use this sensor. A
  reported problem is checked again after 1, 5 and 15 minutes.
- The *Identify* button is a diagnostic entity. It moves to the diagnostic section of
  the device page, and actions that target a device or an area no longer press it.
  Name the entity itself to press it. The core integration plans the same in
  [home-assistant/core#199375](https://github.com/home-assistant/core/pull/199375).
- The number entity *Raw rotation* of slat drives with rotation is removed without a
  replacement, the update also deletes its registry entry. It was disabled by default.
  Use the tilt of the cover in dashboards and automations instead. Slats without a drive
  keep the number *Rotation*, the rotation limits are unchanged.

Changed:

- Requires `pywmswebcontrolpro` 1.0.0.

Fixed:

- If the status request after a command finds that the gateway does not answer, it is
  asked again after one minute, as after a regular request. Before, the entities could
  stay unavailable until the next regular request, about 15 minutes with one
  destination.
- The wind example of the README no longer retracts an awning with a command that, up
  to version 0.8.0, most likely extended it. It now raises a slat blind.
- Turning on a dimmer with the lowest brightness (1 of 255) turned the light off. Every
  brightness now sends at least 1 %.
- `homeassistant.update_entity` ran the next regular request, so it usually asked another
  component than the named one. It now asks the component of the entity, with one request
  for all its entities in a call.
- A command that failed, for example because the gateway did not answer in time, was only
  checked for covers. Lights, switches, the rotation and scenes now ask for the status as
  well, the gateway may have run the command nevertheless.
- A command that Home Assistant cancelled, for example by stopping a script, is shown
  and checked like any other.
- The calculated drive of a component whose cover entity is disabled did not end, so the
  regular status requests left it out.
- A command that ended after the integration was unloaded still sent a status request to
  the gateway.
- A status request that had to wait while a command was running now keeps the pause of
  2 seconds after the command, with fewer "radio busy" answers of the gateway
  (`pywmswebcontrolpro` 1.0.0).
- Rotation limits of a corrected firmware apply without reloading the integration. Set
  and learned limits keep priority (`pywmswebcontrolpro` 1.0.0).
- A component, scene or room without a name no longer prevents the setup
  (`pywmswebcontrolpro` 1.0.0).
- The diagnostics download no longer fails when a room names a component or scene that
  the gateway does not deliver (`pywmswebcontrolpro` 1.0.0).

## 0.8.0

Changed:

- Requires `pywmswebcontrolpro` 0.11.0. The integration uses its new API: the travel
  direction from `pywmswebcontrolpro.settings`, the values of an action through
  `Action.values` and the movement model of a cover through `Cover.model` and
  `Destination.covers`.
- After a series of commands to one cover, the status requests that wait for each other
  are sent once instead of once for each command, with less radio traffic
  (`pywmswebcontrolpro` 0.11.0).
- A status request that still waits for its turn when a command to the same
  destination is sent is not sent any more, its answer would come while the cover moves
  (`pywmswebcontrolpro` 0.11.0). The command requests the status itself afterwards.
- After a drive without a tilt a slat cover shows the tilt it had before the drive,
  like the motor turns the slats back, instead of the tilt of the direction
  (`pywmswebcontrolpro` 0.11.0).
- A tilt is sent with a drive, and a drive repeats a tilt, only while the first command
  runs in the movement model and up to 0.5 seconds after it, instead of up to 2 seconds
  (`pywmswebcontrolpro` 0.11.0).
- A stop of an awning or its valance stops both covers, and a command to one of them
  sends a running drive of the other again (`pywmswebcontrolpro` 0.11.0). This is
  assumed, not tested on a hub. A cover that the stop of the other one ends shows it
  at the next position update instead of after the next status request.
- The identify button and the scenes use the commands of the library
  (`Destination.identify()`, `Scene.execute()`). The delays until the status is asked
  after a rotation or a scene come from the library, unchanged at 5 and 120 seconds.
- The device registry upkeep (renamed and removed destinations and rooms) moved from
  the coordinator into its own module `devices.py`, without a change in behavior.
- The coordinator decides the key of the status request after a cover command. The
  cover and the rotation number of the same drive no longer build it each on their
  own, so a request of one of them keeps replacing the pending request of the other.

Fixed:

- Home Assistant no longer warns that the integration uses the deprecated alias
  `UNDEFINED`, it uses `homeassistant.helpers.typing.Undefined`.
- A cover offers *Stop* and *Stop tilt* only when its destination has a stop command
  (`Cover.can_stop`, `pywmswebcontrolpro` 0.11.0). Until now both were always offered
  and failed without one. Whether such destinations exist is not known.
- The library takes every status over into the movement model and decides when a
  deviating cover is asked again (`Destination.refresh()`, `RefreshOutcome.follow_up`,
  `pywmswebcontrolpro` 0.11.0); the coordinator only plans that request. A disabled
  cover entity no longer leaves the stored position behind, the awning and the valance
  of one destination are asked again with one request instead of one each, and a
  command replaces a pending repeated request.
- A light, dimmer or switch shows the state it was switched to also when no status of
  it came through before, for example after a radio busy answer. Until now it stayed
  unknown until the next status. Lights and switches use the commands of the library
  for them (`Destination.light()`, `Destination.load()`, `pywmswebcontrolpro` 0.11.0).
- The rotation of slats without a slat drive is sent in whole degrees and shows the
  sent rotation at once. Until now a value with decimals went to the hub as it was, and
  the entity showed the old rotation until the next status. It uses the commands of the
  library (`Destination.slat_rotation()`, `pywmswebcontrolpro` 0.11.0).

Documentation:

- The README no longer says that the integration was only tested with a simulated
  gateway.
- A drive of a slat drive has two parts in the README, like in the library since
  0.10.1: the slats turn to the end of the direction while the blind drives, then to the
  tilt that was sent.
- The README says that the slats turn back to the tilt before a drive without a tilt.
- The README says that the device of a component renamed in the gateway takes over the
  new name, and that learned and set rotation limits are stored alike and both reset by
  the button.

## 0.7.0

Requires `pywmswebcontrolpro` 0.10.1 and Home Assistant 2026.12.0 or newer (was
2026.10.0). The library waits 2 seconds after a command before a status request, sends
a stop only once, keeps a turn time of the slats for each direction and turns the slats
while the drive starts. It logs its requests, the answers with their time, the statuses
and the movement model at debug level.

0.6.0 was only published as pre-releases, its changes are part of this release.

Breaking changes:

- Covers with tilt describe their tilt with the attributes `open_tilt_position`,
  `closed_tilt_positions`, `tilt_start_angle` and `tilt_end_angle` of Home Assistant
  2026.12. With the limits -75 and 75 the slats are open at tilt 50 and closed at tilt 0
  and tilt 100. *Toggle tilt* at tilt 100 now opens the slats to tilt 50 instead of
  closing them. Scenes, and in later releases the frontend and voice assistants, open
  the slats to tilt 50 instead of 100.
- *Close tilt* turns the slats to the end where they lie the flattest. With equal
  limits nothing changes, with uneven limits such as -100 and 50 the slats now close at
  -100 instead of 50.

Added:

- *Open tilt* turns the slats to the limit closest to 0 if 0 lies outside the limits.
- Covers with tilt can stop the tilt. It sends the same stop command as stopping the
  cover, the hub has one stop for the drive and the rotation. Useful for slat roofs,
  which turn slowly.
- The number entities *Slat turn time when opening* and *Slat turn time when closing*
  of slat drives with rotation: the time of a full turn of the slats in each direction,
  like in the device settings of the hub, 1.6 seconds each by default, in steps of 0.1
  seconds.

Changed:

- The slats turn over time: as a drive starts, the motor turns them to the end of its
  direction while the cover drives, and after the target it turns them to the tilt that
  was sent. A tilt alone turns over time too. The status request after a command waits
  for the whole movement, so it no longer shows the slats halfway through their turn.
- The library calculates in the values of the gateway only, percent of the drive and
  degrees of the rotation. The integration converts them to the position and tilt of
  Home Assistant. The last state stored by earlier versions is not taken over: after
  the update a cover shows its position once the first status request answers. Travel
  times and rotation limits stay.
- A tilt during a drive no longer stops the blind: it is sent together with the drive to
  its target, and a drive within 2 seconds after a tilt repeats the tilt. Scenes and
  automations that set the position and then the tilt work without
  `set_cover_position_and_tilt`, see the README. The action stays.
- While a blind drives, the tilt shows where the drive turned the slats (100 up, 0
  down). A drive without a tilt and *Stop* leave the slats there.
- Covers accept the commands of several covers at once (`PARALLEL_UPDATES = 0`), the
  library sends them to the gateway one after the other. In a scene the tilt of a cover
  follows its own drive at once and is sent together with it.
- *Raw rotation* during a drive is sent together with the drive as well, and the cover
  shows the new tilt.
- The covers send their commands through the library, which keeps drive and rotation
  together.
- A measured position and tilt are stored at once. Until now they reached the stored
  state only with the next status request or command, so a restart in between lost them.

## 0.5.0

Requires `pywmswebcontrolpro` 0.5.0.

Added:

- Sensor *Last answer time* for each destination: the time the gateway took to answer
  the last status request. It is disabled by default like the other statistics of a
  destination.
- The diagnostics contain the counters separately for regular requests and requests
  after a command, and the state of the regular requests.

Changed:

- The regular status requests are spread evenly instead of being sent in a burst. The
  30 minutes are shared by the gateway and its destinations, one of them is asked at
  a time, with six destinations every 4 minutes and 17 seconds.
- The device of a destination that is disabled in Home Assistant is not asked for its
  status any more.
- The setup only reads the configuration and no longer waits for the status of every
  destination. The destinations are asked after it, one every 15 seconds. Until then
  a cover shows its stored position.
- Status requests that fall together, for example after a scene, are sent 10 seconds
  apart instead of 2 seconds.
- A gateway that stopped answering is noticed with the next status request instead of
  the next reading of the configuration, which could take 30 minutes.
- *Poll success rate* looks back 24 hours instead of to the start of Home Assistant.

## 0.4.1

Changed:

- The device of the gateway is named *WebControl pro* instead of its host. The name is
  also applied to gateways that are already set up, unless the device was renamed in
  Home Assistant. The names of its entities change with it (for example *WebControl pro
  Poll success rate*), their entity IDs stay. For new setups the entity IDs start with
  `webcontrol_pro`. With two gateways both devices have the same name, rename one of
  them.

## 0.4.0

Requires `pywmswebcontrolpro` 0.4.0.

Breaking changes:

- The stored data is kept for each device instead of for the whole hub:
  `<destination id>/settings.json` and `<destination id>/state.json` in
  `.storage/wms_webcontrol_pro-<entry id>/`. The files `settings.json` and `state.json`
  of 0.3.0 in that directory itself are not read: enter the travel times and changed
  rotation limits again after the update. The two old files can be deleted.

## 0.3.0

Requires `pywmswebcontrolpro` 0.3.0.

Breaking changes:

- The stored data moves to two files for each hub, `settings.json` and `state.json` in
  `.storage/wms_webcontrol_pro-<entry id>/`. The files of earlier versions
  (`<destination id>/<action id>.json`) are not read: enter the travel times and
  changed rotation limits again after the update. The old directories can be deleted.

Added:

- The device of the gateway has diagnostic entities: *Connectivity*, *Poll success
  rate* and *Last successful poll* over all destinations.
- Each destination has the diagnostic sensors *Poll success rate* and *Last successful
  poll*, disabled by default.

Changed:

- A scene that belongs to no room is attached to the device of the gateway. Before, it
  had no device.

## 0.2.1

Requires `pywmswebcontrolpro` 0.2.1.

Fixed:

- A status that contains the rotation of the slats but no position updates the tilt
  position. Before, such a status was dropped.
- A destination that is renamed on the gateway gets the new name as device name with
  the next reading of the configuration. A name given in Home Assistant and the
  entity ids stay as they are.

## 0.2.0

Requires `pywmswebcontrolpro` 0.2.0.

Breaking changes:

- The rotation limits of slat drives are -75 and 75 by default. Before, the number
  entities showed these values, but the cover used the limits of the gateway (-127 and
  127) until a limit was set by hand. Tilt positions of such covers change accordingly.
- A tilt position is sent as a whole rotation within the limits. Before, tilt 100 was
  sent one step below the minimum and values in between as decimals.
- A command that the gateway rejects or does not answer raises an error for covers,
  lights, switches, the rotation number, the identify button and scenes. Before, a
  rejected cover command was only logged and the other platforms ignored the answer.
- The devices of rooms have a new identifier. Their old devices are removed after the
  second reading of the configuration, the scene entities move to the new devices.
- The valance of an awning is named *Valance*. An existing entity keeps its entity id.

Added:

- Every destination is asked for its status two minutes after a scene.
- The awning and the valance of one destination each get their own status request.
- Translated values of the attribute `position_source`.

Fixed:

- A single failed request for the configuration no longer makes all entities
  unavailable for 30 minutes. A gateway that does not answer is asked again every
  minute.
- Values and fields of a newer firmware no longer break the setup or the updates.
- A device is only removed when two readings of the configuration in a row do not
  contain it. A scene that is gone is removed.
- Reconfigure recognizes another gateway also while the entry is not loaded, and a
  second setup of the same gateway also while its entry is not loaded.
- A gateway that answers the ping with an error is not set up.
- The reset button returns to the default limits instead of the limits of the gateway.

## 0.1.0

- First release.
