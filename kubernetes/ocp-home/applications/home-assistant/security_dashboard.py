"""Build the Security sidebar dashboard from local Home Assistant registries."""


def dashboard(entities, devices):
    names = {d["id"]: d.get("name_by_user") or d["name"] for d in devices}
    badges = []
    sections = []
    for entity in entities:
        if entity.get("disabled_by") or entity.get("hidden_by"):
            continue
        entity_id = entity["entity_id"]
        if entity_id.startswith("person."):
            badges.append(
                {
                    "type": "entity",
                    "entity": entity_id,
                    "show_name": True,
                    "show_state": True,
                    "show_entity_picture": True,
                }
            )
        elif entity_id.startswith("camera.") and entity["platform"] == "unifiprotect":
            card = {
                "type": "picture-entity",
                "entity": entity_id,
                "camera_view": "live",
                "aspect_ratio": "16:9",
                "fit_mode": "contain",
                "tap_action": {"action": "more-info"},
            }
            # Use the device name instead of the channel's long resolution label.
            if name := names.get(entity.get("device_id")):
                card["name"] = name
            sections.append({"type": "grid", "cards": [card]})

    return {
        "views": [
            {
                "title": "Security",
                "path": "overview",
                "type": "sections",
                "max_columns": 3,
                "badges": badges,
                "sections": sections,
            }
        ]
    }
