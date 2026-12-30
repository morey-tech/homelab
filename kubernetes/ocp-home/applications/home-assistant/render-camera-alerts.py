"""Print one Home Assistant automation from the device and entity registries."""

import argparse
import json
from pathlib import Path

import yaml


def registry(filename, key):
    with (Path("/config/.storage") / filename).open() as source:
        return json.load(source)["data"][key]


def render(devices, entities, *, phone_model=None):
    phones = [
        device["id"]
        for device in devices
        if not device["disabled_by"]
        and (phone_model is None or device.get("model") == phone_model)
        and any(identifier[0] == "mobile_app" for identifier in device["identifiers"])
    ]
    if len(phones) != 1:
        raise SystemExit(
            f"Found {len(phones)} matching Companion App devices. "
            "Use --phone-model to match exactly one or select the phone in the blueprint UI."
        )

    protect = [
        entity
        for entity in entities
        if entity["platform"] == "unifiprotect" and not entity["disabled_by"]
    ]
    if not protect:
        raise SystemExit("No active UniFi Protect entities. Pair the UNVR Pro first.")
    if len({entity["config_entry_id"] for entity in protect}) != 1:
        raise SystemExit(
            "Multiple Protect integrations. Select the UNVR Pro entities in the blueprint UI."
        )

    # Registry keys survive renames and exclude the separate vehicle detail event.
    events = sorted(
        entity["entity_id"]
        for entity in protect
        if entity["entity_id"].startswith("event.")
        and entity["translation_key"] in ("smart_detection", "doorbell")
    )
    if not events:
        raise SystemExit(
            "No matching detections. Check camera permissions and enabled entities."
        )
    return {
        "alias": "UniFi Protect camera alerts",
        "use_blueprint": {
            "path": "homelab/unifi-protect.yaml",
            "input": {"phone": phones[0], "events": events},
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phone-model", help="Exact Companion App device model")
    args = parser.parse_args()
    devices = registry("core.device_registry", "devices")
    entities = registry("core.entity_registry", "entities")
    automation = render(devices, entities, phone_model=args.phone_model)
    print(yaml.safe_dump(automation, sort_keys=False), end="")
