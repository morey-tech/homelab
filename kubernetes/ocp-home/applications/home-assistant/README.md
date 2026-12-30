# Home Assistant

[Home Assistant](https://hass.apps.ocp-home.rh-lab.morey.tech) runs on OCP Home. Argo CD manages the deployment and mounts the [UniFi Protect blueprint](blueprints/unifi-protect.yaml) read-only under `/config/blueprints/automation/homelab`. Home Assistant keeps integrations, device registrations and UI-created automations on the `home-assistant-config` PVC. A blueprint update changes the ConfigMap name and recreates the pod.

## UniFi Protect camera alerts

The automation sends the camera name and **Person detected**, **Vehicle detected** or **Doorbell rang** to one iPhone. It watches for changes to the Protect event ID, so a score update for the same detection doesn't send another alert. Separate cameras and detection types can alert together. No image is attached. Tapping an alert opens the [UNVR Pro dashboard](https://192.168.1.18/protect/dashboard) over the LAN or a VPN with access to it.

### Pair the UNVR Pro

> **Protect the configuration first.** The [code-server sidecar](deployment.yaml) runs with `--auth none` and can read and write all of `/config`. Restrict access to the editor and its [ingress](ingresses.yaml) to trusted administrators before storing UNVR credentials.

After the GitOps rollout, open [Blueprints](https://hass.apps.ocp-home.rh-lab.morey.tech/config/blueprint/dashboard) and confirm **UniFi Protect camera alerts** appears. Installing the blueprint alone sends no notifications.

1. In [UniFi OS Admins](https://192.168.1.18/admins/), create a dedicated local-only account with viewing access to every intended camera. In [Protect Integrations](https://192.168.1.18/protect/integrations/), create a dedicated API key. Keep credentials in the password manager and enter them directly into Home Assistant.
2. In [Devices & services](https://hass.apps.ocp-home.rh-lab.morey.tech/config/integrations/dashboard), add **UniFi Protect**. The [2025.12.5 setup flow](https://github.com/home-assistant/core/blob/2025.12.5/homeassistant/components/unifiprotect/config_flow.py) requires the local username, password and API key. Use the discovered console if available. For manual setup use host `192.168.1.18` and port `443`. The IP currently serves a self-signed certificate. Prefer a trusted hostname with certificate verification. Verify the console identity independently before using an unverified IP connection.
3. Enable person and vehicle detection in Protect for each capable camera. Check that Home Assistant shows the corresponding **Person detected** and **Vehicle detected** binary sensors and the **Doorbell** event for each doorbell. Check the iPhone's Home Assistant Companion App notification permission.

See the [UniFi Protect integration guide](https://www.home-assistant.io/integrations/unifiprotect/#create-an-api-key) for account and key setup.

### Create one automation for all cameras

From the repository root in [Dev Spaces](../../../ocp-gpu/system/openshift-devspaces/TAILSCALE.md), print the automation for the currently enabled entities. The [helper](render-camera-alerts.py) reads just the device and entity registries. Keep the output private because it includes camera entity IDs and the phone's Home Assistant device ID.

```bash
oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet \
  -n home-assistant exec -i deployment/home-assistant -c home-assistant -- \
  python3 -B - < kubernetes/ocp-home/applications/home-assistant/render-camera-alerts.py
```

In [Automations](https://hass.apps.ocp-home.rh-lab.morey.tech/config/automation/dashboard), create a new empty automation, select **Edit in YAML**, and replace the editor contents with the output. Confirm the iPhone and camera lists in the visual editor before saving.

If multiple phones or recorders are registered, use **Create automation** on the blueprint instead. Choose the intended iPhone, every person and vehicle detection binary sensor, and every doorbell event. Skip motion sensors, detection settings and the separate vehicle event. When cameras change, update the same automation's selections. Creating a second copy will duplicate alerts.

### Verify delivery

1. Select **Run actions** on the saved automation. Expect **UniFi Protect** with **Camera alerts test** on the iPhone. Tap it and verify that the Protect dashboard opens.
2. Walk past a camera, drive through a detection zone and press the doorbell. Check the camera name and event text for each alert. Confirm motion alone produces no alert.
3. For a missing alert, check the source entity's `event_id` in [Developer Tools](https://hass.apps.ocp-home.rh-lab.morey.tech/developer-tools/state), then the automation's **Traces** and the phone's notification settings. Disable the automation to pause alerts without removing the Protect integration.
