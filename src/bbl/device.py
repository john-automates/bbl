"""LAN device I/O: SSDP, MQTT :8883, FTPS :990, camera :6000/:322.

Payloads copied from ha-bambulab / OpenBambuAPI. Do not invent topics.
Writes that move the machine require --confirm. --dry-run prints the op.
"""

from __future__ import annotations

import json
import os
import select
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from bbl.config import PrinterProfile
from bbl.output import log, remember_secret, vlog

MQTT_USER = "bblp"
MQTT_PORT = 8883
FTPS_PORT = 990
CAMERA_JPEG_PORT = 6000
CAMERA_RTSP_PORT = 322
SSDP_PORTS = (1990, 2021)
SSDP_ST = "urn:bambulab-com:device:3dprinter:1"

# HA SPEED_PROFILE: 1=silent 2=standard 3=sport 4=ludicrous
SPEED_PROFILE = {"silent": "1", "standard": "2", "sport": "3", "ludicrous": "4"}

# HA LEGACY_SDCARD_PRINTERS use file:///sdcard/
LEGACY_SDCARD = {"x1", "x1c", "x1e", "p1p", "p1s", "a1", "a1mini", "a1-mini"}

JPEG_MODELS = {"a1", "a1mini", "a1-mini", "p1p", "p1s"}
RTSP_MODELS = {"x1", "x1c", "x1e", "p2s", "h2d", "h2s", "h2c", "h2dpro", "x2d"}

STG_CUR = {
    0: "printing",
    1: "auto_bed_leveling",
    2: "heatbed_preheating",
    3: "sweeping_xy_mech_mode",
    4: "changing_filament",
    -1: "idle",
    255: "idle",
}

BLOCKING_GCODE = {"M109", "M190"}


def _seq(n: int | str = 0) -> str:
    return str(n)


def payload_pushall(sequence_id: str = "0") -> dict[str, Any]:
    return {"pushing": {"sequence_id": sequence_id, "command": "pushall"}}


def payload_get_version(sequence_id: str = "0") -> dict[str, Any]:
    return {"info": {"sequence_id": sequence_id, "command": "get_version"}}


def payload_start_push(sequence_id: str = "0") -> dict[str, Any]:
    return {"pushing": {"sequence_id": sequence_id, "command": "start"}}


def payload_pause(sequence_id: str = "0") -> dict[str, Any]:
    return {"print": {"sequence_id": sequence_id, "command": "pause"}}


def payload_resume(sequence_id: str = "0") -> dict[str, Any]:
    return {"print": {"sequence_id": sequence_id, "command": "resume"}}


def payload_stop(sequence_id: str = "0") -> dict[str, Any]:
    return {"print": {"sequence_id": sequence_id, "command": "stop"}}


def payload_gcode_line(gcode: str, sequence_id: str = "0") -> dict[str, Any]:
    param = gcode if gcode.endswith("\n") else gcode + "\n"
    return {"print": {"sequence_id": sequence_id, "command": "gcode_line", "param": param}}


def payload_ledctrl(mode: str, node: str = "chamber_light", sequence_id: str = "0") -> dict[str, Any]:
    return {
        "system": {
            "sequence_id": sequence_id,
            "command": "ledctrl",
            "led_node": node,
            "led_mode": mode,
            "led_on_time": 500,
            "led_off_time": 500,
            "loop_times": 0,
            "interval_time": 0,
        }
    }


def payload_print_speed(profile: str, sequence_id: str = "0") -> dict[str, Any]:
    param = SPEED_PROFILE.get(profile.lower(), profile)
    return {"print": {"sequence_id": sequence_id, "command": "print_speed", "param": str(param)}}


def payload_skip_objects(obj_ids: list[int], sequence_id: str = "0") -> dict[str, Any]:
    return {"print": {"sequence_id": sequence_id, "command": "skip_objects", "obj_list": obj_ids}}


def payload_clean_print_error(sequence_id: str = "0") -> dict[str, Any]:
    return {"print": {"sequence_id": sequence_id, "command": "clean_print_error"}}


def project_file_url(filename: str, model: str = "") -> str:
    name = filename.lstrip("/")
    family = (model or "").lower().replace(" ", "").replace("_", "")
    if family in LEGACY_SDCARD or any(family.endswith(x) for x in LEGACY_SDCARD):
        return f"file:///sdcard/{name}"
    if name.startswith("model/") or name.startswith("cache/"):
        return f"ftp:///{name}"
    return f"ftp:///{name}"


def payload_project_file(
    filename: str,
    *,
    plate: int = 1,
    use_ams: bool = False,
    ams_mapping: list[int] | None = None,
    timelapse: bool = False,
    bed_leveling: bool = True,
    flow_cali: bool = True,
    vibration_cali: bool = True,
    layer_inspect: bool = True,
    model: str = "",
    sequence_id: str = "0",
) -> dict[str, Any]:
    url = project_file_url(filename, model=model)
    mapping = ams_mapping if ams_mapping is not None else [0]
    return {
        "print": {
            "sequence_id": sequence_id,
            "command": "project_file",
            "param": f"Metadata/plate_{plate}.gcode",
            "url": url,
            "bed_type": "auto",
            "timelapse": timelapse,
            "bed_leveling": bed_leveling,
            "flow_cali": flow_cali,
            "vibration_cali": vibration_cali,
            "layer_inspect": layer_inspect,
            "use_ams": use_ams,
            "ams_mapping": mapping,
            "subtask_name": Path(filename).name,
            "profile_id": "0",
            "project_id": "0",
            "subtask_id": "0",
            "task_id": "0",
            "md5": "",
            "file": "",
        }
    }


def payload_ams_change(target: int, curr_temp: int, tar_temp: int, sequence_id: str = "0") -> dict[str, Any]:
    return {
        "print": {
            "command": "ams_change_filament",
            "sequence_id": sequence_id,
            "ams_id": 255,
            "slot_id": 0,
            "target": target,
            "curr_temp": curr_temp,
            "tar_temp": tar_temp,
        }
    }


# ----- SSDP -----

def _parse_ssdp(data: bytes, src: tuple[str, int]) -> dict[str, str] | None:
    try:
        text = data.decode("utf-8", errors="replace")
    except Exception:
        return None
    if "bambulab-com:device:3dprinter" not in text.lower() and "DevModel.bambu.com" not in text:
        if "3dprinter" not in text.lower() and "bambu" not in text.lower():
            return None
    headers: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            headers[k.strip()] = v.strip()
    ip = headers.get("Location") or headers.get("LOCATION") or src[0]
    serial = headers.get("USN") or headers.get("usn") or ""
    return {
        "ip": ip,
        "serial": serial,
        "model": headers.get("DevModel.bambu.com", ""),
        "name": headers.get("DevName.bambu.com", ""),
        "connect": headers.get("DevConnect.bambu.com", ""),
        "bind": headers.get("DevBind.bambu.com", ""),
        "version": headers.get("DevVersion.bambu.com", ""),
        "signal": headers.get("DevSignal.bambu.com", ""),
    }


def discover(timeout: float = 3.0) -> list[dict[str, str]]:
    msearch = (
        "M-SEARCH * HTTP/1.1\r\n"
        f"HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        f"ST: {SSDP_ST}\r\n"
        "MX: 2\r\n\r\n"
    ).encode()
    found: dict[str, dict[str, str]] = {}
    socks: list[socket.socket] = []
    try:
        for port in SSDP_PORTS:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
            s.setblocking(False)
            try:
                s.bind(("", port))
            except OSError:
                try:
                    s.bind(("", 0))
                except OSError:
                    s.close()
                    continue
            try:
                s.sendto(msearch, ("239.255.255.250", port))
                s.sendto(msearch, ("239.255.255.250", 1900))
            except OSError:
                pass
            socks.append(s)
        deadline = time.time() + timeout
        while time.time() < deadline and socks:
            remain = max(0.05, deadline - time.time())
            r, _, _ = select.select(socks, [], [], min(remain, 0.5))
            for s in r:
                try:
                    data, src = s.recvfrom(4096)
                except OSError:
                    continue
                rec = _parse_ssdp(data, src)
                if rec:
                    key = rec.get("serial") or rec.get("ip") or str(src)
                    found[key] = rec
    finally:
        for s in socks:
            try:
                s.close()
            except OSError:
                pass
    return list(found.values())


# ----- MQTT -----

def _tls_ctx() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


@dataclass
class MqttSession:
    profile: PrinterProfile
    timeout: float = 8.0
    reports: list[dict[str, Any]] = field(default_factory=list)
    state: dict[str, Any] = field(default_factory=dict)
    version: dict[str, Any] | None = None
    _client: Any = None

    def connect(self) -> None:
        remember_secret(self.profile.access_code)
        import paho.mqtt.client as mqtt

        client_id = f"bbl-{os.getpid()}-{int(time.time())}"
        try:
            client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311, callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        except (TypeError, AttributeError):
            client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)
        client.username_pw_set(MQTT_USER, self.profile.access_code)
        client.tls_set_context(_tls_ctx())
        try:
            client.tls_insecure_set(True)
        except Exception:
            pass

        def on_message(_c: Any, _u: Any, msg: Any) -> None:
            try:
                payload = json.loads(msg.payload.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                return
            self.reports.append(payload)
            if "print" in payload and isinstance(payload["print"], dict):
                pr = payload["print"]
                if pr.get("command") == "push_status":
                    # full snapshot replaces; delta merges
                    if pr.get("msg") == 0 or "msg" not in pr:
                        self.state = dict(pr)
                    else:
                        self.state.update({k: v for k, v in pr.items() if k != "msg"})
            if "info" in payload and isinstance(payload["info"], dict):
                if payload["info"].get("command") == "get_version":
                    self.version = payload["info"]

        client.on_message = on_message
        client.connect(self.profile.ip, int(os.environ.get("BAMBU_MQTT_PORT") or MQTT_PORT), keepalive=60)
        client.subscribe(f"device/{self.profile.serial}/report")
        client.loop_start()
        self._client = client

    def publish(self, payload: dict[str, Any], qos: int = 0) -> None:
        if not self._client:
            raise RuntimeError("mqtt not connected")
        topic = f"device/{self.profile.serial}/request"
        self._client.publish(topic, json.dumps(payload), qos=qos)

    def wait_status(self, timeout: float | None = None) -> dict[str, Any]:
        t = timeout if timeout is not None else self.timeout
        deadline = time.time() + t
        while time.time() < deadline:
            if self.state.get("command") == "push_status" or self.state.get("gcode_state"):
                return self.state
            time.sleep(0.1)
        return self.state

    def close(self) -> None:
        if self._client:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception:
                pass
            self._client = None


def mqtt_snapshot(profile: PrinterProfile, timeout: float = 8.0) -> dict[str, Any]:
    sess = MqttSession(profile, timeout=timeout)
    try:
        sess.connect()
        sess.publish(payload_start_push("0"))
        sess.publish(payload_pushall("1"))
        sess.publish(payload_get_version("2"))
        sess.wait_status(timeout)
        # brief extra wait for version
        deadline = time.time() + min(2.0, timeout)
        while time.time() < deadline and sess.version is None:
            time.sleep(0.1)
        return {
            "ok": True,
            "print": sess.state,
            "version": sess.version,
            "reports": len(sess.reports),
        }
    finally:
        sess.close()


# ----- FTPS -----

class ImplicitFTP_TLS:
    """Implicit FTPS (control TLS from connect) on :990."""

    def __init__(self, host: str, user: str, password: str, port: int = FTPS_PORT, timeout: float = 15.0) -> None:
        import ftplib

        remember_secret(password)
        self._ftp = ftplib.FTP_TLS()
        self._ftp.encoding = "utf-8"
        ctx = _tls_ctx()
        # Implicit: wrap the socket ourselves
        sock = socket.create_connection((host, port), timeout=timeout)
        ssock = ctx.wrap_socket(sock, server_hostname=host)
        self._ftp.host = host
        self._ftp.port = port
        self._ftp.sock = ssock
        self._ftp.af = ssock.family
        self._ftp.file = ssock.makefile("r", encoding=self._ftp.encoding)
        self._ftp.welcome = self._ftp.getresp()
        try:
            self._ftp.prot_p()
        except Exception:
            pass
        self._ftp.login(user=user, passwd=password)
        try:
            self._ftp.prot_p()
        except Exception:
            pass

    def nlst(self, path: str = "/") -> list[str]:
        try:
            return list(self._ftp.nlst(path))
        except Exception:
            return list(self._ftp.nlst())

    def retrlines(self, path: str = "/") -> list[str]:
        lines: list[str] = []
        cmd = f"LIST {path}" if path else "LIST"
        try:
            self._ftp.retrlines(cmd, lines.append)
        except Exception:
            self._ftp.retrlines("LIST", lines.append)
        return lines

    def stor(self, local: Path, dest: str) -> None:
        dest = dest if dest.startswith("/") else "/" + dest
        with local.open("rb") as fh:
            self._ftp.storbinary(f"STOR {dest}", fh)

    def retr(self, remote: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as fh:
            self._ftp.retrbinary(f"RETR {remote}", fh.write)

    def delete(self, remote: str) -> None:
        self._ftp.delete(remote)

    def close(self) -> None:
        try:
            self._ftp.quit()
        except Exception:
            try:
                self._ftp.close()
            except Exception:
                pass


# ----- camera -----

def snap_jpeg_6000(ip: str, access_code: str, timeout: float = 10.0) -> bytes:
    remember_secret(access_code)
    ctx = _tls_ctx()
    sock = socket.create_connection((ip, CAMERA_JPEG_PORT), timeout=timeout)
    ssock = ctx.wrap_socket(sock, server_hostname=ip)
    try:
        pkt = struct.pack("<IIII", 0x40, 0x3000, 0, 0)
        pkt += b"bblp".ljust(32, b"\0")
        pkt += access_code.encode("ascii", errors="replace").ljust(32, b"\0")
        ssock.sendall(pkt)

        def recvall(n: int) -> bytes:
            buf = b""
            while len(buf) < n:
                chunk = ssock.recv(n - len(buf))
                if not chunk:
                    raise TimeoutError("camera closed before a full JPEG frame arrived")
                buf += chunk
            return buf

        hdr = recvall(16)
        size, _itrack, _flags, _z = struct.unpack("<IIII", hdr)
        if size <= 0 or size > 8_000_000:
            raise RuntimeError(f"implausible JPEG size {size}")
        body = recvall(size)
        if not body.startswith(b"\xff\xd8"):
            # some firmwares put payload after extra bytes
            idx = body.find(b"\xff\xd8")
            if idx >= 0:
                body = body[idx:]
        return body
    finally:
        try:
            ssock.close()
        except Exception:
            pass


def snap_rtsps(ip: str, access_code: str, dest: Path, timeout: float = 20.0) -> Path:
    remember_secret(access_code)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not on PATH; needed for RTSPS :322 snapshot (X1/H2/P2)")
    url = f"rtsps://bblp:{access_code}@{ip}:{CAMERA_RTSP_PORT}/streaming/live/1"
    dest.parent.mkdir(parents=True, exist_ok=True)
    argv = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-rtsp_transport",
        "tcp",
        "-i",
        url,
        "-frames:v",
        "1",
        "-y",
        str(dest),
    ]
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0 or not dest.is_file():
        err = (proc.stderr or proc.stdout or "ffmpeg failed").strip()
        raise RuntimeError(f"RTSPS snapshot failed (enable LAN Only Liveview?): {err[-400:]}")
    return dest


def guess_camera_mode(model: str) -> str:
    m = (model or "").lower().replace(" ", "").replace("_", "")
    if any(x in m for x in ("x1", "x2", "h2", "p2")):
        return "rtsps"
    if any(x in m for x in ("p1", "a1")):
        return "jpeg"
    return "jpeg"


# ----- high-level ops -----

def require_confirm(confirm: bool, op: str) -> None:
    if not confirm:
        from bbl.output import fail
        fail(
            f"{op} moves the machine; pass --confirm (or --yes). "
            "Writes need LAN Only + Developer Mode; ACS otherwise silently drops them.",
            code=2,
        )


def describe_op(kind: str, payload: dict[str, Any] | None = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    rec = {"op": kind}
    if payload is not None:
        rec["mqtt_topic"] = "device/{serial}/request"
        rec["payload"] = payload
    if extra:
        rec.update(extra)
    return rec


def fmt_status(print_state: dict[str, Any], version: dict[str, Any] | None = None) -> str:
    stg = print_state.get("stg_cur")
    stg_name = STG_CUR.get(stg, stg)
    lines = [
        f"state:     {print_state.get('gcode_state', '?')}",
        f"stage:     {stg_name}",
        f"progress:  {print_state.get('mc_percent', '?')}%  remaining {print_state.get('mc_remaining_time', '?')} min",
        f"layer:     {print_state.get('layer_num', '?')}/{print_state.get('total_layer_num', '?')}",
        f"file:      {print_state.get('gcode_file') or print_state.get('subtask_name') or '-'}",
        f"bed:       {print_state.get('bed_temper')} / {print_state.get('bed_target_temper')} C",
        f"nozzle:    {print_state.get('nozzle_temper')} / {print_state.get('nozzle_target_temper')} C",
        f"wifi:      {print_state.get('wifi_signal', '-')}",
        f"error:     {print_state.get('print_error', 0)}",
    ]
    if version and version.get("module"):
        ota = next((m for m in version["module"] if m.get("name") == "ota"), None)
        if ota:
            lines.append(f"fw:        {ota.get('sw_ver')}")
    return "\n".join(lines)


def fmt_ams(print_state: dict[str, Any]) -> str:
    ams = print_state.get("ams") or {}
    units = ams.get("ams") or []
    lines = [
        f"tray_now={ams.get('tray_now')} tray_pre={ams.get('tray_pre')} tray_tar={ams.get('tray_tar')}",
    ]
    for unit in units:
        lines.append(f"AMS {unit.get('id')}  humidity={unit.get('humidity')} temp={unit.get('temp')}")
        for tray in unit.get("tray") or []:
            if not isinstance(tray, dict):
                continue
            lines.append(
                f"  tray {tray.get('id')}: type={tray.get('tray_type', '-')} "
                f"color={tray.get('tray_color', '-')} remain={tray.get('remain', '-')} "
                f"idx={tray.get('tray_info_idx', '-')}"
            )
    vt = print_state.get("vt_tray")
    if isinstance(vt, dict):
        lines.append(f"external: type={vt.get('tray_type')} color={vt.get('tray_color')}")
    return "\n".join(lines) if lines else "no AMS data in snapshot (send pushall; tray arrays are full-snapshot only on A1/P1)"


def fmt_hms(print_state: dict[str, Any]) -> str:
    from bbl.hms import decode_list

    decoded = decode_list(print_state.get("hms") or [])
    err = print_state.get("print_error") or 0
    lines = [f"print_error: {err} (0x{int(err):08X})" if err else "print_error: 0"]
    if not decoded:
        lines.append("hms: (none)")
        return "\n".join(lines)
    for item in decoded:
        lines.append(f"hms {item['id']}: {item['text']}  {item['wiki']}")
    return "\n".join(lines)


def live_or_dry(
    *,
    dry_run: bool,
    confirm: bool,
    write: bool,
    op_name: str,
    payload: dict[str, Any] | None,
    extra: dict[str, Any] | None,
    runner: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    desc = describe_op(op_name, payload, extra)
    if dry_run:
        return {"ok": True, "dry_run": True, **desc}
    if write:
        require_confirm(confirm, op_name)
    result = runner()
    result.setdefault("ok", True)
    result["op"] = op_name
    return result


def run_with_lib(profile: PrinterProfile, fn: Callable[[Any], Any]) -> Any:
    """Optional bambulabs-api path."""
    import bambulabs_api as bl

    remember_secret(profile.access_code)
    printer = bl.Printer(profile.ip, profile.access_code, profile.serial)
    printer.connect()
    try:
        time.sleep(1.0)
        return fn(printer)
    finally:
        try:
            printer.disconnect()
        except Exception:
            pass
