"""Check VolSync routing with amtool and a dummy Discord URL, entirely offline."""

import re
import subprocess
import tempfile
from pathlib import Path

import yaml


root = Path(__file__).resolve().parents[1]
secret = yaml.safe_load((root / "alertmanager-external-secret.yaml").read_text())
template = secret["spec"]["target"]["template"]["data"]["alertmanager.yaml"]
rendered = template.replace("{{ .discordWebhookUrl | toJson }}", '"https://example.invalid/hook"')
rendered = re.sub(r"{{ `(.+?)` }}", r"\1", rendered)
config = yaml.safe_load(rendered)
discord = [r for r in config["receivers"] if "discord_configs" in r]
assert len(discord) == 1 and discord[0]["name"] == "VolSync"
(hook,) = discord[0]["discord_configs"]
assert hook["webhook_url"] == "https://example.invalid/hook"
assert hook["send_resolved"] and hook["title"].startswith("[ocp-home]")

rules_path = root.parents[1] / "applications/volsync/controller/monitoring.yaml"
rules = next(r for r in yaml.safe_load_all(rules_path.read_text()) if r["kind"] == "PrometheusRule")
alerts = [r for g in rules["spec"]["groups"] for r in g["rules"] if "alert" in r]
assert alerts
cases = [(r["alert"], r["labels"]["severity"], "VolSync") for r in alerts]
cases.extend([
    ("KubeJobFailed", "warning", "Default"),
    ("VolSyncJobFailedExtra", "warning", "Default"),
    ("KubeJobFailed", "critical", "Critical"),
    ("Watchdog", "none", "Watchdog"),
])

with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "alertmanager.yaml"
    path.write_text(rendered)
    subprocess.run(["amtool", "check-config", str(path)], check=True)
    subprocess.run([
        "amtool", "template", "render", f"--template.glob={temp}/*.tmpl",
        f"--template.text={hook['title']}",
    ], check=True)
    for alert, severity, receiver in cases:
        namespace = "demo" if alert.startswith("VolSyncJob") else "volsync"
        subprocess.run([
            "amtool", "config", "routes", "test", f"--config.file={path}",
            f"--verify.receivers={receiver}", f"alertname={alert}",
            f"severity={severity}", f"namespace={namespace}",
        ], check=True)
