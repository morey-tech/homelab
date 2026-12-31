# Home Assistant

[Home Assistant](https://hass.apps.ocp-home.rh-lab.morey.tech) runs on OCP Home. Argo CD manages the deployment and mounts the [UniFi Protect blueprint](blueprints/unifi-protect.yaml) read-only under `/config/blueprints/automation/homelab`. Home Assistant keeps integrations, device registrations and UI-created automations on the `home-assistant-config` PVC. A blueprint update changes the ConfigMap name and recreates the pod.

## Climate dashboard

Open **Climate** in the sidebar after GitOps rollout. The [dashboard generator](climate_dashboard.py) uses built-in Home Assistant cards, the existing Midea and Shelly integrations and MET weather. It creates no automations and does not change either appliance.

| View | What to check |
|---|---|
| [Rooms](https://hass.apps.ocp-home.rh-lab.morey.tech/home-climate/rooms) | Find the warmest reporting room, compare it with the thermostat setting and read each room’s temperature, difference from outside and relative humidity. Tap a room for its history. Active filter and tank reminders appear at the top. |
| [Overnight](https://hass.apps.ocp-home.rh-lab.morey.tech/home-climate/overnight) | Compare Bedroom and Hallway temperatures, bedroom humidity and indoor room trends over 36 hours. The bedtime link opens History from 9 pm yesterday to midnight. The full night runs from 9 pm to 8 am Toronto time, stopping at the current time before 8 am. |
| [Equipment](https://hass.apps.ocp-home.rh-lab.morey.tech/home-climate/equipment) | Inspect the thermostat, auxiliary setting, compressor frequency, fan speed, HVAC dust alert, dehumidifier tank and filter reminder. Check Shelly report ages and battery levels. Tap either appliance for its controls. |

| Area | Temperature and humidity sources | Display range |
|---|---|---|
| Upstairs | Bedroom and Kitchen Shelly H&T sensors. The Hallway thermostat adds temperature only. | 40–55% RH |
| Basement | Server Room Shelly H&T and Laundry Room dehumidifier | 30–55% RH |
| Garage | Garage Shelly H&T, shown separately | No target |

The ranges are display preferences. Each floor uses the arithmetic mean of its available humidity readings and shows the reporting count. A dash means no unique reading is configured. Reports older than four hours are marked stale. Stale, unavailable and nonnumeric readings are excluded from the live comparisons. Historical graphs show recorder data and can hold a value through gaps. Check the Bedroom report before interpreting a flat line. The two Midea outdoor temperatures disagreed during setup, so the outside comparison uses the Home weather estimate from MET.

The auxiliary setting alone cannot tell you whether the furnace or heat pump is running. Treat compressor and fan measurements as reported diagnostics until verified during a cycle. The thermostat dust alert is a prompt to inspect the HVAC filter. The dehumidifier has a separate cleaning reminder. There is no whole-home humidifier service sensor or filter reset button on this dashboard.

### Private floorplans

The Rooms view can show a diagram above each floor's table. Tap a plan to compare that floor's sensors in History, or tap a room name to see just that room. Both displays use the same four-hour freshness check. Without a private template, the tables and history links still work.

After GitOps rollout, install or update the private [Home Assistant custom template](https://www.home-assistant.io/docs/templating/custom-templates/).

1. In [code-hass](https://code-hass.apps.ocp-home.rh-lab.morey.tech), copy the local `private-floorplans/climate_floorplans.jinja` to `/config/custom_templates/climate_floorplans.jinja`. Create the directory if needed.
2. Run [`homeassistant.reload_custom_templates`](https://my.home-assistant.io/redirect/tools_perform_action/?service=homeassistant.reload_custom_templates) and reopen [Rooms](https://hass.apps.ocp-home.rh-lab.morey.tech/home-climate/rooms).
3. Check both plans on desktop and phone. Compare readings with the room tables and check the history links.

The template returns SVG for `config.floor` using `config.rooms`, `config.band` and the card's `reading()` function. The dashboard embeds the result inline. Anyone with access to this dashboard can see the layouts. Keep the source images, template and previews out of Git and `/config/www`. Back up the private template separately.

## Dashboard installation

At startup the `dashboards` init container runs the [installer](dashboards.py) against the local device and entity registries. It writes `/config/home-climate.yaml` and `/config/home-security.yaml` on the PVC. Entity renames and area assignments are picked up on the next pod start. Live values update without a restart. Edit the generators in Git. The Climate generator matches the area IDs in the table, enabled visible sensors and the Midea device models.

The installer adds each [YAML dashboard registration](https://www.home-assistant.io/dashboards/dashboards/#adding-yaml-dashboards) once. It backs up `configuration.yaml` before each addition as `configuration.yaml.pre-climate-dashboard` or `configuration.yaml.pre-security-dashboard`. It preserves local settings, skips conflicting UI paths or user-managed files and leaves unsupported YAML layouts alone. If you remove a registration while its backup exists, the installer leaves it removed. Removing the init container alone leaves both dashboards on the PVC.

Run the local tests with PyYAML and Jinja2 installed, from the repository root.

```bash
python3 -B -m unittest discover -s kubernetes/ocp-home/applications/home-assistant
kustomize build kubernetes/ocp-home/applications/home-assistant > /dev/null
```

After GitOps rollout, check the log for both dashboards and open all three Climate tabs on desktop and iPhone. Compare the readings with the entity histories, verify the local times in the overnight links and check the filter and tank indicators without resetting them.

```bash
oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet \
  -n home-assistant logs deployment/home-assistant -c dashboards
```

## Security dashboard

Open [Security](https://hass.apps.ocp-home.rh-lab.morey.tech/home-security/overview) from the sidebar. Person badges show who is home or away. Tap a live camera to enlarge it. The [sections layout](https://www.home-assistant.io/dashboards/sections/) fits up to three feeds side by side and stacks them on phones. The dashboard is visible to signed-in Home Assistant users, including non-admins.

The [Security generator](security_dashboard.py) includes enabled, visible person and UniFi Protect camera entities.

After rollout, verify both residents' badges against the [map](https://hass.apps.ocp-home.rh-lab.morey.tech/map/0?entity_id=zone.home). Confirm video plays for Driveway, Back Doors and Server Room on desktop and iPhone. Tap each card to check the expanded feed. All three [live views](https://www.home-assistant.io/dashboards/picture-entity/) use bandwidth while the dashboard is open.

## HTTP configuration

Manage the imported proxy settings under **Settings → System → Network**. The [HTTP migration](https://www.home-assistant.io/integrations/http/#migrating-from-yaml) preserved `use_x_forwarded_for` and `trusted_proxies`. The original configuration is backed up on the PVC at `/config/configuration.yaml.pre-http-migration`. If you restore the backup, omit the deprecated `http:` block.

## Configuration editor

Open [code-hass](https://code-hass.apps.ocp-home.rh-lab.morey.tech), choose **Log in with OpenShift** and log in to OCP Home. The [OAuth proxy](codeserver.yaml) checks for permission to create `pods/exec` in `home-assistant` at login. The editor provides a terminal and access to credentials, so only grant this permission to trusted administrators. The existing `cluster-admins` group qualifies. The `view` role alone does not.

The [ingress](ingresses.yaml) uses re-encrypt TLS to the [Service](services.yaml) on port 8443. Only the OAuth proxy listens on the pod network. Code-server uses `127.0.0.1:12321` inside a separate, non-root pod, keeping that listener off Home Assistant's host network. The proxy alone mounts the projected service account token, serving certificate and cookie key. External Secrets generates the cookie key once. The proxy restarts on token rotation, which can briefly interrupt editor connections. Browser sessions expire after eight hours.

Both pods share the node-local `ReadWriteOnce` PVC on OCP Home. The first editor mount may update group permissions for the namespace's assigned filesystem group. The configuration persists, while the editor's home directory is ephemeral. [Dev Spaces on OCP GPU](../../../ocp-gpu/system/openshift-devspaces/TAILSCALE.md) can use the OCP Home API but cannot mount this PVC directly.

### Verify after GitOps rollout

```bash
oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet \
  -n home-assistant get deployments,pods,services,externalsecrets
curl -sS -o /dev/null -w '%{http_code}\n' https://code-hass.apps.ocp-home.rh-lab.morey.tech/
```

Expect both deployments to be ready and the anonymous request to return the proxy sign-in page with HTTP 403. Verify that a read-only user is denied. Sign in as `admin`, open the terminal and run the following read-only checks.

```bash
id
test -w /config/configuration.yaml && echo 'Configuration is writable'
test ! -e /var/run/secrets/kubernetes.io/serviceaccount/token && echo 'No editor API token'
```

Confirm the terminal stays connected and the main Home Assistant URL still uses its own login. The old editor ran without authentication. If the proxy fails, keep the editor private while investigating.

## UniFi Protect camera alerts

The automation sends the camera name, an event photo and **Person detected**, **Vehicle detected** or **Doorbell rang** to one iPhone. It checks the Protect event ID and type, so a person and vehicle in the same event can each trigger an alert. It ignores score updates and ordinary motion.

The automation waits two seconds for Protect to generate the [event thumbnail](https://www.home-assistant.io/integrations/unifiprotect/#views). For vehicles, it then waits up to ten more seconds for the same camera's [Vehicle event](https://www.home-assistant.io/integrations/unifiprotect/#how-vehicle-detection-works) to report the matching event ID. This gives Protect time to finish processing the photo. The alert still goes out if the Vehicle entity is missing or the wait expires.

The Companion App uses its Home Assistant login to fetch the photo. The iPhone needs access to Home Assistant when the notification arrives. If the phone cannot retrieve the image, the alert can arrive as text only. Check iOS notification preview settings if camera photos should be hidden on the lock screen.

Tap a detection to open the camera's [More Info panel](https://companion.home-assistant.io/docs/notifications/notifications-basic/) in Home Assistant. To open the UniFi Protect app instead, press and hold the notification and choose [**Open Protect**](https://companion.home-assistant.io/docs/notifications/actionable-notifications/). Install Protect on the iPhone and select the UNVR Pro in the app.

The blueprint looks up enabled camera entities on the device that reported the event. If it finds none or more than one, tapping the alert opens Protect's main view. Manual tests also open Protect because they have no triggering camera.

### Pair the UNVR Pro

> **Protect the configuration first.** Verify [editor access](#verify-after-gitops-rollout) before storing UNVR credentials. The editor has read and write access to `/config`.

After the GitOps rollout, open [Blueprints](https://hass.apps.ocp-home.rh-lab.morey.tech/config/blueprint/dashboard) and confirm **UniFi Protect camera alerts** appears. Installing the blueprint alone sends no notifications.

1. In [UniFi OS Admins](https://192.168.1.18/admins/), create a dedicated local-only account with viewing access to every intended camera. In [Protect Integrations](https://192.168.1.18/protect/integrations/), create a dedicated API key. Keep credentials in the password manager and enter them directly into Home Assistant.
2. Confirm the UNVR Pro runs Protect 7.2.105 or newer. In [Devices & services](https://hass.apps.ocp-home.rh-lab.morey.tech/config/integrations/dashboard), add **UniFi Protect**. Choose [**API key and local user**](https://www.home-assistant.io/integrations/unifiprotect/#connection-modes) for doorbell support. Use the discovered console if available. For manual setup use host `192.168.1.18` and port `443`. The IP currently serves a self-signed certificate. Prefer a trusted hostname with certificate verification. Verify the console identity independently before using an unverified IP connection.
3. Enable person and vehicle detection in Protect for each capable camera. Check that Home Assistant shows a **Smart detection** event for each of these cameras and a **Doorbell** event for each doorbell. Check the iPhone's Home Assistant Companion App notification permission.

See the [UniFi Protect integration guide](https://www.home-assistant.io/integrations/unifiprotect/#create-an-api-key) for account and key setup.

### Create one automation for all cameras

From the repository root in [Dev Spaces](../../../ocp-gpu/system/openshift-devspaces/TAILSCALE.md), print the automation for the currently enabled entities. Both phones have the same display name, so the [helper](render-camera-alerts.py) selects the newer iPhone by model. It reads only the device and entity registries and requires exactly one matching Companion App device. Keep the output private because it includes camera entity IDs and the phone's Home Assistant device ID.

```bash
oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet \
  -n home-assistant exec -i deployment/home-assistant -c home-assistant -- \
  python3 -B - --phone-model 'iPhone18,2' < kubernetes/ocp-home/applications/home-assistant/render-camera-alerts.py
```

In [Automations](https://hass.apps.ocp-home.rh-lab.morey.tech/config/automation/dashboard), create a new empty automation, select **Edit in YAML**, and replace the editor contents with the output. Confirm the iPhone and camera lists in the visual editor before saving.

If the model matches multiple devices or multiple recorders are registered, use **Create automation** on the blueprint instead. Choose the intended iPhone and every **Smart detection** and **Doorbell** event from the UNVR Pro. Skip the separate **Vehicle** event because smart detection already covers vehicles. When cameras change, update the same automation's selections. Creating a second copy will duplicate alerts.

### Limit Back Doors person alerts to when both residents are away

1. Edit **Home** in [Zones](https://hass.apps.ocp-home.rh-lab.morey.tech/config/zone). Center the pin on the house and keep the 100 m radius. Keep the coordinates in Home Assistant.
2. In [People](https://hass.apps.ocp-home.rh-lab.morey.tech/config/person), link each resident to the iPhone they carry. Unlink retired phones from their profiles because [Home Assistant uses the most recently updated GPS tracker](https://www.home-assistant.io/integrations/person/). Pull down to [refresh the Companion App](https://companion.home-assistant.io/docs/core/location/) on each phone and verify both people's states on the [map](https://hass.apps.ocp-home.rh-lab.morey.tech/map/0?entity_id=zone.home).
3. After the blueprint rollout, edit **UniFi Protect camera alerts** in [Automations](https://hass.apps.ocp-home.rh-lab.morey.tech/config/automation/dashboard). Keep **Back Doors** smart detection in **Camera events**. Select only **Back Doors** under **Cameras with away-only person alerts**, select both residents under **People who must be away**, and save.

The rule is opt-in. An empty camera selection preserves existing alerts. On selected cameras, person alerts require every selected person to be outside Home. Another named zone counts as away unless it overlaps Home at that person's position. An empty people list, an unknown or unavailable person, or missing Home membership data suppresses these alerts. Vehicle alerts, doorbell rings and other cameras are unaffected.

Check the automation's **Traces** after a real Back Doors person detection while one resident is home and again when both are away. The first should stop at the presence condition and the second should send a photo. **Run actions** bypasses conditions.

### Verify delivery

1. Select **Run actions** on the saved automation. Expect **UniFi Protect** with **Camera alerts test** on the newer iPhone only. This test has no event photo. Tap the new notification and verify that the UniFi Protect app opens. If the trace reports a missing notify service, give the newer phone a unique name in the [Companion App registration](https://companion.home-assistant.io/docs/notifications/notifications-basic/) and verify its notification action in Developer Tools.
2. Walk past Driveway. Expand the person alert to check the event photo, then tap it to open the Driveway feed in Home Assistant. Repeat at another camera to check that the photo and view follow the detection.
3. Press and hold a new alert and choose **Open Protect**. Verify that UniFi Protect opens. Check a Driveway vehicle alert for a photo. In the automation's **Traces**, check whether the vehicle wait completed or timed out. Check doorbell rings if available. Confirm motion alone produces no alert.
4. For a missing alert, check the source entity's `event_id` in [Developer Tools](https://hass.apps.ocp-home.rh-lab.morey.tech/developer-tools/state), then the automation's **Traces** and the phone's notification settings. Disable the automation to pause alerts without removing the Protect integration.
