import json
import os
import subprocess
import tempfile
from pathlib import Path


directory = Path("/opt/pi-homelab/monitoring/textfile")
destination = directory / "disk-smart.prom"
partition = Path("/dev/disk/by-uuid") / os.environ["DISK_UUID"]
metrics = []

if partition.exists():
    parent = subprocess.check_output(
        ["/usr/bin/lsblk", "-n", "-o", "PKNAME", str(partition.resolve())],
        text=True,
    ).strip()
    if parent.startswith("sd") and len(parent) == 3 and parent[-1].islower():
        result = subprocess.run(
            ["/usr/bin/sudo", "-n", "/usr/sbin/smartctl", "-j", "-H", "-A", "-d", "sat",
             f"/dev/{parent}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.stdout:
            status = json.loads(result.stdout)
            healthy = status.get("smart_status", {}).get("passed")
            temperature = status.get("temperature", {}).get("current")
            if isinstance(healthy, bool):
                metrics.append(f"homelab_disk_smart_healthy {int(healthy)}")
            if isinstance(temperature, (float, int)):
                metrics.append(f"homelab_disk_smart_temperature_celsius {temperature}")

with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as temporary:
    temporary.write("".join(f"{metric}\n" for metric in metrics))
temporary_path = Path(temporary.name)
temporary_path.chmod(0o644)
temporary_path.replace(destination)
