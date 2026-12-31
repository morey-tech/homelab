"""Exercise generated Lovelace cards with local Home Assistant-like state objects."""

import base64
from datetime import datetime, timedelta
import math
import re
from types import SimpleNamespace
import unittest
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from jinja2 import DictLoader, StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment
import yaml

from climate_dashboard import dashboard, sources

ZONE = ZoneInfo("America/Toronto")


class States(dict):
    def __call__(self, entity):
        return self[entity].state if entity in self else "unknown"


def as_function(macro):
    def call(*args, **kwargs):
        results = []
        macro(*args, **kwargs, returns=results.append)
        (result,) = results
        return result

    return call


def number(value):
    try:
        return math.isfinite(float(value))
    except (ValueError, TypeError):
        return False


def render(card, states, now, templates=None):
    env = ImmutableSandboxedEnvironment(
        loader=DictLoader(templates or {}),
        undefined=StrictUndefined,
        extensions=["jinja2.ext.do"],
    )
    env.filters["as_function"] = as_function
    env.filters["base64_encode"] = lambda s: base64.b64encode(s.encode()).decode()
    return (
        env.from_string(card["content"])
        .render(
            config=card,
            states=states,
            has_value=lambda e: states(e) not in ("unknown", "unavailable"),
            state_attr=lambda e, attr: getattr(states[e], attr, None),
            is_number=number,
            now=lambda: now,
            as_timestamp=datetime.timestamp,
            timedelta=timedelta,
            relative_time=lambda t: f"{int((now-t).total_seconds() // 60)} minutes",
            today_at=lambda t: datetime.combine(
                now.date(), datetime.strptime(t, "%H:%M").time(), ZONE
            ),
        )
        .strip()
    )


class ClimateDashboardTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 3, 8, 10, tzinfo=ZONE)
        self.states = States()
        self.devices = []
        self.entities = [{"entity_id": "weather.forecast_home", "platform": "met"}]
        self.set_state("weather.forecast_home", "cloudy", temperature=-2)
        for area, temp, rh in [
            ("bedroom", 22, 38),
            ("server_room", 23, 31),
            ("office", 27, 60),
            ("kitchen", 21, 42),
            ("garage", 35, 90),
        ]:
            self.devices.append({"id": area, "area_id": area, "model": "Shelly H&T"})
            for metric, value in [("temperature", temp), ("humidity", rh)]:
                eid = f"sensor.{area}_{metric}"
                self.entities.append(
                    {
                        "entity_id": eid,
                        "device_id": area,
                        "platform": "shelly",
                        "original_device_class": metric,
                    }
                )
                self.set_state(eid, value)
        self.devices.extend(
            [
                {"id": "heat", "area_id": "hallway", "model": "Air Conditioner"},
                {"id": "dry", "area_id": "laundry_room", "model": "Dehumidifier"},
            ]
        )
        for device, eid, key, metric in [
            ("heat", "climate.hall", "climate", None),
            ("heat", "sensor.inside", "indoor_temperature", "temperature"),
            ("heat", "sensor.coil", "indoor_coil_temperature", "temperature"),
            ("heat", "sensor.outside", "outdoor_temperature", "temperature"),
            ("heat", "switch.aux", "aux_heating", None),
            ("heat", "binary_sensor.dust", "full_dust", "problem"),
            ("heat", "button.reset", "reset_filter", None),
            ("dry", "humidifier.laundry", "humidifier", "dehumidifier"),
            ("dry", "sensor.laundry", None, "temperature"),
            ("dry", "sensor.rh", None, "humidity"),
            ("dry", "binary_sensor.filter", "filter_cleaning_reminder", "problem"),
        ]:
            self.entities.append(
                {
                    "device_id": device,
                    "entity_id": eid,
                    "platform": "midea",
                    "translation_key": key,
                    "original_device_class": metric,
                }
            )
        self.set_state("sensor.inside", 21)
        self.set_state("sensor.laundry", 18)
        self.set_state("sensor.rh", 39)
        self.rooms, self.night, self.equipment = yaml.safe_load(
            yaml.safe_dump(dashboard(self.entities, self.devices))
        )["views"]

    def set_state(self, eid, value, age=0, **attrs):
        self.states[eid] = SimpleNamespace(
            state=str(value), last_reported=self.now - timedelta(hours=age), **attrs
        )

    def floor(self, index):
        return render(self.rooms["sections"][index]["cards"][1], self.states, self.now)

    def test_live_comparison_and_separate_humidity_bands(self):
        summary = render(self.rooms["header"]["card"], self.states, self.now)
        self.assertIn("Server Room · 23.0 °C", summary)
        self.assertIn("-2.0 °C", summary)
        upstairs = self.floor(0)
        self.assertIn("40.0% RH · In range", upstairs)
        self.assertIn("2 of 2", upstairs)
        self.assertIn("**22.0°** | +24.0°", upstairs)
        self.assertNotIn("Garage", upstairs)
        self.assertNotIn("Server Room", upstairs)
        self.assertIn("35.0% RH · In range", self.floor(1))
        self.assertIn("2 of 2", self.floor(1))

    def test_server_room_is_distinct_from_office(self):
        self.assertIn(
            "[Server Room](/history?entity_id=sensor.server_room_temperature,"
            "sensor.server_room_humidity)",
            self.floor(1),
        )
        for graph in self.night["sections"][1]["cards"][1:]:
            self.assertIn(
                "Server Room", [series["name"] for series in graph["entities"]]
            )
        health = self.equipment["sections"][2]["cards"][1]
        self.assertIn("| Server Room |", render(health, self.states, self.now))

        for view in (self.rooms, self.night, self.equipment):
            self.assertNotIn("sensor.office_", str(view))

    def test_optional_floorplans_use_each_floors_readings_and_history(self):
        # A text-only test template keeps private room layouts out of Git.
        templates = {
            "climate_floorplans.jinja": (
                "<svg><title>{{ config.floor }}</title>"
                "{% for room in config.rooms %}"
                "<text>{{ room.area }} {{ reading(room.temp) }}</text>"
                "{% endfor %}</svg>"
            )
        }
        self.set_state("sensor.bedroom_temperature", 43, age=5)
        self.set_state("sensor.server_room_temperature", "unavailable")
        for index, title, label in [
            (0, "Upstairs", "bedroom Stale"),
            (1, "Basement", "server_room Offline"),
        ]:
            card = self.rooms["sections"][index]["cards"][1]
            self.assertNotIn("<img", self.floor(index))
            result = render(card, self.states, self.now, templates)
            data = re.search(r'data:image/svg\+xml;base64,([^"]+)', result)[1]
            svg = base64.b64decode(data, validate=True).decode()
            self.assertIn(f"<title>{title}</title>", svg)
            self.assertIn(f"<text>{label}</text>", svg)
            self.assertNotIn("43", svg)
            ids = [
                room[key]
                for room in card["rooms"]
                for key in ("temp", "rh")
                if room[key]
            ]
            self.assertIn(f'<a href="/history?entity_id={",".join(ids)}">', result)
        garage = self.rooms["sections"][3]["cards"][1]
        self.assertNotIn("<img", render(garage, self.states, self.now, templates))

    def test_missing_and_stale_readings_never_become_zero(self):
        self.set_state("sensor.bedroom_temperature", "unavailable")
        self.set_state("sensor.server_room_temperature", 41, age=5)
        self.set_state("sensor.server_room_humidity", 85, age=5)
        self.set_state("sensor.bedroom_humidity", "unknown")
        del self.states["weather.forecast_home"]
        upstairs = self.floor(0)
        for label in (
            "Offline",
            "42.0% RH · In range",
            "1 of 2",
            "**21.0°** | —",
        ):
            self.assertIn(label, upstairs)
        basement = self.floor(1)
        self.assertIn("Stale", basement)
        self.assertIn("39.0% RH · In range", basement)
        self.assertIn("1 of 2", basement)
        self.assertNotIn(
            "41.0", render(self.rooms["header"]["card"], self.states, self.now)
        )
        self.set_state("sensor.kitchen_humidity", "nan")
        self.assertIn("No recent humidity", self.floor(0))
        self.assertIn(
            "No recent bedroom",
            render(self.night["header"]["card"], self.states, self.now),
        )

    def test_target_and_only_active_maintenance_alerts(self):
        self.set_state("climate.hall", "heat", temperature=21)
        self.set_state("binary_sensor.dust", "on")
        self.set_state("binary_sensor.filter", "off")
        card = self.rooms["header"]["card"]
        summary = render(card, self.states, self.now)
        self.assertIn("+2.0° relative to", summary)
        self.assertIn("Check the HVAC filter", summary)
        self.assertNotIn("Clean the dehumidifier", summary)
        self.set_state("climate.hall", "off", temperature=21)
        self.set_state("binary_sensor.dust", "unavailable")
        self.set_state("binary_sensor.filter", "on")
        summary = render(card, self.states, self.now)
        self.assertNotIn("relative to", summary)
        self.assertNotIn("Check the HVAC filter", summary)
        self.assertIn("Clean the dehumidifier", summary)

    def test_humidity_boundaries_by_floor(self):
        for value, upstairs, basement in [
            (29, "Low", "Low"),
            (30, "Low", "In range"),
            (39, "Low", "In range"),
            (40, "In range", "In range"),
            (55, "In range", "In range"),
            (56, "High", "High"),
        ]:
            with self.subTest(humidity=value):
                for area in ("bedroom", "kitchen", "server_room"):
                    self.set_state(f"sensor.{area}_humidity", value)
                self.set_state("sensor.rh", value)
                self.assertIn(f"{value}.0% RH · {upstairs}", self.floor(0))
                self.assertIn(f"{value}.0% RH · {basement}", self.floor(1))

    def test_local_bedtime_and_night_across_clock_change(self):
        header = self.night["header"]["card"]
        text = render(header, self.states, self.now)
        links = [
            parse_qs(urlsplit(url).query)
            for url in re.findall(r"\((/history\?[^)]+)\)", text)
        ]
        bedtime, night = links
        self.assertIn("sensor.bedroom_temperature", night["entity_id"][0])
        self.assertEqual(bedtime["start_date"], ["2026-03-07T21:00:00-05:00"])
        self.assertEqual(bedtime["end_date"], ["2026-03-08T00:00:00-05:00"])
        self.assertEqual(night["end_date"], ["2026-03-08T08:00:00-04:00"])
        self.assertIn(
            "Night so far", render(header, self.states, self.now.replace(hour=5))
        )
        graphs = [
            c
            for s in self.night["sections"]
            for c in s["cards"]
            if c["type"] == "history-graph"
        ]
        self.assertEqual(len(graphs), 4)
        for graph in graphs:
            self.assertEqual(graph["hours_to_show"], 36)
            self.assertTrue(0 < len(graph["entities"]) <= 8)
        self.assertNotIn("sensor.coil", str(graphs))
        self.assertNotIn("sensor.outside", str(graphs))

    def test_equipment_and_safe_actions(self):
        cards = [c for s in self.equipment["sections"] for c in s["cards"]]
        tiles = {c["entity"]: c for c in cards if c["type"] == "tile"}
        self.assertTrue(
            {
                "binary_sensor.dust",
                "binary_sensor.filter",
                "climate.hall",
                "humidifier.laundry",
            }
            <= tiles.keys()
        )
        self.assertNotIn("button.reset", tiles)
        self.assertEqual(tiles["switch.aux"]["icon_tap_action"]["action"], "none")
        for card in cards:
            if card["type"] == "markdown":
                render(card, self.states, self.now)

    def test_resolve_area_overrides_and_skip_ambiguous_or_disabled_sources(self):
        sensor = next(
            e for e in self.entities if e["entity_id"] == "sensor.office_temperature"
        )
        sensor["area_id"] = "bedroom"
        self.assertNotIn(
            ("bedroom", "temperature"), sources(self.entities, self.devices)
        )
        sensor["hidden_by"] = "user"
        self.assertEqual(
            sources(self.entities, self.devices)["bedroom", "temperature"],
            "sensor.bedroom_temperature",
        )
        self.devices[0]["disabled_by"] = "user"
        self.assertNotIn(
            ("bedroom", "temperature"), sources(self.entities, self.devices)
        )
        for view in dashboard([], [])["views"]:
            for section in view["sections"]:
                for card in section["cards"]:
                    if card["type"] == "markdown":
                        render(card, States(), self.now)
                    self.assertNotIn(card["type"], ("history-graph", "tile"))
