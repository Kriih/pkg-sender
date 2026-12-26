#!/usr/bin/env python3
"""PS4 PKG Sender — Servidor HTTP con soporte Range + panel web para Remote Package Installer."""

import argparse
from collections import deque
import glob
import hashlib
import http.server
import json
import os
import re
import socket
import socketserver
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
TASKS_PATH = os.path.join(BASE_DIR, "tasks.json")
APP_HTML_PATH = os.path.join(BASE_DIR, "app.html")
ABDM_DB_DIR = os.path.expanduser("~/.abdm/config/download_db/downloadlist")

PRESET_DIRS = [
    {"label": "ABDM", "path": os.path.expanduser("~/Downloads/ABDM")},
    {"label": "Downloads", "path": os.path.expanduser("~/Downloads")},
]

STATE_LOCK = threading.Lock()
FILE_SNAPSHOTS = {}    # full_path -> {"size": int, "blocks": int, "mtime": float, "seen_at": float}
DIR_REGISTRY = {}      # dir_id -> realpath
ACTIVE_STREAMS = {}    # stream_id -> active HTTP stream metadata (from this server)
TRANSFER_HISTORY = {}  # transfer_key -> deque[(ts, pos)] for rolling speed/ETA calculation
STREAM_COUNTER = 0
SERVER_PORT = 8088


def detect_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("192.168.1.1", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def register_dir(path: str) -> tuple[str, str]:
    real = os.path.realpath(os.path.expanduser(path))
    dir_id = hashlib.sha256(real.encode("utf-8")).hexdigest()[:12]
    with STATE_LOCK:
        DIR_REGISTRY[dir_id] = real
    return dir_id, real


def load_config() -> dict:
    default = {
        "ps4_ip": "192.168.1.100",
        "rpi_port": 12800,
        "pc_ip": detect_lan_ip(),
        "active_dir": PRESET_DIRS[0]["path"],
    }
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                default.update({k: v for k, v in saved.items() if v not in (None, "")})
        except (OSError, json.JSONDecodeError):
            pass
    for preset in PRESET_DIRS:
        register_dir(preset["path"])
    register_dir(default["active_dir"])
    return default


def save_config(cfg: dict) -> None:
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_PATH)


def load_tasks() -> list[dict]:
    if not os.path.isfile(TASKS_PATH):
        return []
    try:
        with open(TASKS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_tasks(tasks: list[dict]) -> None:
    tmp = TASKS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=2, ensure_ascii=False)
    os.replace(tmp, TASKS_PATH)


def library_dirs(cfg: dict) -> list[dict]:
    """Carpetas de la biblioteca: las rápidas (fijas) más las que agregó el usuario (config.json → "folders")."""
    out: list[dict] = []
    seen: set[str] = set()
    for preset in PRESET_DIRS:
        real = os.path.realpath(os.path.expanduser(preset["path"]))
        if real not in seen:
            seen.add(real)
            out.append({"path": real, "label": preset["label"], "fixed": True})
    for p in cfg.get("folders") or []:
        if not isinstance(p, str) or not p.strip():
            continue
        real = os.path.realpath(os.path.expanduser(p))
        if real not in seen:
            seen.add(real)
            out.append({"path": real, "label": os.path.basename(real) or real, "fixed": False})
    return out


def folder_from_input(raw: str) -> str:
    """Ruta real de la carpeta indicada; si pegan la ruta de un archivo, usa su carpeta."""
    raw = raw.strip()
    if raw.startswith("file://"):
        raw = urllib.parse.unquote(urllib.parse.urlsplit(raw).path)
    real = os.path.realpath(os.path.expanduser(raw))
    return os.path.dirname(real) if os.path.isfile(real) else real


def add_library_folder(cfg: dict, real_dir: str) -> bool:
    """Agrega la carpeta a cfg["folders"] si aún no está en la biblioteca. Devuelve True si la agregó."""
    if any(d["path"] == real_dir for d in library_dirs(cfg)):
        return False
    folders = [p for p in (cfg.get("folders") or []) if isinstance(p, str)]
    folders.append(real_dir)
    cfg["folders"] = folders
    return True


def is_marked_sent(cfg: dict, full_path: str, size: int) -> bool:
    rec = (cfg.get("sent") or {}).get(full_path)
    return bool(rec) and (not rec.get("size") or rec.get("size") == size)


def scan_library(cfg: dict, pc_ip: str, port: int) -> dict:
    dirs: list[dict] = []
    files: list[dict] = []
    for d in library_dirs(cfg):
        scan = scan_pkg_files(d["path"], pc_ip, port)
        dirs.append({**d, "dir_id": scan["dir_id"], "exists": scan["exists"], "error": scan.get("error", "")})
        for f in scan["files"]:
            full = os.path.join(scan["dir"], f["name"])
            files.append(
                {
                    **f,
                    "dir": scan["dir"],
                    "dir_id": scan["dir_id"],
                    "dir_label": d["label"],
                    "path": full,
                    "sent": is_marked_sent(cfg, full, f["size"]),
                }
            )
    # Archivos que ya no están en disco pero siguen en la biblioteca, atenuados: solo los que ya se
    # enviaron a la PS4 (borrados desde la app o desaparecidos). Los no enviados que se borran no dejan rastro.
    deleted = cfg.get("deleted") if isinstance(cfg.get("deleted"), dict) else {}
    sent = cfg.get("sent") if isinstance(cfg.get("sent"), dict) else {}
    dir_map = {d["path"]: d for d in dirs}
    present = {f["path"] for f in files}
    for full, rec in list(deleted.items()) + [(p, r) for p, r in sent.items() if p not in deleted]:
        if full not in sent or full in present or os.path.exists(full):
            continue
        d = dir_map.get(os.path.dirname(full))
        if not d:
            continue
        present.add(full)
        if full in deleted:
            reason = "Borrado del PC"
        elif not d["exists"]:
            reason = "Carpeta no disponible"
        else:
            reason = "Ya no está en el PC"
        rec = rec if isinstance(rec, dict) else {}
        files.append(
            {
                "name": os.path.basename(full),
                "size": int(rec.get("size") or 0),
                "allocated": 0,
                "mtime": float(rec.get("deleted_at") or rec.get("sent_at") or 0),
                "state": "deleted",
                "reason": reason,
                "progress": None,
                "can_send": False,
                "pkg_url": "",
                "dir": d["path"],
                "dir_id": d["dir_id"],
                "dir_label": d["label"],
                "path": full,
                "sent": full in sent,
                "deleted": True,
            }
        )

    priority = {"downloading": 0, "paused": 1, "incomplete": 2, "ready": 3, "deleted": 4}
    files.sort(key=lambda e: (priority.get(e["state"], 9), -e["mtime"]))
    return {"dirs": dirs, "files": files}


def is_path_streaming(full: str, ps4_ip: str) -> bool:
    """True si el .pkg se está enviando ahora (desde este servidor o desde otro proceso local)."""
    real = os.path.realpath(full)
    with STATE_LOCK:
        if any(st["active"] and st["path"] in (full, real) for st in ACTIVE_STREAMS.values()):
            return True
    return any(t["active"] and t["path"] in (full, real) for t in scan_local_transfers(ps4_ip))


def load_abdm_statuses() -> dict[str, dict]:
    """Lee el estado actual de AB Download Manager (si existe) indexado por ruta real."""
    statuses = {}
    if not os.path.isdir(ABDM_DB_DIR):
        return statuses
    for jf in glob.glob(os.path.join(ABDM_DB_DIR, "*.json")):
        try:
            with open(jf, "r", encoding="utf-8") as f:
                d = json.load(f)
            folder = d.get("folder")
            name = d.get("name")
            if folder and name:
                full = os.path.realpath(os.path.join(folder, name))
                statuses[full] = {
                    "status": str(d.get("status") or ""),
                    "contentLength": int(d.get("contentLength") or 0),
                }
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            continue
    return statuses


def scan_pkg_files(target_dir: str, pc_ip: str, port: int) -> dict:
    dir_id, real_dir = register_dir(target_dir)
    if not os.path.isdir(real_dir):
        return {
            "exists": False,
            "dir": real_dir,
            "dir_id": dir_id,
            "files": [],
            "error": f"La carpeta no existe: {real_dir}",
        }

    now = time.time()
    abdm_map = load_abdm_statuses()
    entries = []
    companion_partials = set()

    try:
        raw_names = os.listdir(real_dir)
    except OSError as exc:
        return {
            "exists": True,
            "dir": real_dir,
            "dir_id": dir_id,
            "files": [],
            "error": str(exc),
        }

    # Detect companion partial files like game.pkg.part / game.pkg.crdownload / game.pkg.tmp
    partial_exts = (".part", ".crdownload", ".tmp", ".download", ".aria2")
    for name in raw_names:
        lower = name.lower()
        for ext in partial_exts:
            if lower.endswith(".pkg" + ext):
                base_pkg = name[: -len(ext)]
                companion_partials.add(base_pkg)

    seen_paths = set()
    for name in sorted(raw_names, key=lambda s: s.lower()):
        lower = name.lower()
        is_temp_pkg = any(lower.endswith(".pkg" + ext) for ext in partial_exts)
        if not (lower.endswith(".pkg") or is_temp_pkg):
            continue

        full = os.path.realpath(os.path.join(real_dir, name))
        if not os.path.isfile(full):
            continue
        seen_paths.add(full)

        try:
            st = os.stat(full)
        except OSError:
            continue

        size = st.st_size
        allocated = st.st_blocks * 512
        mtime = st.st_mtime

        # Compare with previous snapshot to detect active growth/writes
        with STATE_LOCK:
            prev = FILE_SNAPSHOTS.get(full)
            changed_recently = False
            if prev is not None:
                if (
                    prev["size"] != size
                    or prev["blocks"] != st.st_blocks
                    or abs(prev["mtime"] - mtime) > 0.01
                ):
                    changed_recently = True
            FILE_SNAPSHOTS[full] = {
                "size": size,
                "blocks": st.st_blocks,
                "mtime": mtime,
                "seen_at": now,
            }

        recently_modified = (now - mtime) < 8.0
        # Sparse pre-allocation check (typical of ABDM / aria2 / torrents)
        sparse_incomplete = size > (1024 * 1024) and allocated < int(size * 0.985)
        abdm_info = abdm_map.get(full)
        abdm_status = (abdm_info or {}).get("status", "")

        state = "ready"
        reason = "Listo para enviar"
        progress = 100.0

        if is_temp_pkg:
            state = "downloading"
            reason = "Archivo temporal en descarga"
            progress = None
        elif name in companion_partials:
            state = "downloading"
            reason = "Descarga en curso (archivo temporal detectado)"
            progress = None
        elif abdm_status and abdm_status.lower() != "completed":
            st_low = abdm_status.lower()
            if st_low == "downloading" or recently_modified or changed_recently:
                state = "downloading"
                reason = f"ABDM: {abdm_status}"
            elif st_low in ("paused", "stopped", "error", "added"):
                state = "paused"
                reason = f"ABDM: {abdm_status} (incompleto)"
            else:
                state = "downloading"
                reason = f"ABDM: {abdm_status}"
            if size > 0:
                progress = round(min(99.9, (allocated / size) * 100.0), 1)
        elif changed_recently or recently_modified:
            state = "downloading"
            reason = "Archivo modificándose actualmente"
            if sparse_incomplete and size > 0:
                progress = round(min(99.9, (allocated / size) * 100.0), 1)
            else:
                progress = None
        elif sparse_incomplete:
            state = "incomplete"
            reason = "Descarga incompleta o pausada (bloques en disco menores al tamaño)"
            progress = round(min(99.9, (allocated / size) * 100.0), 1)
        elif size == 0:
            state = "incomplete"
            reason = "Archivo vacío (0 B)"
            progress = 0.0

        encoded_name = urllib.parse.quote(name, safe="")
        pkg_url = f"http://{pc_ip}:{port}/pkg/{dir_id}/{encoded_name}"

        entries.append(
            {
                "name": name,
                "size": size,
                "allocated": allocated,
                "mtime": mtime,
                "state": state,
                "reason": reason,
                "progress": progress,
                "can_send": state == "ready" and lower.endswith(".pkg"),
                "pkg_url": pkg_url,
            }
        )

    # Sort: downloading/paused first, then by mtime desc
    priority = {"downloading": 0, "paused": 1, "incomplete": 2, "ready": 3}
    entries.sort(key=lambda e: (priority.get(e["state"], 9), -e["mtime"]))

    return {
        "exists": True,
        "dir": real_dir,
        "dir_id": dir_id,
        "files": entries,
    }


def _ping_host(host: str, timeout: int = 1) -> tuple[bool, float | None]:
    """Ejecuta un ping ICMP rápido de 1 paquete y devuelve (responde, latencia_ms)."""
    if not host or not re.match(r"^[0-9a-zA-Z.:-]+$", host):
        return False, None
    try:
        proc = subprocess.run(
            ["ping", "-c", "1", "-W", str(max(1, int(timeout))), host],
            capture_output=True,
            text=True,
            timeout=timeout + 1.5,
            check=False,
        )
        if proc.returncode == 0:
            m = re.search(r"time[=<]\s*([0-9.]+)\s*ms", proc.stdout)
            return True, round(float(m.group(1)), 1) if m else None
        return False, None
    except (OSError, subprocess.SubprocessError, ValueError):
        return False, None


def diagnose_ps4(
    ps4_ip: str,
    rpi_port: int,
    include_ping: bool = False,
    skip_if_active: bool = True,
) -> dict:
    """Diagnostica en capas la conectividad con la PS4 y Remote Package Installer."""
    port = int(rpi_port)
    now = time.time()

    if skip_if_active:
        active_to_ps4 = [
            tr for tr in scan_local_transfers(ps4_ip)
            if tr.get("active") and (tr.get("matches_ps4") or tr.get("peer_ip") == ps4_ip)
        ]
        if active_to_ps4:
            tr = active_to_ps4[0]
            return {
                "ok": True,
                "state": "transferring",
                "severity": "ok",
                "pill_label": "PS4 · enviando",
                "title": "Transferencia en curso hacia la PS4",
                "hint": f"Se está enviando {tr['filename']} ({tr['percent']:.1f} %). Se omite la consulta al puerto {port} para no saturar Remote Package Installer.",
                "ps4_ip": ps4_ip,
                "rpi_port": port,
                "checked_at": now,
                "details": {
                    "ping_ok": None,
                    "ping_ms": None,
                    "tcp_open": None,
                    "tcp_ms": None,
                    "tcp_error": None,
                    "http_ok": None,
                    "http_ms": None,
                    "http_error": "Omitido durante transferencia activa",
                },
            }

    details = {
        "ping_ok": None,
        "ping_ms": None,
        "tcp_open": False,
        "tcp_ms": None,
        "tcp_error": None,
        "http_ok": False,
        "http_ms": None,
        "http_error": None,
    }

    # Paso 1: Comprobar conexión TCP al puerto de RPI
    t0 = time.monotonic()
    tcp_refused = False
    try:
        with socket.create_connection((ps4_ip, port), timeout=1.0):
            details["tcp_open"] = True
            details["tcp_ms"] = round((time.monotonic() - t0) * 1000.0, 1)
    except ConnectionRefusedError as exc:
        tcp_refused = True
        details["tcp_error"] = str(exc) or "Connection refused"
    except OSError as exc:
        details["tcp_error"] = str(exc)

    # Paso 2: Si el puerto TCP está abierto, comprobar respuesta HTTP real de RPI
    if details["tcp_open"]:
        t1 = time.monotonic()
        ok, resp = rpi_post(ps4_ip, port, "/api/is_exists", {"title_id": "CUSA00000"}, timeout=2.0)
        details["http_ms"] = round((time.monotonic() - t1) * 1000.0, 1)
        if include_ping:
            p_ok, p_ms = _ping_host(ps4_ip, timeout=1)
            details["ping_ok"] = p_ok
            details["ping_ms"] = p_ms

        if ok and isinstance(resp, dict) and resp.get("status") == "success":
            details["http_ok"] = True
            return {
                "ok": True,
                "state": "ok",
                "severity": "ok",
                "pill_label": "PS4",
                "title": "PS4 lista para recibir archivos",
                "hint": f"Remote Package Installer responde correctamente ({details['http_ms']} ms).",
                "ps4_ip": ps4_ip,
                "rpi_port": port,
                "checked_at": now,
                "details": details,
            }

        raw_err = str(resp.get("error") or resp.get("raw") or resp) if isinstance(resp, dict) else str(resp)
        details["http_error"] = raw_err

        if not ok:
            return {
                "ok": False,
                "state": "rpi_hung",
                "severity": "warn",
                "pill_label": "RPI sin respuesta",
                "title": "Remote Package Installer está en segundo plano o colgado",
                "hint": "En la PS4, pulsa OPTIONS sobre Remote Package Installer → Cerrar aplicación y vuelve a abrirlo dejándolo en pantalla. Si sigue igual tras salir de reposo, reinicia la PS4 y reactiva GoldHEN.",
                "ps4_ip": ps4_ip,
                "rpi_port": port,
                "checked_at": now,
                "details": details,
            }

        return {
            "ok": False,
            "state": "rpi_error",
            "severity": "warn",
            "pill_label": "Error en RPI",
            "title": "Remote Package Installer devolvió una respuesta inesperada",
            "hint": "Cierra y vuelve a abrir Remote Package Installer en la PS4 antes de reintentar.",
            "ps4_ip": ps4_ip,
            "rpi_port": port,
            "checked_at": now,
            "details": details,
        }

    # Paso 3: TCP falló — distinguir si la PS4 está en red (RPI cerrado) o inalcanzable
    p_ok, p_ms = _ping_host(ps4_ip, timeout=1)
    details["ping_ok"] = p_ok
    details["ping_ms"] = p_ms

    if tcp_refused or p_ok:
        return {
            "ok": False,
            "state": "rpi_closed",
            "severity": "warn",
            "pill_label": "Abre RPI en la PS4",
            "title": "La PS4 está en red, pero Remote Package Installer está cerrado",
            "hint": "Activa GoldHEN si hace falta, abre Remote Package Installer en la PS4 y déjalo visible en pantalla.",
            "ps4_ip": ps4_ip,
            "rpi_port": port,
            "checked_at": now,
            "details": details,
        }

    return {
        "ok": False,
        "state": "ps4_unreachable",
        "severity": "error",
        "pill_label": "PS4 sin conexión",
        "title": "No se encuentra la PS4 en esa IP",
        "hint": "Revisa que la PS4 esté encendida, en la misma red que este PC y confirma su IP en Ajustes → Red → Ver estado de la conexión.",
        "ps4_ip": ps4_ip,
        "rpi_port": port,
        "checked_at": now,
        "details": details,
    }


def check_ps4_online(ps4_ip: str, rpi_port: int, timeout: float = 1.2) -> bool:
    """Verifica que Remote Package Installer responda HTTP (no solo TCP abierto en segundo plano)."""
    return bool(diagnose_ps4(ps4_ip, int(rpi_port), include_ping=False, skip_if_active=True)["ok"])


def parse_rpi_json(raw: str) -> dict:
    """Parsea JSON de Remote Package Installer, incluyendo literales hexadecimales (0x...)."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        normalized = re.sub(
            r"(?<=[:,\[\s])0[xX][0-9a-fA-F]+",
            lambda m: str(int(m.group(0), 16)),
            raw,
        )
        try:
            parsed = json.loads(normalized)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            return {"raw": raw}


def rpi_post(ps4_ip: str, rpi_port: int, endpoint: str, payload: dict, timeout: float = 12.0) -> tuple[bool, dict]:
    url = f"http://{ps4_ip}:{int(rpi_port)}{endpoint}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            data = parse_rpi_json(raw)
            return True, data
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace").strip()
        data = parse_rpi_json(raw) if raw else {"error": f"HTTP {exc.code}"}
        if "raw" in data:
            data = {"error": f"HTTP {exc.code}: {raw}"}
        return False, data
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, {"error": f"No se pudo conectar con la PS4 ({ps4_ip}:{rpi_port}): {exc}"}


def _decode_proc_ip(hex_ip: str) -> str:
    if len(hex_ip) == 8:
        return socket.inet_ntoa(struct.pack("<L", int(hex_ip, 16)))
    if len(hex_ip) == 32 and hex_ip.upper().startswith("0000000000000000FFFF0000"):
        return socket.inet_ntoa(struct.pack("<L", int(hex_ip[24:], 16)))
    return hex_ip


def parse_established_tcp_sockets() -> dict[str, tuple[str, int, str, int]]:
    """Lee /proc/net/tcp{,6} y devuelve socket_inode -> (local_ip, local_port, remote_ip, remote_port)."""
    sockets_map: dict[str, tuple[str, int, str, int]] = {}
    for proc_file in ("/proc/net/tcp", "/proc/net/tcp6"):
        if not os.path.isfile(proc_file):
            continue
        try:
            with open(proc_file, "r", encoding="utf-8", errors="ignore") as f:
                next(f, None)
                for line in f:
                    parts = line.split()
                    if len(parts) < 10 or parts[3] != "01":  # 01 == TCP_ESTABLISHED
                        continue
                    inode = parts[9]
                    loc_hex, loc_port_hex = parts[1].split(":")
                    rem_hex, rem_port_hex = parts[2].split(":")
                    sockets_map[inode] = (
                        _decode_proc_ip(loc_hex),
                        int(loc_port_hex, 16),
                        _decode_proc_ip(rem_hex),
                        int(rem_port_hex, 16),
                    )
        except OSError:
            continue
    return sockets_map


def _record_speed_and_eta(key: str, pos: int, size: int, now: float) -> tuple[float | None, int | None]:
    """Calcula velocidad suavizada (bytes/seg) y ETA usando una ventana móvil de muestras."""
    with STATE_LOCK:
        hist = TRANSFER_HISTORY.get(key)
        if hist is None:
            hist = deque(maxlen=25)
            TRANSFER_HISTORY[key] = hist
        if hist and pos < hist[-1][1]:
            hist.clear()
        if not hist or (now - hist[-1][0]) >= 0.4:
            hist.append((now, pos))

        # Prune stale keys occasionally
        if len(TRANSFER_HISTORY) > 64:
            stale = [k for k, dq in TRANSFER_HISTORY.items() if not dq or (now - dq[-1][0]) > 180]
            for k in stale:
                TRANSFER_HISTORY.pop(k, None)

        if len(hist) < 2:
            return None, None

        # Pick an earlier sample ~5-15 seconds ago if available for stable speed
        ref_ts, ref_pos = hist[0]
        for sample_ts, sample_pos in reversed(hist):
            if now - sample_ts >= 5.0:
                ref_ts, ref_pos = sample_ts, sample_pos
                break

        dt = now - ref_ts
        dp = pos - ref_pos
        if dt <= 0.25 or dp <= 0:
            return 0.0, None
        speed_bps = dp / dt
        remaining = max(0, size - pos)
        eta_sec = int(remaining / speed_bps) if speed_bps > 1.0 else None
        return round(speed_bps, 1), eta_sec


def scan_local_transfers(ps4_ip: str = "") -> list[dict]:
    """Detecta transferencias activas de .pkg desde este servidor y procesos locales vía /proc."""
    now = time.time()
    transfers: dict[str, dict] = {}
    self_pid = os.getpid()

    # 1) Transferencias en curso dentro de este mismo server.py
    with STATE_LOCK:
        stale_ids = [
            sid for sid, st in ACTIVE_STREAMS.items()
            if not st["active"] and (now - st.get("finished_at", now)) > 15.0
        ]
        for sid in stale_ids:
            ACTIVE_STREAMS.pop(sid, None)
        stream_snapshot = [dict(st) for st in ACTIVE_STREAMS.values()]

    grouped_self: dict[str, list[dict]] = {}
    for st in stream_snapshot:
        if not st["active"] and (now - st.get("finished_at", now)) > 10.0:
            continue
        grouped_self.setdefault(st["path"], []).append(st)

    for full_path, group in grouped_self.items():
        active_group = [g for g in group if g["active"]]
        use_group = active_group or group
        size = max(g["size"] for g in use_group)
        pos = max(g["pos"] for g in use_group)
        peer_ips = sorted({g["client_ip"] for g in use_group if g.get("client_ip")})
        key = f"self:{full_path}"
        speed_bps, eta_sec = _record_speed_and_eta(key, pos, size, now) if active_group else (0.0, 0)
        pct = min(100.0, (pos / size) * 100.0) if size > 0 else 0.0
        transfers[key] = {
            "id": key,
            "source": "server",
            "source_label": f"PS4 PKG Sender (:{SERVER_PORT})",
            "pid": self_pid,
            "local_port": SERVER_PORT,
            "peer_ip": peer_ips[0] if peer_ips else ps4_ip,
            "matches_ps4": bool(ps4_ip and ps4_ip in peer_ips),
            "path": full_path,
            "filename": os.path.basename(full_path),
            "size": size,
            "transferred": min(pos, size) if size > 0 else pos,
            "percent": round(pct, 2),
            "speed_bps": speed_bps,
            "eta_sec": eta_sec,
            "connections": len(active_group),
            "active": bool(active_group),
        }

    # 2) Transferencias externas en otros procesos del usuario (ej. range_http_server.py en puerto 8000)
    est_sockets = parse_established_tcp_sockets()
    if est_sockets and os.path.isdir("/proc"):
        for pid_str in os.listdir("/proc"):
            if not pid_str.isdigit():
                continue
            pid = int(pid_str)
            if pid == self_pid:
                continue
            fddir = f"/proc/{pid}/fd"
            try:
                fds = os.listdir(fddir)
            except OSError:
                continue

            peers: list[tuple[str, int, str, int]] = []
            pkg_fds: dict[str, list[int]] = {}
            for fd in fds:
                try:
                    target = os.readlink(f"{fddir}/{fd}")
                except OSError:
                    continue
                if target.startswith("socket:[") and target.endswith("]"):
                    sock = est_sockets.get(target[8:-1])
                    if sock:
                        peers.append(sock)
                elif target.lower().endswith(".pkg") and os.path.isfile(target):
                    pos, flags = None, None
                    try:
                        with open(f"/proc/{pid}/fdinfo/{fd}", "r", encoding="utf-8", errors="ignore") as fi:
                            for ln in fi:
                                if ln.startswith("pos:"):
                                    pos = int(ln.split()[1])
                                elif ln.startswith("flags:"):
                                    flags = int(ln.split()[1], 8)
                    except (OSError, ValueError):
                        continue
                    # Solo descriptores abiertos en modo solo-lectura (O_RDONLY == 0), nunca writers/downloaders
                    if pos is not None and flags is not None and (flags & 3) == 0:
                        pkg_fds.setdefault(target, []).append(pos)

            if not pkg_fds or not peers:
                continue

            # Preferir conexiones con la IP de la PS4 o al menos no-loopback
            non_local_peers = [p for p in peers if not p[2].startswith("127.")]
            if not non_local_peers:
                continue
            ps4_peers = [p for p in non_local_peers if ps4_ip and p[2] == ps4_ip]
            chosen_peer = ps4_peers[0] if ps4_peers else non_local_peers[0]
            local_port = chosen_peer[1]
            peer_ip = chosen_peer[2]

            cmd_label = f"Proceso local (PID {pid})"
            try:
                with open(f"/proc/{pid}/cmdline", "r", encoding="utf-8", errors="ignore") as cf:
                    cmd_parts = [p for p in cf.read().split("\x00") if p]
                if cmd_parts:
                    script_name = os.path.basename(cmd_parts[1]) if len(cmd_parts) > 1 else os.path.basename(cmd_parts[0])
                    cmd_label = f"{script_name} (:{local_port} · PID {pid})"
            except OSError:
                pass

            for full_path, positions in pkg_fds.items():
                try:
                    size = os.path.getsize(full_path)
                except OSError:
                    continue
                pos = max(positions)
                key = f"proc:{pid}:{full_path}"
                speed_bps, eta_sec = _record_speed_and_eta(key, pos, size, now)
                pct = min(100.0, (pos / size) * 100.0) if size > 0 else 0.0
                transfers[key] = {
                    "id": key,
                    "source": "proc",
                    "source_label": cmd_label,
                    "pid": pid,
                    "local_port": local_port,
                    "peer_ip": peer_ip,
                    "matches_ps4": bool(ps4_peers),
                    "path": full_path,
                    "filename": os.path.basename(full_path),
                    "size": size,
                    "transferred": min(pos, size) if size > 0 else pos,
                    "percent": round(pct, 2),
                    "speed_bps": speed_bps,
                    "eta_sec": eta_sec,
                    "connections": len(positions),
                    "active": True,
                }

    result = list(transfers.values())
    result.sort(key=lambda t: (not t["active"], not t["matches_ps4"], -t["transferred"]))
    return result


class PS4PkgSenderHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        # Reduce noise from frequent polling while keeping errors and transfers visible
        if args and isinstance(args[0], str) and (
            args[0].startswith("GET /api/files")
            or args[0].startswith("GET /api/ps4/tasks")
            or args[0].startswith("GET /api/transfers")
        ):
            return
        super().log_message(format, *args)

    def _send_json(self, data: dict, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_html_file(self, path: str) -> None:
        if not os.path.isfile(path):
            self.send_error(404, "HTML file not found")
            return
        with open(path, "rb") as f:
            raw = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}

    def _resolve_pkg_path(self, clean_path: str) -> str | None:
        # Expected: /pkg/<dir_id>/<filename>
        parts = clean_path.split("/", 3)
        if len(parts) != 4 or parts[1] != "pkg":
            return None
        dir_id = parts[2]
        filename = urllib.parse.unquote(parts[3])
        if "/" in filename or "\\" in filename or filename in ("", ".", ".."):
            return None
        if not filename.lower().endswith(".pkg"):
            return None

        with STATE_LOCK:
            base_dir = DIR_REGISTRY.get(dir_id)
        if not base_dir:
            return None

        full = os.path.realpath(os.path.join(base_dir, filename))
        if not full.startswith(base_dir + os.sep):
            return None
        return full if os.path.isfile(full) else None

    def _handle_pkg_stream(self, clean_path: str, send_body: bool) -> None:
        path = self._resolve_pkg_path(clean_path)
        if not path:
            self.send_error(404, "PKG not found")
            return

        file_size = os.path.getsize(path)
        range_header = self.headers.get("Range")
        start, end = 0, max(0, file_size - 1)
        status = 200

        if range_header and file_size > 0:
            m = re.match(r"bytes=(\d*)-(\d*)", range_header.strip())
            if m:
                s_str, e_str = m.groups()
                if s_str:
                    start = int(s_str)
                    end = int(e_str) if e_str else file_size - 1
                elif e_str:
                    length = int(e_str)
                    start = max(0, file_size - length)
                    end = file_size - 1
                if start >= file_size or end < start:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                end = min(end, file_size - 1)
                status = 206

        length = (end - start + 1) if file_size > 0 else 0
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        if not send_body or length == 0:
            return

        global STREAM_COUNTER
        now = time.time()
        with STATE_LOCK:
            STREAM_COUNTER += 1
            stream_id = STREAM_COUNTER
            ACTIVE_STREAMS[stream_id] = {
                "path": path,
                "filename": os.path.basename(path),
                "size": file_size,
                "client_ip": self.client_address[0] if self.client_address else "",
                "start": start,
                "end": end,
                "pos": start,
                "bytes_sent": 0,
                "started_at": now,
                "updated_at": now,
                "active": True,
            }

        try:
            with open(path, "rb") as f:
                f.seek(start)
                remaining = length
                chunk_size = 512 * 1024
                cur_pos = start
                sent = 0
                while remaining > 0:
                    data = f.read(min(chunk_size, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    n = len(data)
                    remaining -= n
                    cur_pos += n
                    sent += n
                    with STATE_LOCK:
                        entry = ACTIVE_STREAMS.get(stream_id)
                        if entry is not None:
                            entry["pos"] = cur_pos
                            entry["bytes_sent"] = sent
                            entry["updated_at"] = time.time()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with STATE_LOCK:
                entry = ACTIVE_STREAMS.get(stream_id)
                if entry is not None:
                    entry["active"] = False
                    entry["finished_at"] = time.time()

    def do_HEAD(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path.startswith("/pkg/"):
            self._handle_pkg_stream(parsed.path, send_body=False)
        else:
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/app.html", "/guia", "/index.html"):
            self._send_html_file(APP_HTML_PATH)
            return

        if path in ("/icon.svg", "/favicon.ico"):
            icon_path = os.path.join(BASE_DIR, "icon.svg")
            if os.path.isfile(icon_path):
                with open(icon_path, "rb") as f:
                    raw = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                self.wfile.write(raw)
            else:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
            return

        if path.startswith("/pkg/"):
            self._handle_pkg_stream(path, send_body=True)
            return

        if path == "/api/status":
            cfg = load_config()
            diag = diagnose_ps4(cfg["ps4_ip"], cfg["rpi_port"], include_ping=False, skip_if_active=True)
            self._send_json(
                {
                    "ok": True,
                    "port": SERVER_PORT,
                    "detected_pc_ip": detect_lan_ip(),
                    "config": cfg,
                    "presets": PRESET_DIRS,
                    "ps4_online": diag["ok"],
                    "ps4_diag": diag,
                }
            )
            return

        if path == "/api/files":
            cfg = load_config()
            target_dir = (qs.get("dir") or [cfg["active_dir"]])[0]
            pc_ip = (qs.get("pc_ip") or [cfg["pc_ip"]])[0]
            result = scan_pkg_files(target_dir, pc_ip, SERVER_PORT)
            self._send_json(result)
            return

        if path == "/api/library":
            cfg = load_config()
            pc_ip = (qs.get("pc_ip") or [cfg["pc_ip"]])[0]
            self._send_json({"ok": True, **scan_library(cfg, pc_ip, SERVER_PORT)})
            return

        if path == "/api/transfers":
            cfg = load_config()
            ps4_ip = (qs.get("ps4_ip") or [cfg["ps4_ip"]])[0]
            self._send_json({"ok": True, "transfers": scan_local_transfers(ps4_ip)})
            return

        if path == "/api/ps4/tasks":
            cfg = load_config()
            ps4_ip = (qs.get("ps4_ip") or [cfg["ps4_ip"]])[0]
            rpi_port = int((qs.get("rpi_port") or [cfg["rpi_port"]])[0])
            local_transfers = scan_local_transfers(ps4_ip)
            tasks = load_tasks()
            matched_transfer_ids = set()
            rpi_timed_out = False
            enriched = []
            for t in tasks:
                tid = t.get("task_id")
                item = dict(t)
                t_path = ""
                if t.get("dir") and t.get("filename"):
                    t_path = os.path.realpath(os.path.join(t["dir"], t["filename"]))
                matched_tr = None
                for tr in local_transfers:
                    if (t_path and tr["path"] == t_path) or (
                        t.get("filename") and tr["filename"] == t["filename"]
                    ):
                        matched_tr = tr
                        matched_transfer_ids.add(tr["id"])
                        break
                if matched_tr is not None:
                    item["local_transfer"] = matched_tr

                if tid is not None:
                    if rpi_timed_out:
                        item["live"] = {"error": "RPI no respondió (tiempo agotado)"}
                        item["live_ok"] = False
                    else:
                        req_timeout = 1.8 if matched_tr is not None else 2.5
                        ok, resp = rpi_post(
                            ps4_ip, rpi_port, "/api/get_task_progress", {"task_id": tid}, timeout=req_timeout
                        )
                        item["live"] = resp
                        item["live_ok"] = ok
                        if not ok and "No se pudo conectar" in str(resp.get("error", "")):
                            rpi_timed_out = True
                enriched.append(item)

            unmatched_local = [tr for tr in local_transfers if tr["id"] not in matched_transfer_ids]
            self._send_json(
                {
                    "ok": True,
                    "tasks": enriched,
                    "local_transfers": local_transfers,
                    "external_transfers": unmatched_local,
                }
            )
            return

        self.send_error(404, "Not found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        body = self._read_json_body()

        if path == "/api/config":
            cfg = load_config()
            for key in ("ps4_ip", "pc_ip", "active_dir"):
                if key in body and isinstance(body[key], str) and body[key].strip():
                    cfg[key] = body[key].strip()
            if "rpi_port" in body:
                try:
                    cfg["rpi_port"] = int(body["rpi_port"])
                except (ValueError, TypeError):
                    pass
            register_dir(cfg["active_dir"])
            save_config(cfg)
            diag = diagnose_ps4(cfg["ps4_ip"], cfg["rpi_port"], include_ping=False, skip_if_active=True)
            self._send_json({"ok": True, "config": cfg, "ps4_online": diag["ok"], "ps4_diag": diag})
            return

        if path == "/api/sent":
            # Marca (o desmarca) un .pkg como ya enviado. Se guarda en config.json bajo "sent",
            # con la ruta real como clave y el tamaño para no confundirlo con otro archivo del mismo nombre.
            target_dir = str(body.get("dir") or "").strip()
            filename = str(body.get("filename") or "").strip()
            if not target_dir or not filename or "/" in filename or "\\" in filename:
                self._send_json({"ok": False, "error": "Faltan dir o filename válidos."}, status=400)
                return
            key = os.path.join(os.path.realpath(os.path.expanduser(target_dir)), filename)
            cfg = load_config()
            sent = cfg.get("sent") if isinstance(cfg.get("sent"), dict) else {}
            if body.get("sent", True):
                try:
                    size = os.path.getsize(key)
                except OSError:
                    size = int(body.get("size") or 0)
                sent[key] = {"size": size, "sent_at": time.time()}
            else:
                sent.pop(key, None)
            cfg["sent"] = sent
            save_config(cfg)
            self._send_json({"ok": True, "sent": sent})
            return

        if path == "/api/folders":
            # Agrega o quita una carpeta de la biblioteca. Las rápidas (ABDM, Downloads) no se quitan.
            cfg = load_config()
            action = str(body.get("action") or "add").strip()
            real_dir = folder_from_input(str(body.get("path") or ""))
            if action == "add":
                if not os.path.isdir(real_dir):
                    self._send_json({"ok": False, "error": f"La carpeta no existe: {real_dir}"}, status=400)
                    return
                if add_library_folder(cfg, real_dir):
                    save_config(cfg)
            elif action == "remove":
                if any(d["path"] == real_dir and d["fixed"] for d in library_dirs(cfg)):
                    self._send_json({"ok": False, "error": "Esa carpeta es fija y no se puede quitar."}, status=400)
                    return
                cfg["folders"] = [
                    p for p in (cfg.get("folders") or [])
                    if isinstance(p, str) and os.path.realpath(os.path.expanduser(p)) != real_dir
                ]
                save_config(cfg)
            else:
                self._send_json({"ok": False, "error": f"Acción inválida: {action}"}, status=400)
                return
            self._send_json({"ok": True, "dirs": library_dirs(cfg)})
            return

        if path == "/api/delete":
            # Borra definitivamente un .pkg del PC. Solo dentro de las carpetas de la biblioteca y nunca
            # mientras se está enviando. Si ya se había enviado, queda en "deleted" para seguir viéndolo en
            # la lista; si no, desaparece por completo.
            cfg = load_config()
            raw = str(body.get("path") or "")
            full = os.path.normpath(raw) if os.path.isabs(raw) else ""
            if (
                not full
                or not full.lower().endswith(".pkg")
                or not any(d["path"] == os.path.dirname(full) for d in library_dirs(cfg))
                or not os.path.isfile(full)
            ):
                self._send_json({"ok": False, "error": "Solo se pueden borrar .pkg de las carpetas de la biblioteca."}, status=400)
                return
            if is_path_streaming(full, cfg["ps4_ip"]):
                self._send_json({"ok": False, "error": "Este archivo se está enviando ahora; no se puede borrar."}, status=409)
                return
            try:
                size = os.path.getsize(full)
                os.remove(full)
            except OSError as exc:
                self._send_json({"ok": False, "error": f"No se pudo borrar: {exc}"}, status=500)
                return
            deleted = cfg.get("deleted") if isinstance(cfg.get("deleted"), dict) else {}
            if is_marked_sent(cfg, full, size):
                deleted[full] = {"size": size, "deleted_at": time.time()}
            else:
                deleted.pop(full, None)
            cfg["deleted"] = deleted
            save_config(cfg)
            self._send_json({"ok": True})
            return

        if path == "/api/forget_file":
            # Quita de la biblioteca un archivo que ya no está en el PC (borra sus marcas "deleted" y "sent").
            cfg = load_config()
            raw = str(body.get("path") or "")
            full = os.path.normpath(raw) if os.path.isabs(raw) else ""
            if not full or os.path.exists(full):
                self._send_json({"ok": False, "error": "Solo se quitan archivos que ya no están en el PC."}, status=400)
                return
            for key in ("deleted", "sent"):
                if isinstance(cfg.get(key), dict):
                    cfg[key].pop(full, None)
            save_config(cfg)
            self._send_json({"ok": True})
            return

        if path == "/api/resolve":
            # El navegador solo entrega nombre y tamaño de lo que se suelta: se busca el archivo en la
            # carpeta indicada (si la hay) o en las de la biblioteca. Si aparece en una carpeta nueva, se agrega.
            cfg = load_config()
            items = body.get("files") if isinstance(body.get("files"), list) else []
            global_dir = str(body.get("dir") or "").strip()
            if global_dir:
                global_dir = folder_from_input(global_dir)
                if not os.path.isdir(global_dir):
                    self._send_json({"ok": False, "error": f"La carpeta no existe: {global_dir}"}, status=400)
                    return
            added: list[str] = []
            results = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                name = str(it.get("name") or "")
                try:
                    size = int(it.get("size") or 0)
                except (TypeError, ValueError):
                    size = 0
                res = {"name": name, "size": size, "found": False, "dir": ""}
                if not name or "/" in name or "\\" in name or not name.lower().endswith(".pkg"):
                    results.append(res)
                    continue
                hint = str(it.get("dir") or "").strip()
                candidates = [folder_from_input(hint)] if hint else []
                if global_dir:
                    candidates.append(global_dir)
                candidates += [d["path"] for d in library_dirs(cfg)]
                for cand in candidates:
                    full = os.path.join(cand, name)
                    try:
                        if os.path.isfile(full) and (not size or os.path.getsize(full) == size):
                            res.update(found=True, dir=cand)
                            break
                    except OSError:
                        continue
                if res["found"] and add_library_folder(cfg, res["dir"]):
                    added.append(res["dir"])
                results.append(res)
            if added:
                save_config(cfg)
            self._send_json({"ok": True, "results": results, "added_folders": added})
            return

        if path in ("/api/ps4/ping", "/api/ps4/diagnose"):
            cfg = load_config()
            ps4_ip = str(body.get("ps4_ip") or cfg["ps4_ip"]).strip()
            rpi_port = int(body.get("rpi_port") or cfg["rpi_port"])
            diag = diagnose_ps4(ps4_ip, rpi_port, include_ping=True, skip_if_active=True)
            self._send_json(
                {
                    "ok": True,
                    "ps4_online": diag["ok"],
                    "ps4_ip": ps4_ip,
                    "rpi_port": rpi_port,
                    "diag": diag,
                }
            )
            return

        if path == "/api/ps4/install":
            cfg = load_config()
            target_dir = str(body.get("dir") or cfg["active_dir"]).strip()
            filename = str(body.get("filename") or "").strip()
            ps4_ip = str(body.get("ps4_ip") or cfg["ps4_ip"]).strip()
            rpi_port = int(body.get("rpi_port") or cfg["rpi_port"])
            pc_ip = str(body.get("pc_ip") or cfg["pc_ip"]).strip()

            if not filename or "/" in filename or "\\" in filename or not filename.lower().endswith(".pkg"):
                self._send_json({"ok": False, "error": "Nombre de archivo .pkg inválido."}, status=400)
                return

            scan = scan_pkg_files(target_dir, pc_ip, SERVER_PORT)
            match = next((f for f in scan.get("files", []) if f["name"] == filename), None)
            if not match:
                self._send_json({"ok": False, "error": f"Archivo no encontrado en {target_dir}."}, status=404)
                return
            if not match["can_send"]:
                self._send_json(
                    {
                        "ok": False,
                        "error": f"No se puede enviar todavía: {match['reason']}. Espera a que termine la descarga.",
                    },
                    status=409,
                )
                return

            ok, resp = rpi_post(
                ps4_ip,
                rpi_port,
                "/api/install",
                {"type": "direct", "packages": [match["pkg_url"]]},
                timeout=15.0,
            )
            if ok and resp.get("status") == "success":
                task_id = resp.get("task_id")
                tasks = load_tasks()
                tasks = [t for t in tasks if t.get("task_id") != task_id]
                tasks.insert(
                    0,
                    {
                        "task_id": task_id,
                        "title": resp.get("title") or filename,
                        "filename": filename,
                        "size": match["size"],
                        "dir": scan["dir"],
                        "pkg_url": match["pkg_url"],
                        "ps4_ip": ps4_ip,
                        "rpi_port": rpi_port,
                        "created_at": time.time(),
                    },
                )
                save_tasks(tasks[:30])
                # La carpeta desde la que se envía pasa a la biblioteca (para verlo luego en «Enviados»)
                cfg = load_config()
                if add_library_folder(cfg, scan["dir"]):
                    save_config(cfg)
                self._send_json({"ok": True, "response": resp, "task_id": task_id})
            else:
                diag = diagnose_ps4(ps4_ip, rpi_port, include_ping=True, skip_if_active=False)
                err_msg = resp.get("error") or f"Respuesta inesperada de la PS4: {resp}"
                self._send_json(
                    {"ok": False, "error": err_msg, "response": resp, "diag": diag},
                    status=502,
                )
            return

        if path == "/api/ps4/task_action":
            cfg = load_config()
            action = str(body.get("action") or "").strip()
            task_id = body.get("task_id")
            ps4_ip = str(body.get("ps4_ip") or cfg["ps4_ip"]).strip()
            rpi_port = int(body.get("rpi_port") or cfg["rpi_port"])

            if task_id is None:
                self._send_json({"ok": False, "error": "Falta task_id"}, status=400)
                return

            if action == "forget":
                tasks = [t for t in load_tasks() if t.get("task_id") != task_id]
                save_tasks(tasks)
                self._send_json({"ok": True})
                return

            endpoint_map = {
                "pause": "/api/pause_task",
                "resume": "/api/resume_task",
                "remove": "/api/remove_task",
            }
            endpoint = endpoint_map.get(action)
            if not endpoint:
                self._send_json({"ok": False, "error": f"Acción inválida: {action}"}, status=400)
                return

            ok, resp = rpi_post(ps4_ip, rpi_port, endpoint, {"task_id": task_id}, timeout=8.0)
            if ok and action == "remove":
                tasks = [t for t in load_tasks() if t.get("task_id") != task_id]
                save_tasks(tasks)
            self._send_json({"ok": ok, "response": resp, "error": None if ok else resp.get("error")})
            return

        self.send_error(404, "Not found")


class ReusableThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    global SERVER_PORT
    parser = argparse.ArgumentParser(description="PS4 PKG Sender — Servidor Web + HTTP Range")
    parser.add_argument("--port", type=int, default=8088, help="Puerto HTTP local (default: 8088)")
    args = parser.parse_args()
    SERVER_PORT = args.port

    cfg = load_config()
    server = ReusableThreadingHTTPServer(("0.0.0.0", SERVER_PORT), PS4PkgSenderHandler)
    print(f"PS4 PKG Sender activo en http://127.0.0.1:{SERVER_PORT} (LAN: http://{cfg['pc_ip']}:{SERVER_PORT})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDeteniendo servidor...", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()
