"""Build a native Lovelace dashboard for the house's climate sensors."""

from collections import defaultdict

# Home Assistant area IDs. Some rooms have no floor in the registry.
UPSTAIRS_SHELLYS = ("bedroom", "kitchen")
BASEMENT_SHELLYS = ("server_room",)
UPSTAIRS = UPSTAIRS_SHELLYS + ("hallway",)
BASEMENT = BASEMENT_SHELLYS + ("laundry_room",)
GARAGE = ("garage",)
BANDS = {"Upstairs": (40, 55), "Basement": (30, 55)}
STALE_HOURS = 4


def sources(entities, devices):
    """Resolve entity IDs by device and measurement, never by MAC or friendly name."""
    devices = {d["id"]: d for d in devices}
    candidates = defaultdict(list)
    for entity in entities:
        device = devices.get(entity.get("device_id"), {})
        if (
            entity.get("hidden_by")
            or entity.get("disabled_by")
            or device.get("disabled_by")
        ):
            continue
        eid = entity["entity_id"]
        area = entity.get("area_id") or device.get("area_id")
        platform = entity.get("platform")
        metric = entity.get("device_class") or entity.get("original_device_class")
        key = entity.get("translation_key")
        if eid.startswith("weather.") and platform == "met":
            candidates["weather"].append(eid)
        elif platform == "shelly" and device.get("model") == "Shelly H&T":
            if eid.startswith("sensor.") and metric in (
                "temperature",
                "humidity",
                "battery",
            ):
                candidates[area, metric].append(eid)
        elif platform == "midea":
            if area == "hallway" and device.get("model") == "Air Conditioner":
                if key == "indoor_temperature":
                    candidates[area, "temperature"].append(eid)
                elif key in (
                    "climate",
                    "full_dust",
                    "compressor_frequency",
                    "indoor_fan_speed",
                    "aux_heating",
                ):
                    candidates[key].append(eid)
            elif area == "laundry_room" and device.get("model") == "Dehumidifier":
                if eid.startswith("sensor.") and metric in ("temperature", "humidity"):
                    candidates[area, metric].append(eid)
                elif key in (
                    "humidifier",
                    "tank_full",
                    "filter_cleaning_reminder",
                    "tank_level",
                    "fan_speed",
                ):
                    candidates[key].append(eid)
    # Do not choose arbitrarily between devices or count the same room twice.
    return {key: ids[0] for key, ids in candidates.items() if len(ids) == 1}


# The Markdown card supplies its own config as a template variable. Keep the
# room names and resolved entity IDs in that data, outside executable Jinja.
READINGS = """\
{% set cutoff = as_timestamp(now()) - config.stale_hours * 3600 %}
{% macro read(entity, returns, attr=none) %}
  {% if not entity %}
    {% do returns('—') %}
  {% elif not has_value(entity) %}
    {% do returns('Offline') %}
  {% elif as_timestamp(states[entity].last_reported) < cutoff %}
    {% do returns('Stale') %}
  {% else %}
    {% set value = state_attr(entity, attr) if attr else states(entity) %}
    {% do returns(value | float if is_number(value) else '—') %}
  {% endif %}
{% endmacro %}
{% set reading = read | as_function %}
{% set outside = reading(config.weather, attr='temperature') %}
"""

SUMMARY = READINGS + """\
{% set ns = namespace(temps=[]) %}
{% for room in config.rooms %}
  {% set t = reading(room.temp) %}
  {% if t is number %}
    {% set ns.temps = ns.temps + [(t, room.name)] %}
  {% endif %}
{% endfor %}
{% if ns.temps %}
{% set warm = ns.temps | max %}
{% set target = reading(config.thermostat, attr='temperature') %}
## {{ warm[1] }} · {{ warm[0] | round(1) }} °C
Warmest indoors · {{ ns.temps | count }} of {{ config.rooms | count }} rooms reporting
{% if target is number and states(config.thermostat) in ('heat', 'cool', 'auto') %}

{{ '%+.1f°' | format(warm[0] - target) }} relative to the **{{ target | round(1) }} °C** thermostat setting
{% endif %}
{% else %}
## No recent indoor readings
{% endif %}

<ha-icon icon="mdi:weather-partly-cloudy"></ha-icon> Outside **{{ outside | round(1) ~ ' °C' if outside is number else outside }}** · MET
{% for alert in config.reminders %}
{% if alert.entity and states(alert.entity) == 'on' %}

<ha-alert alert-type="warning">{{ alert.message }}</ha-alert>
{% endif %}
{% endfor %}
"""

FLOOR = READINGS + """\
{% set ns = namespace(rh=[], rows=[], history=[]) %}
{% for room in config.rooms %}
  {% set t = reading(room.temp) %}
  {% set h = reading(room.rh) %}
  {% if h is number %}
    {% set ns.rh = ns.rh + [h] %}
  {% endif %}
  {% set delta = '%+.1f°' | format(t - outside) if t is number and outside is number else '—' %}
  {% set temp = '%.1f°' | format(t) if t is number else t %}
  {% set rh = h | round(1) ~ '%' if h is number else h %}
  {% set sensors = [room.temp, room.rh] | select | join(',') %}
  {% if sensors %}{% set ns.history = ns.history + [sensors] %}{% endif %}
  {% set label = '[' ~ room.name ~ '](/history?entity_id=' ~ sensors ~ ')' if sensors else room.name %}
  {% set ns.rows = ns.rows + ['| ' ~ label ~ ' | **' ~ temp ~ '** | ' ~ delta ~ ' | ' ~ rh ~ ' |'] %}
{% endfor %}
{% if config.band %}
{% set lo, hi = config.band %}
{% if ns.rh %}
{% set avg = (ns.rh | sum / (ns.rh | count)) | round(1) %}
{% set status = 'Low' if avg < lo else 'High' if avg > hi else 'In range' %}
<ha-alert alert-type="{{ 'success' if lo <= avg <= hi else 'warning' }}">{{ avg }}% RH · {{ status }}</ha-alert>
{% else %}
<ha-alert alert-type="warning">No recent humidity readings</ha-alert>
{% endif %}

RH range **{{ lo }}–{{ hi }}%** · {{ ns.rh | count }} of {{ config.expected }} sensors reporting

{% set plan %}{% include 'climate_floorplans.jinja' ignore missing %}{% endset %}
{% if plan | trim %}
{% set image %}<img alt="{{ config.floor }} temperature and humidity" width="100%" src="data:image/svg+xml;base64,{{ plan | trim | base64_encode }}">{% endset %}
{% if ns.history %}<a href="/history?entity_id={{ ns.history | join(',') }}">{{ image }}</a>{% else %}{{ image }}{% endif %}
{% endif %}
{% endif %}

| Room | °C | vs outside | RH |
|:---|---:|---:|---:|
{{ ns.rows | join('\\n') }}
"""

# Use local wall-clock boundaries. The browser's History panel accepts ISO
# datetimes, including the different UTC offsets on clock-change nights.
NIGHT = """\
{% set start = today_at('21:00') - timedelta(days=1) %}
{% set end = [now(), today_at('08:00')] | min %}
{% set midnight = today_at('00:00') %}
{% set url = '/history?entity_id=' ~ (config.sensors | join(',')) ~ '&start_date=' ~ (start.isoformat() | urlencode) ~ '&end_date=' %}
## {{ start.strftime('%a %b %-d') }} · 9 pm to {{ end.strftime('%-I:%M %p') | lower }}

[Bedtime · 9 pm to midnight]({{ url }}{{ midnight.isoformat() | urlencode }}) · [{{ 'Night so far' if end < today_at('08:00') else 'Full night' }}]({{ url }}{{ end.isoformat() | urlencode }})

{% if not config.bedroom or not has_value(config.bedroom) or as_timestamp(states[config.bedroom].last_reported) < as_timestamp(now()) - config.stale_hours * 3600 %}
<ha-alert alert-type="warning">No recent bedroom reading. A flat line may be a held value.</ha-alert>
{% endif %}
"""

SENSOR_HEALTH = """\
{% set ns = namespace(rows=[]) %}
{% for room in config.rooms %}
  {% set sensor = room.temp or room.rh %}
  {% set age = relative_time(states[sensor].last_reported) ~ ' ago' if sensor and has_value(sensor) else 'Offline' %}
  {% set battery = states(room.battery) if room.battery else none %}
  {% set level = battery ~ '%' if is_number(battery) else '—' %}
  {% set ns.rows = ns.rows + ['| ' ~ room.name ~ ' | ' ~ age ~ ' | ' ~ level ~ ' |'] %}
{% endfor %}
| Shelly H&T | Last report | Battery |
|:---|---:|---:|
{{ ns.rows | join('\\n') }}
"""


def heading(label, icon):
    return {"type": "heading", "heading": label, "icon": f"mdi:{icon}"}


def markdown(content, **config):
    return {"type": "markdown", "content": content, **config}


def graph(title, series, hours=36):
    entities = [{"entity": eid, "name": name} for eid, name in series if eid]
    if not entities:
        return markdown(f"**{title}** — No sensors registered.")
    return {
        "type": "history-graph",
        "title": title,
        "hours_to_show": hours,
        "entities": entities,
    }


def section(*cards):
    return {"type": "grid", "cards": list(cards)}


def view(title, path, sections, header=None):
    result = {
        "title": title,
        "path": path,
        "type": "sections",
        "max_columns": 2,
        "sections": sections,
    }
    if header:
        result["header"] = {"layout": "start", "card": {**header, "text_only": True}}
    return result


def dashboard(entities, devices):
    ids = sources(entities, devices)

    def room(area):
        return {
            "area": area,
            "name": area.replace("_", " ").title(),
            "temp": ids.get((area, "temperature")),
            "rh": ids.get((area, "humidity")),
        }

    def floor(title, areas, icon, expected):
        return section(
            heading(title, icon),
            markdown(
                FLOOR,
                floor=title,
                rooms=[room(a) for a in areas],
                weather=ids.get("weather"),
                stale_hours=STALE_HOURS,
                band=BANDS[title],
                expected=expected,
            ),
        )

    def tiles(*items):
        cards = []
        for key, name, icon in items:
            if key not in ids:
                cards.append(markdown(f"**{name}** — No matching entity."))
                continue
            # Explicitly override the default toggle on the icon of a switch.
            action = "more-info" if key != "aux_heating" else "none"
            cards.append(
                {
                    "type": "tile",
                    "entity": ids[key],
                    "name": name,
                    "icon": f"mdi:{icon}",
                    "tap_action": {"action": action},
                    "icon_tap_action": {"action": action},
                    "grid_options": {
                        "columns": 12 if key in ("climate", "humidifier") else 6
                    },
                }
            )
        return cards

    indoor = [room(a) for a in UPSTAIRS + BASEMENT]
    overview = view(
        "Rooms",
        "rooms",
        [
            floor("Upstairs", UPSTAIRS, "home-floor-1", len(UPSTAIRS_SHELLYS)),
            floor("Basement", BASEMENT, "home-floor-b", len(BASEMENT)),
            section(
                heading("Climate controls", "thermostat"),
                *tiles(
                    ("climate", "Hallway thermostat", "thermostat"),
                    ("humidifier", "Laundry dehumidifier", "air-humidifier-off"),
                ),
            ),
            section(
                heading("Garage", "garage"),
                markdown(
                    FLOOR,
                    rooms=[room("garage")],
                    weather=ids.get("weather"),
                    band=None,
                    stale_hours=STALE_HOURS,
                ),
                markdown(
                    f"Tap a room for its history. Floor averages exclude the garage, offline sensors and reports older than {STALE_HOURS} hours.",
                    text_only=True,
                ),
            ),
        ],
        markdown(
            SUMMARY,
            rooms=indoor,
            weather=ids.get("weather"),
            thermostat=ids.get("climate"),
            stale_hours=STALE_HOURS,
            reminders=[
                {"entity": ids.get(key), "message": message}
                for key, message in (
                    ("full_dust", "Dust alert · Check the HVAC filter."),
                    ("filter_cleaning_reminder", "Clean the dehumidifier filter."),
                    ("tank_full", "Empty the dehumidifier tank."),
                )
            ],
        ),
    )

    sensors = [r[k] for r in indoor for k in ("temp", "rh") if r[k]]
    night = view(
        "Overnight",
        "overnight",
        [
            section(
                heading("Sleeping area", "bed-king-outline"),
                graph(
                    "Bedroom and hallway · 36 h",
                    [
                        (r["temp"], r["name"])
                        for r in [room("bedroom"), room("hallway")]
                    ],
                ),
                graph(
                    "Bedroom humidity · 36 h",
                    [(ids.get(("bedroom", "humidity")), "Bedroom")],
                ),
            ),
            section(
                heading("Around the house", "home-thermometer-outline"),
                graph(
                    "Room temperatures · 36 h", [(r["temp"], r["name"]) for r in indoor]
                ),
                graph("Room humidity · 36 h", [(r["rh"], r["name"]) for r in indoor]),
            ),
        ],
        (
            markdown(
                NIGHT,
                sensors=sensors,
                bedroom=ids.get(("bedroom", "temperature")),
                stale_hours=STALE_HOURS,
            )
            if sensors
            else None
        ),
    )

    equipment = view(
        "Equipment",
        "equipment",
        [
            section(
                heading("Heat pump and furnace", "hvac"),
                *tiles(
                    ("climate", "Hallway thermostat", "thermostat"),
                    ("aux_heating", "Auxiliary setting", "heat-wave"),
                    ("compressor_frequency", "Compressor", "sine-wave"),
                    ("indoor_fan_speed", "Indoor fan", "fan"),
                    ("full_dust", "Filter dust alert", "air-filter"),
                ),
                markdown(
                    "The thermostat reports a mode and auxiliary setting. Neither identifies which heat source is running. Check the HVAC filter if the dust alert appears.",
                    text_only=True,
                ),
            ),
            section(
                heading("Laundry room", "water-percent"),
                *tiles(
                    ("humidifier", "Dehumidifier", "air-humidifier-off"),
                    ("fan_speed", "Fan speed", "fan"),
                    ("tank_level", "Tank level", "cup-water"),
                    ("tank_full", "Tank full", "water-alert-outline"),
                    ("filter_cleaning_reminder", "Filter cleaning", "air-filter"),
                ),
                markdown(
                    "The filter reminder applies to the dehumidifier. No service sensor is registered for the whole-home humidifier.",
                    text_only=True,
                ),
            ),
            section(
                heading("Room sensors", "access-point"),
                markdown(
                    SENSOR_HEALTH,
                    rooms=[
                        {**room(area), "battery": ids.get((area, "battery"))}
                        for area in UPSTAIRS_SHELLYS + BASEMENT_SHELLYS + GARAGE
                    ],
                ),
            ),
        ],
    )
    return {"views": [overview, night, equipment]}
