# Home Assistant

[Home Assistant](https://hass.apps.ocp-home.rh-lab.morey.tech) runs on OCP Home. Argo CD manages the deployment and mounts the [UniFi Protect blueprint](blueprints/unifi-protect.yaml) read-only under `/config/blueprints/automation/homelab`. Home Assistant keeps integrations, device registrations and UI-created automations on the `home-assistant-config` PVC. A blueprint update changes the ConfigMap name and recreates the pod.

## HTTP configuration migration

Home Assistant imported the proxy settings into **Settings → System → Network**. The [temporary init container](migrate_http.py) checks that this import completed, no change is pending and both `use_x_forwarded_for` and `trusted_proxies` match the saved settings. It preserves the original file at `/config/configuration.yaml.pre-http-migration` and removes only the top-level `http:` section from `/config/configuration.yaml`. It leaves `.storage` untouched and skips the migration if the backup already exists. Avoid editing the file during the rollout.

The deployment recreates the pod, so Home Assistant starts with the updated file. After Argo CD syncs, check the migration log and confirm you can sign in through the [Home Assistant ingress](https://hass.apps.ocp-home.rh-lab.morey.tech).

```bash
oc --kubeconfig=/etc/ocp-home/kubeconfig --context=ocp-home-tailnet \
  -n home-assistant logs deployment/home-assistant -c migrate-http
```

Verify that the HTTP YAML warning cleared under **Settings → System → Repairs**. If the migration skipped, compare the saved proxy settings with the YAML before making changes. After verification, remove the temporary init container, volume and ConfigMap generator in a follow-up change. See [Home Assistant's HTTP migration guide](https://www.home-assistant.io/integrations/http/#migrating-from-yaml).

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

The automation sends the camera name and **Person detected**, **Vehicle detected** or **Doorbell rang** to one iPhone. It checks the Protect event ID and type, so a person and vehicle in the same event can each trigger an alert. It ignores score updates and ordinary motion. No image is attached. Tapping an alert opens the [UNVR Pro dashboard](https://192.168.1.18/protect/dashboard) over the LAN or a VPN with access to it.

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

### Verify delivery

1. Select **Run actions** on the saved automation. Expect **UniFi Protect** with **Camera alerts test** on the newer iPhone only. Tap it and verify that the Protect dashboard opens. If the trace reports a missing notify service, give the newer phone a unique name in the [Companion App registration](https://companion.home-assistant.io/docs/notifications/notifications-basic/) and verify its notification action in Developer Tools.
2. Walk past a camera, drive through a detection zone and press the doorbell. Check the camera name and event text for each alert. Confirm motion alone produces no alert.
3. For a missing alert, check the source entity's `event_id` in [Developer Tools](https://hass.apps.ocp-home.rh-lab.morey.tech/developer-tools/state), then the automation's **Traces** and the phone's notification settings. Disable the automation to pause alerts without removing the Protect integration.
