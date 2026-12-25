# ZTE F8748Q for Home Assistant

Turns the WiFi networks of a ZTE F8748Q router on and off from Home Assistant.
You choose which networks it may touch. When to switch them is up to your own
automations: see [Guest WiFi](#guest-wifi).

The router has no documented API. This sends the same requests as its web pages,
so a firmware update may break it.

## Tested on

| Model | Hardware | Firmware |
|---|---|---|
| F8748Q | V2.0 | V2.0.10P1N6B |

The requests come from [zte_F8748Q_cli](https://github.com/williamokano/zte_F8748Q_cli),
which was tried on this version. On any other, the integration logs a warning.

## Install

Use Home Assistant 2026.11 or newer, where HACS is built in as the **Marketplace**:

1. Go to **Settings > Marketplace** and select **Add from link** in the upper right corner.
2. Enter `https://github.com/williamokano/zte_F8748Q_home_assistant` and select **Add**. The
   first time, the Marketplace asks you to connect a GitHub account.
3. Open **ZTE F8748Q** in the list and select **Install**. Restart Home Assistant if it asks you to.
4. If the setup doesn't open by itself, go to **Settings > Devices & services > Add integration**
   and choose **ZTE F8748Q**.
5. Enter the login of the router's web page, then select the networks.

On 2026.10, add the same link in HACS under **Custom repositories**, with type **Integration**.

Without either, copy `custom_components/zte_f8748q` to the `custom_components` folder
of your configuration and restart.

## Networks

Each selected network becomes a switch, such as `Guest 2.4 GHz (AP3)`. `AP1` to `AP12`
are the router's own slots. The switch belongs to the slot, so it stays the same when
the network is renamed.

- Nothing is selected at first. Networks you leave out get no switch, and the integration
  refuses to change them. Change the selection with **Configure**.
- Networks controlled by band steering or MLO are not listed, because the router
  doesn't allow changing them.
- A network marked "open, no password" lets anyone in when it is on.
- Whole bands (2.4, 5 and 6 GHz) can't be switched. If a band is off, its networks are
  off too, whatever the switch says: see the attribute `radio_on`.

Don't select the network that Home Assistant itself uses: once it is off, you can't turn it
on again from there.

## Good to know

- **The router serves only one user at a time.** A switch takes over: if someone is logged in to
  the router's web page, they are logged out and lose what they haven't saved. This also applies
  when an automation uses the switch.
- Regular reading never logs anyone out. While the router is in use, the switches keep the last
  known state, and Home Assistant tries again after 1, 2, 4 and more minutes, up to the normal
  interval. From the same device, a new login always ends the older session.
- Home Assistant reads the router when it starts, after every switch, and every 30 minutes to
  find changes made elsewhere. Change the interval with **Configure**, or set it to `0` to turn it
  off. To read it at any other time, use the action `homeassistant.update_entity`.
- Without the regular reading, the switches show the last known state, even if the router can't be reached.
- Switching takes a few seconds, because the result is read back from the router.
- After a refused login, Home Assistant stops trying and asks for the password, because
  the router locks after repeated failures.

## Guest WiFi

Examples for a guest network with the switch `switch.zte_f8748q_guest_2_4_ghz_ap3`.
Replace it with yours.

**At fixed times:** create a **Schedule** helper, here `schedule.guest_wifi`, and this automation:

```yaml
alias: Guest WiFi follows the schedule
triggers:
  - trigger: state
    entity_id: schedule.guest_wifi
    to: ["on", "off"]
actions:
  - action: "switch.turn_{{ trigger.to_state.state }}"
    target:
      entity_id: switch.zte_f8748q_guest_2_4_ghz_ap3
```

**For some time:** create a **Timer** helper, here `timer.guest_wifi`, with **Restore** on, so
that it survives a restart. Then add this script:

```yaml
alias: Guest WiFi for some time
fields:
  duration:
    name: Duration
    default: "03:00:00"
    selector:
      duration:
sequence:
  - action: switch.turn_on
    target:
      entity_id: switch.zte_f8748q_guest_2_4_ghz_ap3
  - action: timer.start
    target:
      entity_id: timer.guest_wifi
    data:
      duration: "{{ duration | default('03:00:00') }}"
```

and this automation:

```yaml
alias: Guest WiFi off when the timer ends
triggers:
  - trigger: event
    event_type: timer.finished
    event_data:
      entity_id: timer.guest_wifi
actions:
  - action: switch.turn_off
    target:
      entity_id: switch.zte_f8748q_guest_2_4_ghz_ap3
```

## Problems

Download the diagnostics from the integration's menu and attach them to an
[issue](https://github.com/williamokano/zte_F8748Q_home_assistant/issues). They don't contain
the login, the address or network names. For more detail, add this to `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.zte_f8748q: debug
```

## Develop

```sh
uv sync
uv run pytest    # uses a simulated router, and can't connect to a real one
```

To release, raise `version` in `manifest.json` on `main`, then run the **Release** workflow.
