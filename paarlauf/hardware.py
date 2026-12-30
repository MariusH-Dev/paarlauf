"""Optional, local host observations. No device IDs or process inventories."""

import csv
import json
import os
import platform
import re
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from .exchange import digest
from .local import persist
from .report import number, read_input, record, require

PROC = Path("/proc")
POWER = Path("/sys/class/powercap")
KEYS = (
    "cpu",
    "cores",
    "ram_bytes",
    "gpu",
    "vram_bytes",
    "unified",
    "os",
    "arch",
    "python",
    "node",
    "docker",
)


def command(*args, timeout=4):
    """Run fixed inventory commands in an empty directory with no account environment."""
    env = {"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C"}
    try:
        with tempfile.TemporaryDirectory() as work:
            output = subprocess.check_output(
                args,
                cwd=work,
                env=env,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return output.strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None


def read(path):
    try:
        return path.read_text().strip()
    except (OSError, UnicodeError):
        return ""


def integer(raw):
    return int(raw) if raw and re.fullmatch(r"[0-9]{1,20}", raw) else None


def version(raw):
    found = re.search(r"[0-9]+(?:\.[0-9]+){1,3}", raw or "")
    return found[0] if found else None


def model(raw):
    if isinstance(raw, str) and raw.isprintable() and 0 < len(raw.strip()) <= 160:
        return raw.strip()
    return None


def nvidia(fields):
    text = command("nvidia-smi", "--query-gpu=" + fields, "--format=csv,noheader,nounits")
    if text:
        try:
            row = next(csv.reader([text.splitlines()[0]], skipinitialspace=True))
            if len(row) == 2:
                return row
        except csv.Error:
            pass
    return None, None


def mac_gpu():
    text = command("/usr/sbin/system_profiler", "SPDisplaysDataType", "-json")
    try:
        display = json.loads(text or "{}")["SPDisplaysDataType"][0]
        gpu = model(display.get("sppci_model"))
        if gpu and gpu.startswith("Apple M"):
            return gpu, None, True
        match = re.fullmatch(r"([0-9]{1,6}) (MB|GB)", str(display.get("spdisplays_vram")))
        if match:
            return gpu, int(match[1]) * (1024**2 if match[2] == "MB" else 1024**3), False
        return gpu, None, None
    except (KeyError, IndexError, AttributeError, ValueError, RecursionError, TypeError):
        return None, None, None


def linux_memory():
    pairs = re.findall(r"^(MemTotal|MemAvailable):\s+([0-9]{1,20}) kB$", read(PROC / "meminfo"), re.M)
    data = {k: int(n) * 1024 for k, n in pairs}
    total, available = data.get("MemTotal"), data.get("MemAvailable")
    used = total - available if total and available is not None and available <= total else None
    return total, used


def metric(value, source):
    return dict(value=value, source=source)


def profile():
    system = platform.system()
    cpu = ram = gpu = vram = unified = None
    cpu_source = ram_source = gpu_source = "Keine unterstützte Systemabfrage"
    os_version = version(platform.release())
    if system == "Darwin":
        system, os_version = "macOS", version(platform.mac_ver()[0])
        cpu = model(command("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"))
        ram = integer(command("/usr/sbin/sysctl", "-n", "hw.memsize"))
        gpu, vram, unified = mac_gpu()
        cpu_source = ram_source = "sysctl"
        gpu_source = "system_profiler · erste GPU"
    elif system == "Linux":
        found = re.search(r"^(?:model name|Hardware)[ \t]*:[ \t]*(.+)$", read(PROC / "cpuinfo"), re.M)
        cpu = model(found[1]) if found else None
        ram, _ = linux_memory()
        name, mib = nvidia("name,memory.total")
        gpu = model(name) if name not in ("[N/A]", "[Not Supported]") else None
        vram = integer(mib)
        if vram is not None:
            vram *= 1024**2
        cpu_source, ram_source, gpu_source = "/proc/cpuinfo", "/proc/meminfo", "nvidia-smi · erste GPU"
    fields = dict(
        cpu=metric(cpu, cpu_source),
        cores=metric(os.cpu_count(), "os.cpu_count · logisch"),
        ram_bytes=metric(ram, ram_source),
        gpu=metric(gpu, gpu_source),
        vram_bytes=metric(vram, gpu_source),
        unified=metric(unified, gpu_source),
        os=metric(" ".join(filter(None, (system, os_version))), "platform"),
        arch=metric(model(platform.machine()), "platform"),
        python=metric(platform.python_version(), "platform"),
        node=metric(version(command("node", "--version")), "node --version"),
        docker=metric(version(command("docker", "--version")), "docker --version · CLI"),
    )
    return dict(fingerprint=digest(fields), fields=fields)


def cpu_counters():
    # Ignore guest and guest_nice, already included in user and nice.
    line = read(PROC / "stat").partition("\n")[0].split()
    if len(line) < 9 or line[0] != "cpu":
        return None
    ticks = [integer(raw) for raw in line[1:9]]
    if None in ticks:
        return None
    return sum(ticks), ticks[3] + ticks[4]


def cpu_load(before, after):
    if before and after:
        total, idle = after[0] - before[0], after[1] - before[1]
        if total > 0 and 0 <= idle <= total:
            return round(100 * (total - idle) / total, 2)
    return None


def mac_cpu(seconds):
    # The first report is cumulative. Only use the second, measured interval.
    text = command("/usr/sbin/iostat", "-C", "-c", "2", "-w", str(seconds), timeout=seconds + 4)
    lines = [line.split() for line in (text or "").splitlines()]
    if len(lines) >= 3 and "id" in lines[-3]:
        column = lines[-3].index("id")
        if len(lines[-1]) > column and lines[-3][column - 2 : column] == ["us", "sy"]:
            idle = integer(lines[-1][column])
            if idle is not None and idle <= 100:
                return 100 - idle
    return None


def mac_memory():
    text = command("/usr/bin/vm_stat") or ""
    keys = ("page size of", "Pages active:", "Pages wired down:", "Pages occupied by compressor:")
    values = [re.search(key + r"\s+([0-9]{1,20})\b", text) for key in keys]
    if all(values):
        return int(values[0][1]) * sum(int(v[1]) for v in values[1:])
    return None


def energy_counters():
    """Only count CPU package domains. Core and other subdomains can overlap."""
    packages = {}
    try:
        for folder in POWER.glob("*-rapl:*"):
            if not re.fullmatch(r"(?:intel|amd)-rapl:[0-9]+", folder.name):
                continue
            name = read(folder / "name")
            if not name:
                return {}
            if not re.fullmatch(r"package-[0-9]+", name):
                continue
            current = integer(read(folder / "energy_uj"))
            limit = integer(read(folder / "max_energy_range_uj"))
            if current is None or name in packages or limit and current > limit:
                return {}
            packages[name] = (current, limit)
    except OSError:
        return {}
    return packages


def joules(before, after):
    if not before or before.keys() != after.keys():
        return None
    total = 0
    for name, (start, limit) in before.items():
        end, last_limit = after[name]
        if limit != last_limit or end < start and not limit:
            return None
        total += end - start + (limit if end < start else 0)
    return total / 1_000_000


def monitor(seconds, eur_kwh=None):
    """Read host-wide measurements, separate from any program or provider accounting."""
    require(type(seconds) is int and 1 <= seconds <= 10, "sample interval")
    if eur_kwh is not None:
        number(eur_kwh, "tariff")
    system = platform.system()
    cpu = ram = gpu = vram = energy = None
    cpu_source = ram_source = gpu_source = "Keine unterstützte Systemabfrage"
    energy_source = "Keine lesbaren RAPL-Paketdaten"
    start = time.monotonic()
    if system == "Linux":
        ticks, counters = cpu_counters(), energy_counters()
        time.sleep(seconds)
        energy = joules(counters, energy_counters())
        cpu = cpu_load(ticks, cpu_counters())
        _, ram = linux_memory()
        if energy is not None:
            energy_source = "RAPL · CPU-Pakete"
        load, mib = nvidia("utilization.gpu,memory.used")
        gpu, vram = integer(load), integer(mib)
        if gpu is not None and gpu > 100:
            gpu = None
        if vram is not None:
            vram *= 1024**2
        cpu_source = "/proc/stat · ohne I/O-Wartezeit"
        ram_source = "/proc/meminfo · Gesamt − verfügbar"
        gpu_source = "nvidia-smi · erste GPU"
    elif system == "Darwin":
        cpu, ram = mac_cpu(seconds), mac_memory()
        cpu_source = "iostat · 100 − Leerlauf"
        ram_source = "vm_stat · aktiv, fest zugewiesen und komprimiert"
        gpu_source = "macOS · keine unterstützte GPU-Auslastungsabfrage"
        energy_source = "macOS · keine Energiemessung ohne Zusatzrechte"
    cost = energy / 3_600_000 * eur_kwh if energy is not None and eur_kwh is not None else None
    fields = dict(
        cpu_pct=metric(cpu, cpu_source),
        ram_used_bytes=metric(ram, ram_source),
        gpu_pct=metric(gpu, gpu_source),
        vram_used_bytes=metric(vram, gpu_source),
        energy_j=metric(energy, energy_source),
        cost_eur=metric(cost, "CPU-Energie × Stromtarif"),
    )
    return dict(seconds=round(time.monotonic() - start, 3), eur_kwh=eur_kwh, fields=fields)


def storage(root, name):
    folder = root / "hardware"
    path = folder / name
    require(not folder.is_symlink() and not path.is_symlink(), "hardware path")
    require(not path.exists() or path.is_file() and path.stat().st_size <= 16384, "hardware file")
    return path


def cached_profile(root):
    try:
        path = storage(root, "profile.json")
        if not path.exists():
            return None
        result = read_input(path, "profile")
        record(result, "profile", ("fingerprint", "fields"))
        record(result["fields"], "hardware", KEYS)
        for key, row in result["fields"].items():
            record(row, "metric", ("value", "source"))
            require(model(row["source"]), "metric source")
            value = row["value"]
            if value is not None:
                if key in ("cores", "ram_bytes", "vram_bytes"):
                    number(value, "hardware count", integer=True)
                elif key == "unified":
                    require(type(value) is bool, "unified memory")
                else:
                    require(model(value), "hardware label")
        require(result["fingerprint"] == digest(result["fields"]), "hardware fingerprint")
        return result
    except (OSError, RecursionError, ValueError, OverflowError):
        return None


def bind_profile(root, plan):
    profile = cached_profile(root)
    if profile:
        plan["conditions"]["environment"] += " host-" + profile["fingerprint"]


def tariff(raw):
    record(raw, "settings", ("eur_kwh",))
    value = raw["eur_kwh"]
    if value is not None:
        number(value, "tariff")
        require(value <= 1_000_000, "tariff")
    return value


def api(live, method, path, data):
    require(method == "POST", "hardware request")
    root = live.workspace
    settings = storage(root, "settings.json")
    if path == "/api/hardware/settings":
        rate = tariff(data)
        settings.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        persist(settings, dict(eur_kwh=rate))
        return dict(eur_kwh=rate)
    rate = tariff(read_input(settings, "settings")) if settings.exists() else None
    if path == "/api/hardware/monitor":
        record(data, "monitor", ("seconds",))
        return monitor(data["seconds"], rate)
    require(path == "/api/hardware/profile", "hardware action")
    record(data, "profile", ())
    output = storage(root, "profile.json")
    snapshot = profile()
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    persist(output, snapshot)
    return dict(profile=snapshot, eur_kwh=rate)


def run(args):
    live = SimpleNamespace(workspace=args.workspace)
    if args.eur_kwh is not None:
        api(live, "POST", "/api/hardware/settings", dict(eur_kwh=args.eur_kwh))
    data = dict(seconds=args.seconds) if args.action == "monitor" else {}
    return api(live, "POST", "/api/hardware/" + args.action, data)


def commands(sub):
    actions = sub.add_parser("hardware", help="inspect and sample this host").add_subparsers(
        dest="action", required=True
    )
    for action in ("profile", "monitor"):
        p = actions.add_parser(action)
        p.set_defaults(run=run)
        p.add_argument("--workspace", type=Path, default=Path("runs/ui"))
        p.add_argument("--eur-kwh", type=float, help="save a local EUR/kWh tariff")
        if action == "monitor":
            p.add_argument("--seconds", type=int, default=1, choices=range(1, 11))
