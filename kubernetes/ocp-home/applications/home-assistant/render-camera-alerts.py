"""Print one Home Assistant automation from the device and entity registries."""

import json
from pathlib import Path

import yaml


def registry(filename, key):
    with (Path("/config/.storage") / filename).open() as source:
        return json.load(source)["data"][key]


def render(devices, entities):
    phones = [
        device["id"]
        for device in devices
        if not device["disabled_by"]
        and any(identifier[0] == "mobile_app" for identifier in device["identifiers"])
    ]
    if len(phones) != 1:
        raise SystemExit(
            "Expected one Companion App device. Select the phone in the blueprint UI."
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

    # Registry keys survive entity renames and distinguish detections from settings.
    def matching(domain, key):
        return sorted(
            entity["entity_id"]
            for entity in protect
            if entity["entity_id"].startswith(domain + ".")
            and entity["translation_key"] == key
        )

    inputs = {
        "phone": phones[0],
        "people": matching("binary_sensor", "person_detected"),
        "vehicles": matching("binary_sensor", "vehicle_detected"),
        "doorbells": matching("event", "doorbell"),
    }
    if not (inputs["people"] or inputs["vehicles"] or inputs["doorbells"]):
        raise SystemExit(
            "No matching detections. Check camera permissions and enabled entities."
        )
    return {
        "alias": "UniFi Protect camera alerts",
        "use_blueprint": {"path": "homelab/unifi-protect.yaml", "input": inputs},
    }


if __name__ == "__main__":
    devices = registry("core.device_registry", "devices")
    entities = registry("core.entity_registry", "entities")
    print(yaml.safe_dump(render(devices, entities), sort_keys=False), end="")
