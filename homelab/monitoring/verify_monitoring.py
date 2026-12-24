import base64
import json
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path


def get_json(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.load(response)


def query(expression):
    params = urllib.parse.urlencode({"query": expression})
    result = get_json(f"http://127.0.0.1:9090/api/v1/query?{params}")
    assert result["status"] == "success", expression
    samples = result["data"]["result"]
    assert samples, expression
    return [float(sample["value"][1]) for sample in samples]


tailnet_ip = subprocess.check_output(["tailscale", "ip", "-4"], text=True).strip()
password = Path("/opt/pi-homelab/monitoring/secrets/grafana-admin-password").read_text().strip()
authorization = base64.b64encode(f"admin:{password}".encode()).decode()
grafana = f"http://{tailnet_ip}:3000"
assert get_json(f"{grafana}/api/health")["database"] == "ok"
dashboard = get_json(f"{grafana}/api/dashboards/uid/raspberry-pi-homelab",
                     {"Authorization": f"Basic {authorization}"})["dashboard"]
assert len(dashboard["panels"]) == 10
assert query('up{job="raspberry-pi"}') == [1.0]
for metric in [
    'node_thermal_zone_temp{type="cpu-thermal"}',
    "node_memory_MemAvailable_bytes",
    'node_filesystem_avail_bytes{mountpoint="/mnt/hdd"}',
    'node_disk_read_bytes_total{device="sda"}',
    'node_network_receive_bytes_total{device="eth0"}',
    "homelab_disk_smart_healthy",
]:
    print(f"{metric}: {query(metric)}")
print(f"Grafana provisioned {len(dashboard['panels'])} panels")
