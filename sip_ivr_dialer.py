import csv
import hashlib
import json
import os
import queue
import random
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from tkinter import filedialog, ttk

DB_PATH = "sip_ivr_dialer.db"
REC_DIR = "recordings"

THEMES = {
    "dark": {
        "chrome_bg": "#151621",
        "bg": "#1B1C2A",
        "nav_bg": "#171824",
        "nav_hover": "#232538",
        "nav_active": "#2A2D45",
        "card_bg": "#222436",
        "card_border": "#333754",
        "input_bg": "#161722",
        "input_border": "#3C4061",
        "log_bg": "#12131D",
        "log_fg": "#9EE4FF",
        "pill_bg": "#26293E",
        "fg": "#F3F4FA",
        "fg_muted": "#9EA3BE",
        "nav_fg": "#C3C7DC",
        "accent": "#7C6BFF",
        "accent_soft": "#342F66",
        "accent_btn": "#6C5CE7",
        "accent_btn_hover": "#7D6FF2",
        "subtle_btn": "#2B2E44",
        "subtle_btn_hover": "#363A56",
        "subtle_border": "#424769",
        "tree_bg": "#1A1C2B",
        "tree_sel": "#36316B",
        "success": "#38D399",
        "warning": "#F7B955",
        "danger": "#FF6B81",
        "backdrop": "#0B0C12",
    },
    "light": {
        "chrome_bg": "#E9ECF3",
        "bg": "#F4F6FA",
        "nav_bg": "#ECEFF6",
        "nav_hover": "#E0E5F0",
        "nav_active": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_border": "#D6DCE8",
        "input_bg": "#F8F9FC",
        "input_border": "#C5CDDD",
        "log_bg": "#F1F4F9",
        "log_fg": "#283593",
        "pill_bg": "#FFFFFF",
        "fg": "#181B2A",
        "fg_muted": "#5C647A",
        "nav_fg": "#374057",
        "accent": "#5B4CE0",
        "accent_soft": "#EAE7FF",
        "accent_btn": "#5B4CE0",
        "accent_btn_hover": "#4B3CC9",
        "subtle_btn": "#FFFFFF",
        "subtle_btn_hover": "#EEF1F7",
        "subtle_border": "#CFD6E4",
        "tree_bg": "#FFFFFF",
        "tree_sel": "#E2DEFF",
        "success": "#149A68",
        "warning": "#C97A00",
        "danger": "#D63354",
        "backdrop": "#24283D",
    },
}


# ==============================================================================
# Veritabani Katmani (SQLite)
# ==============================================================================
class Database:
    def __init__(self, path: str = DB_PATH):
        self.path = path
        self.lock = threading.Lock()
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self.lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sip_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    server TEXT DEFAULT '',
                    port INTEGER DEFAULT 5060,
                    username TEXT DEFAULT '',
                    password TEXT DEFAULT '',
                    target_dtmf TEXT DEFAULT '1',
                    sms_trigger_mode TEXT DEFAULT 'dtmf',
                    ui_theme TEXT DEFAULT 'dark',
                    concurrent_limit INTEGER DEFAULT 3,
                    sms_template TEXT DEFAULT 'Tesekkurler, talebiniz alindi.',
                    sms_webhook_url TEXT DEFAULT '',
                    sms_api_token TEXT DEFAULT '',
                    audio_gain_db REAL DEFAULT 8.0,
                    audio_normalize INTEGER DEFAULT 1,
                    send_channel TEXT DEFAULT 'sms',
                    sms_link TEXT DEFAULT '',
                    backend_url TEXT DEFAULT ''
                );

                INSERT OR IGNORE INTO sip_settings (id) VALUES (1);

                CREATE TABLE IF NOT EXISTS answered_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone_number TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    call_id TEXT NOT NULL,
                    audio_played INTEGER DEFAULT 0,
                    answered_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS dtmf_presses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone_number TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    dtmf_digit TEXT NOT NULL,
                    sms_status TEXT DEFAULT 'Bekliyor',
                    call_id TEXT NOT NULL,
                    pressed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS call_recordings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone_number TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    call_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    format TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(sip_settings)")}
            for col, ddl in [
                ("sms_trigger_mode", "TEXT DEFAULT 'dtmf'"),
                ("ui_theme", "TEXT DEFAULT 'dark'"),
                ("sms_template", "TEXT DEFAULT 'Tesekkurler, talebiniz alindi.'"),
                ("sms_webhook_url", "TEXT DEFAULT ''"),
                ("sms_api_token", "TEXT DEFAULT ''"),
                ("audio_gain_db", "REAL DEFAULT 8.0"),
                ("audio_normalize", "INTEGER DEFAULT 1"),
                ("send_channel", "TEXT DEFAULT 'sms'"),
                ("sms_link", "TEXT DEFAULT ''"),
                ("backend_url", "TEXT DEFAULT ''"),
            ]:
                if col not in cols:
                    conn.execute(f"ALTER TABLE sip_settings ADD COLUMN {col} {ddl}")

    def get_settings(self) -> dict:
        with self.lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM sip_settings WHERE id = 1").fetchone()
            return dict(row) if row else {}

    def save_settings(self, data: dict):
        with self.lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE sip_settings
                SET server=?, port=?, username=?, password=?, target_dtmf=?,
                    sms_trigger_mode=?, ui_theme=?, concurrent_limit=?,
                    sms_template=?, sms_webhook_url=?, sms_api_token=?,
                    audio_gain_db=?, audio_normalize=?,
                    send_channel=?, sms_link=?, backend_url=?
                WHERE id = 1
                """,
                (
                    data["server"],
                    int(data["port"] or 5060),
                    data["username"],
                    data["password"],
                    data["target_dtmf"] or "1",
                    data.get("sms_trigger_mode", "dtmf")
                    if data.get("sms_trigger_mode") in ("dtmf", "answered")
                    else "dtmf",
                    data.get("ui_theme", "dark")
                    if data.get("ui_theme") in ("dark", "light")
                    else "dark",
                    int(data["concurrent_limit"] or 3),
                    data["sms_template"],
                    data["sms_webhook_url"],
                    data["sms_api_token"],
                    float(data.get("audio_gain_db", 8.0)),
                    int(data.get("audio_normalize", 1)),
                    data.get("send_channel", "sms")
                    if data.get("send_channel") in ("sms", "whatsapp")
                    else "sms",
                    data.get("sms_link", ""),
                    data.get("backend_url", ""),
                ),
            )

    def save_theme(self, theme: str):
        if theme not in ("dark", "light"):
            return
        with self.lock, self._connect() as conn:
            conn.execute("UPDATE sip_settings SET ui_theme=? WHERE id = 1", (theme,))

    def save_audio_settings(self, gain_db: float, normalize: bool):
        with self.lock, self._connect() as conn:
            conn.execute(
                "UPDATE sip_settings SET audio_gain_db=?, audio_normalize=? WHERE id = 1",
                (float(gain_db), 1 if normalize else 0),
            )

    def add_answered_call(self, phone: str, direction: str, call_id: str, audio_played: bool):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO answered_calls (phone_number, direction, call_id, audio_played, answered_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (phone, direction, call_id, 1 if audio_played else 0, now),
            )

    def add_dtmf_press(self, phone: str, direction: str, digit: str, sms_status: str, call_id: str):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO dtmf_presses (phone_number, direction, dtmf_digit, sms_status, call_id, pressed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (phone, direction, digit, sms_status, call_id, now),
            )

    def add_recording(self, phone: str, direction: str, call_id: str, file_path: str, fmt: str):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO call_recordings (phone_number, direction, call_id, file_path, format, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (phone, direction, call_id, file_path, fmt, now),
            )

    def list_answered_calls(self) -> list:
        with self.lock, self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT id, phone_number, direction, audio_played, answered_at, call_id FROM answered_calls ORDER BY id DESC"
                )
            ]

    def list_dtmf_presses(self) -> list:
        with self.lock, self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT id, phone_number, direction, dtmf_digit, sms_status, pressed_at, call_id FROM dtmf_presses ORDER BY id DESC"
                )
            ]

    def list_recordings(self) -> list:
        with self.lock, self._connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT id, phone_number, direction, format, created_at, file_path FROM call_recordings ORDER BY id DESC"
                )
            ]

    def clear_table(self, table: str):
        if table not in ("answered_calls", "dtmf_presses", "call_recordings"):
            return
        with self.lock, self._connect() as conn:
            conn.execute(f"DELETE FROM {table}")


# ==============================================================================
# Ses Donusturucu + Kazanc / Limiter (G.711 u-law <-> PCM16, MP3, WAV)
# ==============================================================================
def _linear_to_ulaw(sample: int) -> int:
    bias, clip = 0x84, 32635
    sign = 0x80 if sample < 0 else 0
    sample = min(abs(sample), clip) + bias
    exp = 7
    mask = 0x4000
    while exp > 0 and (sample & mask) == 0:
        exp -= 1
        mask >>= 1
    mant = (sample >> (exp + 3)) & 0x0F
    return (~(sign | (exp << 4) | mant)) & 0xFF


def _ulaw_to_linear(u_val: int) -> int:
    u_val = (~u_val) & 0xFF
    sign = u_val & 0x80
    exponent = (u_val >> 4) & 0x07
    mantissa = u_val & 0x0F
    sample = ((mantissa << 3) + 0x84) << exponent
    sample -= 0x84
    return -sample if sign else sample


def pcm16_to_ulaw_bytes(pcm_bytes: bytes) -> bytes:
    n = len(pcm_bytes) // 2
    samples = struct.unpack(f"<{n}h", pcm_bytes[: n * 2])
    return bytes(_linear_to_ulaw(s) for s in samples)


def ulaw_to_pcm16_bytes(ulaw_bytes: bytes) -> bytes:
    samples = [_ulaw_to_linear(b) for b in ulaw_bytes]
    return struct.pack(f"<{len(samples)}h", *samples)


def apply_pcm16_gain_and_limiter(pcm_bytes: bytes, gain_db: float = 0.0, normalize: bool = True) -> bytes:
    n = len(pcm_bytes) // 2
    if n == 0:
        return pcm_bytes
    samples = list(struct.unpack(f"<{n}h", pcm_bytes[: n * 2]))

    if normalize:
        peak = max(abs(s) for s in samples)
        if peak > 0:
            norm_mult = 23170.0 / peak
            samples = [int(max(-32768, min(32767, s * norm_mult))) for s in samples]

    mult = 10.0 ** (float(gain_db) / 20.0)
    if abs(mult - 1.0) > 1e-4:
        out = []
        limit = 32767.0
        for s in samples:
            val = s * mult
            if abs(val) > limit * 0.85:
                sign = 1.0 if val >= 0 else -1.0
                excess = (abs(val) - limit * 0.85) / (limit * 1.5)
                val = sign * limit * (0.85 + 0.15 * (excess / (1.0 + excess)))
            out.append(int(max(-32768, min(32767, val))))
        samples = out

    return struct.pack(f"<{len(samples)}h", *samples)


def load_audio_pcm16_8k(file_path: str) -> bytes:
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".wav":
        with wave.open(file_path, "rb") as wf:
            ch, sw, sr = wf.getnchannels(), wf.getsampwidth(), wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        if sw != 2:
            raise ValueError("Sadece 16-bit WAV desteklenir.")
        samples = list(struct.unpack(f"<{len(frames)//2}h", frames))
        if ch > 1:
            samples = [
                int(sum(samples[i : i + ch]) / ch)
                for i in range(0, len(samples), ch)
            ]
        if sr != 8000 and samples:
            ratio = sr / 8000.0
            samples = [samples[int(i * ratio)] for i in range(int(len(samples) / ratio))]
        return struct.pack(f"<{len(samples)}h", *samples)

    try:
        import miniaudio  # type: ignore

        decoded = miniaudio.decode_file(
            file_path,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=8000,
        )
        return bytes(decoded.samples)
    except Exception:
        pass

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return subprocess.check_output(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                file_path,
                "-f",
                "s16le",
                "-ac",
                "1",
                "-ar",
                "8000",
                "-",
            ],
        )

    raise RuntimeError("MP3 okunamadi. 'pip install miniaudio' kurun veya WAV kullanin.")


def save_recording_mp3_or_wav(ulaw_bytes: bytes, base_name: str) -> tuple[str, str]:
    os.makedirs(REC_DIR, exist_ok=True)
    wav_path = os.path.join(REC_DIR, f"{base_name}.wav")
    mp3_path = os.path.join(REC_DIR, f"{base_name}.mp3")

    pcm = ulaw_to_pcm16_bytes(ulaw_bytes)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(pcm)

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    wav_path,
                    "-codec:a",
                    "libmp3lame",
                    "-q:a",
                    "4",
                    mp3_path,
                ],
                check=True,
            )
            os.remove(wav_path)
            return mp3_path, "MP3"
        except Exception:
            pass

    return wav_path, "WAV"


# ==============================================================================
# SIP + RTP + SMS/WhatsApp Motoru
# ==============================================================================
class SipEngine:
    def __init__(self, db: Database, log_cb, refresh_cb, status_cb):
        self.db = db
        self.log = log_cb
        self.refresh = refresh_cb
        self.set_status = status_cb

        self.sock: socket.socket | None = None
        self.running = False
        self.registered = False
        self.stop_campaign = threading.Event()
        self.local_ip = self._detect_local_ip()
        self.sip_port = 5060

        self.raw_pcm_8k: bytes = b""
        self.audio_ulaw: bytes = b""
        self.gain_db: float = 8.0
        self.normalize_audio: bool = True

        self.rtp_port_counter = 20000
        self.rtp_lock = threading.Lock()
        self.active_calls: dict[str, dict] = {}
        self.call_lock = threading.Lock()

    def set_audio_source(self, pcm_8k: bytes, gain_db: float, normalize: bool):
        self.raw_pcm_8k = pcm_8k
        self.gain_db = float(gain_db)
        self.normalize_audio = bool(normalize)
        self.rebuild_ulaw_audio()

    def rebuild_ulaw_audio(self):
        if not self.raw_pcm_8k:
            self.audio_ulaw = b""
            return
        processed = apply_pcm16_gain_and_limiter(
            self.raw_pcm_8k,
            gain_db=self.gain_db,
            normalize=self.normalize_audio,
        )
        self.audio_ulaw = pcm16_to_ulaw_bytes(processed)

    @staticmethod
    def _detect_local_ip() -> str:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 53))
                return s.getsockname()[0]
        except Exception:
            return "127.0.0.1"

    def _alloc_rtp_port(self) -> int:
        with self.rtp_lock:
            p = self.rtp_port_counter
            self.rtp_port_counter += 2
            if self.rtp_port_counter > 40000:
                self.rtp_port_counter = 20000
            return p

    def start_listener(self):
        if self.running:
            return
        s = self.db.get_settings()
        if not (s.get("server") or "").strip():
            raise ValueError("Once SIP Sunucu adresini girin.")
        self.sip_port = int(s.get("port") or 5060)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", self.sip_port))
        self.sock.settimeout(0.5)
        self.running = True
        self.set_status("Baglaniyor...", len(self.active_calls))
        threading.Thread(target=self._recv_loop, daemon=True).start()
        self.register()

    def stop_listener(self):
        self.running = False
        self.registered = False
        self.stop_campaign.set()
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.set_status("Cevrimdisi", 0)

    @staticmethod
    def _parse_headers(raw: str):
        parts = raw.split("\r\n\r\n", 1)
        lines = parts[0].split("\r\n")
        body = parts[1] if len(parts) > 1 else ""
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        return lines[0], headers, body

    @staticmethod
    def _digest_auth(username: str, password: str, method: str, uri: str, challenge: str) -> str:
        def ex(key):
            m = re.search(rf'{key}="?([^",\s]+)"?', challenge)
            return m.group(1) if m else ""

        realm, nonce, qop, opaque = (
            ex("realm"),
            ex("nonce"),
            ex("qop"),
            ex("opaque"),
        )
        ha1 = hashlib.md5(f"{username}:{realm}:{password}".encode()).hexdigest()
        ha2 = hashlib.md5(f"{method}:{uri}".encode()).hexdigest()
        if "auth" in qop:
            nc = "00000001"
            cnonce = hashlib.md5(str(time.time()).encode()).hexdigest()[:8]
            resp = hashlib.md5(f"{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}".encode()).hexdigest()
            hdr = (
                f'Digest username="{username}", realm="{realm}", nonce="{nonce}", '
                f'uri="{uri}", response="{resp}", algorithm=MD5, qop=auth, '
                f'nc={nc}, cnonce="{cnonce}"'
            )
        else:
            resp = hashlib.md5(f"{ha1}:{nonce}:{ha2}".encode()).hexdigest()
            hdr = (
                f'Digest username="{username}", realm="{realm}", nonce="{nonce}", '
                f'uri="{uri}", response="{resp}", algorithm=MD5'
            )
        if opaque:
            hdr += f', opaque="{opaque}"'
        return hdr

    def _send_sip(self, msg: str):
        s = self.db.get_settings()
        if self.sock:
            self.sock.sendto(
                msg.encode("utf-8"),
                (s["server"].strip(), int(s.get("port") or 5060)),
            )

    def register(self, auth_header: str | None = None):
        s = self.db.get_settings()
        user, server = s["username"].strip(), s["server"].strip()
        if not user or not server:
            return
        lines = [
            f"REGISTER sip:{server} SIP/2.0",
            f"Via: SIP/2.0/UDP {self.local_ip}:{self.sip_port};branch=z9hG4bK{random.randint(100000,999999)};rport",
            "Max-Forwards: 70",
            f"From: <sip:{user}@{server}>;tag={random.randint(1000,9999)}",
            f"To: <sip:{user}@{server}>",
            f"Call-ID: reg-{int(time.time())}@{self.local_ip}",
            f"CSeq: {2 if auth_header else 1} REGISTER",
            f"Contact: <sip:{user}@{self.local_ip}:{self.sip_port}>",
            "Expires: 300",
            "Content-Length: 0",
        ]
        if auth_header:
            lines.insert(-1, f"Authorization: {auth_header}")
        self._send_sip("\r\n".join(lines) + "\r\n")
        self.log(f"SIP REGISTER gonderildi -> {server}")

    def send_sms(self, phone: str, digit: str = "ANSWERED") -> str:
        s = self.db.get_settings()
        channel = (s.get("send_channel") or "sms").strip().lower()
        if channel not in ("sms", "whatsapp"):
            channel = "sms"
        link = (s.get("sms_link") or "").strip()

        template = s.get("sms_template") or ""
        msg = (
            template.replace("{phone}", phone)
            .replace("{digit}", digit)
            .replace("{link}", link)
            .strip()
        )
        if not msg:
            return "Mesaj bos"

        webhook = (s.get("sms_webhook_url") or "").strip()
        token = (s.get("sms_api_token") or "").strip()

        if webhook:
            try:
                payload = json.dumps(
                    {
                        "to": phone,
                        "message": msg,
                        "digit": digit,
                        "channel": channel,
                    }
                ).encode("utf-8")
                headers = {
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/plain, */*",
                    "User-Agent": "PostmanRuntime/7.42.0",
                }
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                req = urllib.request.Request(
                    webhook, data=payload, headers=headers, method="POST"
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    self.log(f"{channel.upper()} Webhook ({phone}): HTTP {resp.status}")
                    return f"Gonderildi (HTTP {resp.status})"
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", errors="ignore")
                except Exception:
                    pass
                self.log(
                    f"{channel.upper()} HTTP {exc.code} ({phone}): {detail[:180]}"
                )
                return f"Hata: HTTP {exc.code}"
            except Exception as exc:
                self.log(f"{channel.upper()} Webhook hatasi ({phone}): {exc}")
                return f"Hata: {exc}"

        if channel == "whatsapp":
            return "WhatsApp icin webhook URL gerekli (Backend URL) girdiniz mi?"

        server, user = s["server"].strip(), s["username"].strip()
        if server and user and self.running:
            body = msg.encode("utf-8")
            sip_msg = (
                "\r\n".join(
                    [
                        f"MESSAGE sip:{phone}@{server} SIP/2.0",
                        f"Via: SIP/2.0/UDP {self.local_ip}:{self.sip_port};branch=z9hG4bK{random.randint(100000,999999)};rport",
                        "Max-Forwards: 70",
                        f"From: <sip:{user}@{server}>;tag={random.randint(1000,9999)}",
                        f"To: <sip:{phone}@{server}>",
                        f"Call-ID: sms-{int(time.time()*1000)}@{self.local_ip}",
                        "CSeq: 1 MESSAGE",
                        "Content-Type: text/plain; charset=utf-8",
                        f"Content-Length: {len(body)}",
                    ]
                )
                + "\r\n\r\n"
                + msg
            )
            self._send_sip(sip_msg)
            self.log(f"SIP MESSAGE gonderildi -> {phone}")
            return "SIP MESSAGE"
        return "SMS ayarlanmadi"

    def _recv_loop(self):
        while self.running and self.sock:
            try:
                data, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            text = data.decode("utf-8", errors="ignore")
            start_line, headers, body = self._parse_headers(text)
            call_id = headers.get("call-id", "")

            if start_line.startswith("SIP/2.0 "):
                code = start_line.split()[1]
                cseq = headers.get("cseq", "")
                if code in ("401", "407"):
                    chal = (
                        headers.get("www-authenticate")
                        or headers.get("proxy-authenticate")
                        or ""
                    )
                    s = self.db.get_settings()
                    if "REGISTER" in cseq:
                        auth = self._digest_auth(
                            s["username"],
                            s["password"],
                            "REGISTER",
                            f"sip:{s['server']}",
                            chal,
                        )
                        self.register(auth)
                    elif "INVITE" in cseq:
                        with self.call_lock:
                            ctx = self.active_calls.get(call_id)
                        if ctx and not ctx.get("auth_sent"):
                            ctx["auth_sent"] = True
                            uri = f"sip:{ctx['phone']}@{s['server']}"
                            auth = self._digest_auth(
                                s["username"], s["password"], "INVITE", uri, chal
                            )
                            self._send_ack(ctx, headers)
                            self._send_invite(ctx, auth)
                elif code == "200" and "REGISTER" in cseq:
                    self.registered = True
                    self.set_status("Kayitli (SIP)", len(self.active_calls))
                    self.log("SIP REGISTER basarili.")
                elif code == "200" and "INVITE" in cseq:
                    with self.call_lock:
                        ctx = self.active_calls.get(call_id)
                    if ctx and not ctx.get("answered"):
                        ctx["answered"] = True
                        ctx["remote_rtp"] = self._extract_sdp_rtp(body)
                        ctx["to_tag"] = self._extract_tag(headers.get("to", ""))
                        self._send_ack(ctx, headers)
                        threading.Thread(
                            target=self._handle_active_call, args=(ctx,), daemon=True
                        ).start()
            elif start_line.startswith("INVITE "):
                self._handle_inbound_invite(headers, body, addr)
            elif start_line.startswith("BYE "):
                self._send_ok(headers, addr)
                with self.call_lock:
                    ctx = self.active_calls.get(call_id)
                    if ctx:
                        ctx["ended"] = True

    @staticmethod
    def _extract_tag(hdr: str) -> str:
        m = re.search(r"tag=([^\s;]+)", hdr)
        return m.group(1) if m else str(random.randint(1000, 9999))

    @staticmethod
    def _extract_sdp_rtp(sdp: str):
        ip = port = None
        for line in sdp.splitlines():
            if line.startswith("c=IN IP4 "):
                ip = line.split()[-1].strip()
            elif line.startswith("m=audio "):
                parts = line.split()
                if len(parts) >= 2:
                    port = int(parts[1])
        return (ip, port) if ip and port else None

    def _send_ok(self, headers: dict, addr):
        resp = (
            "\r\n".join(
                [
                    "SIP/2.0 200 OK",
                    f"Via: {headers.get('via', '')}",
                    f"From: {headers.get('from', '')}",
                    f"To: {headers.get('to', '')};tag={random.randint(1000,9999)}",
                    f"Call-ID: {headers.get('call-id', '')}",
                    f"CSeq: {headers.get('cseq', '')}",
                    "Content-Length: 0",
                ]
            )
            + "\r\n"
        )
        if self.sock:
            self.sock.sendto(resp.encode("utf-8"), addr)

    def _send_ack(self, ctx: dict, resp_headers: dict):
        s = self.db.get_settings()
        server, user = s["server"].strip(), s["username"].strip()
        ack = (
            "\r\n".join(
                [
                    f"ACK sip:{ctx['phone']}@{server} SIP/2.0",
                    f"Via: SIP/2.0/UDP {self.local_ip}:{self.sip_port};branch=z9hG4bK{random.randint(100000,999999)};rport",
                    f"From: <sip:{user}@{server}>;tag={ctx['from_tag']}",
                    f"To: {resp_headers.get('to', f'<sip:{ctx["phone"]}@{server}>')}",
                    f"Call-ID: {ctx['call_id']}",
                    f"CSeq: {ctx['cseq']} ACK",
                    "Content-Length: 0",
                ]
            )
            + "\r\n"
        )
        self._send_sip(ack)

    def _send_bye(self, ctx: dict):
        s = self.db.get_settings()
        server, user = s["server"].strip(), s["username"].strip()
        bye = (
            "\r\n".join(
                [
                    f"BYE sip:{ctx['phone']}@{server} SIP/2.0",
                    f"Via: SIP/2.0/UDP {self.local_ip}:{self.sip_port};branch=z9hG4bK{random.randint(100000,999999)};rport",
                    f"From: <sip:{user}@{server}>;tag={ctx['from_tag']}",
                    f"To: <sip:{ctx['phone']}@{server}>;tag={ctx.get('to_tag', '')}",
                    f"Call-ID: {ctx['call_id']}",
                    f"CSeq: {ctx['cseq'] + 1} BYE",
                    "Content-Length: 0",
                ]
            )
            + "\r\n"
        )
        self._send_sip(bye)

    def _build_sdp(self, rtp_port: int) -> str:
        return (
            "\r\n".join(
                [
                    "v=0",
                    f"o=- {int(time.time())} 1 IN IP4 {self.local_ip}",
                    "s=SIP IVR",
                    f"c=IN IP4 {self.local_ip}",
                    "t=0 0",
                    f"m=audio {rtp_port} RTP/AVP 0 101",
                    "a=rtpmap:0 PCMU/8000",
                    "a=rtpmap:101 telephone-event/8000",
                    "a=fmtp:101 0-15",
                    "a=sendrecv",
                ]
            )
            + "\r\n"
        )

    def _send_invite(self, ctx: dict, auth_header: str | None = None):
        s = self.db.get_settings()
        server, user = s["server"].strip(), s["username"].strip()
        ctx["cseq"] = 2 if auth_header else 1
        sdp = self._build_sdp(ctx["local_rtp_port"])
        lines = [
            f"INVITE sip:{ctx['phone']}@{server} SIP/2.0",
            f"Via: SIP/2.0/UDP {self.local_ip}:{self.sip_port};branch=z9hG4bK{random.randint(100000,999999)};rport",
            "Max-Forwards: 70",
            f"From: <sip:{user}@{server}>;tag={ctx['from_tag']}",
            f"To: <sip:{ctx['phone']}@{server}>",
            f"Call-ID: {ctx['call_id']}",
            f"CSeq: {ctx['cseq']} INVITE",
            f"Contact: <sip:{user}@{self.local_ip}:{self.sip_port}>",
            "Content-Type: application/sdp",
            f"Content-Length: {len(sdp.encode('utf-8'))}",
        ]
        if auth_header:
            lines.insert(-1, f"Authorization: {auth_header}")
        self._send_sip("\r\n".join(lines) + "\r\n\r\n" + sdp)

    def _handle_inbound_invite(self, headers: dict, body: str, addr):
        from_hdr = headers.get("from", "")
        m = re.search(r"sip:([^@>;]+)", from_hdr)
        caller = m.group(1) if m else addr[0]
        call_id = headers.get("call-id", "")
        local_rtp_port = self._alloc_rtp_port()
        to_tag = str(random.randint(1000, 9999))
        ctx = {
            "phone": caller,
            "direction": "inbound",
            "call_id": call_id,
            "from_tag": self._extract_tag(from_hdr),
            "to_tag": to_tag,
            "cseq": 1,
            "local_rtp_port": local_rtp_port,
            "remote_rtp": self._extract_sdp_rtp(body),
            "answered": True,
            "ended": False,
        }
        with self.call_lock:
            self.active_calls[call_id] = ctx
        sdp = self._build_sdp(local_rtp_port)
        resp = (
            "\r\n".join(
                [
                    "SIP/2.0 200 OK",
                    f"Via: {headers.get('via', '')}",
                    f"From: {from_hdr}",
                    f"To: {headers.get('to', '')};tag={to_tag}",
                    f"Call-ID: {call_id}",
                    f"CSeq: {headers.get('cseq', '1 INVITE')}",
                    f"Contact: <sip:{self.local_ip}:{self.sip_port}>",
                    "Content-Type: application/sdp",
                    f"Content-Length: {len(sdp.encode('utf-8'))}",
                ]
            )
            + "\r\n\r\n"
            + sdp
        )
        if self.sock:
            self.sock.sendto(resp.encode("utf-8"), addr)
        self.log(f"Gelen arama yanitlandi: {caller}")
        threading.Thread(
            target=self._handle_active_call, args=(ctx,), daemon=True
        ).start()

    def _handle_active_call(self, ctx: dict):
        self.set_status(
            "Kayitli (SIP)" if self.registered else "Aktif", len(self.active_calls)
        )
        s = self.db.get_settings()
        target_dtmf = (s.get("target_dtmf") or "1").strip()
        trigger_mode = (s.get("sms_trigger_mode") or "dtmf").strip()
        audio_played = bool(self.audio_ulaw)
        self.db.add_answered_call(
            ctx["phone"], ctx["direction"], ctx["call_id"], audio_played
        )
        self.refresh()

        if trigger_mode == "answered":
            sms_status = self.send_sms(ctx["phone"], "ANSWERED")
            self.db.add_dtmf_press(
                ctx["phone"], ctx["direction"], "ACILDI", sms_status, ctx["call_id"]
            )
            self.refresh()

        rtp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rtp_sock.bind(("0.0.0.0", ctx["local_rtp_port"]))
        rtp_sock.settimeout(0.05)

        dtmf_map = {
            0: "0",
            1: "1",
            2: "2",
            3: "3",
            4: "4",
            5: "5",
            6: "6",
            7: "7",
            8: "8",
            9: "9",
            10: "*",
            11: "#",
            12: "A",
            13: "B",
            14: "C",
            15: "D",
        }
        detected = set()
        recorded_ulaw = bytearray()
        rec_lock = threading.Lock()

        def rtp_rx():
            while not ctx.get("ended"):
                try:
                    pkt, raddr = rtp_sock.recvfrom(2048)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not ctx.get("remote_rtp"):
                    ctx["remote_rtp"] = raddr
                if len(pkt) < 13:
                    continue
                pt = pkt[1] & 0x7F
                if pt == 0:
                    with rec_lock:
                        recorded_ulaw.extend(pkt[12:])
                elif pt == 101 and len(pkt) >= 16:
                    event_code = pkt[12]
                    end_bit = (pkt[13] & 0x80) != 0
                    digit = dtmf_map.get(event_code)
                    if digit and end_bit and digit not in detected:
                        detected.add(digit)
                        self.log(f"DTMF ({ctx['phone']}): {digit}")
                        if trigger_mode == "dtmf" and digit == target_dtmf:
                            sms_status = self.send_sms(ctx["phone"], digit)
                            self.db.add_dtmf_press(
                                ctx["phone"],
                                ctx["direction"],
                                digit,
                                sms_status,
                                ctx["call_id"],
                            )
                            self.refresh()

        threading.Thread(target=rtp_rx, daemon=True).start()

        seq = random.randint(1, 60000)
        ts = random.randint(1, 1000000)
        ssrc = random.randint(1, 0xFFFFFFFF)
        payload = self.audio_ulaw or (b"\xff" * 160 * 50)
        offset = 0
        deadline = time.time() + max(len(payload) / 8000.0 + 3.0, 8.0)

        while not ctx.get("ended") and time.time() < deadline:
            remote = ctx.get("remote_rtp")
            if remote:
                chunk = payload[offset : offset + 160]
                offset += len(chunk) if chunk else 0
                if len(chunk) < 160:
                    chunk = (chunk or b"") + (b"\xff" * (160 - len(chunk)))
                header = struct.pack(
                    "!BBHII", 0x80, 0, seq & 0xFFFF, ts & 0xFFFFFFFF, ssrc
                )
                try:
                    rtp_sock.sendto(header + chunk, remote)
                except OSError:
                    break
                seq += 1
                ts += 160
            time.sleep(0.02)

        ctx["ended"] = True
        rtp_sock.close()
        if ctx["direction"] == "outbound":
            self._send_bye(ctx)

        with rec_lock:
            raw_rec = bytes(recorded_ulaw)
        if len(raw_rec) > 1600:
            base = f"call_{ctx['phone']}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            path, fmt = save_recording_mp3_or_wav(raw_rec, base)
            self.db.add_recording(
                ctx["phone"], ctx["direction"], ctx["call_id"], path, fmt
            )
            self.log(f"Kayit alindi ({fmt}): {path}")

        with self.call_lock:
            self.active_calls.pop(ctx["call_id"], None)
        self.set_status(
            "Kayitli (SIP)" if self.registered else "Cevrimdisi",
            len(self.active_calls),
        )
        self.refresh()

    def call_number(self, phone: str):
        if self.stop_campaign.is_set():
            return
        call_id = f"call-{phone}-{int(time.time()*1000)}@{self.local_ip}"
        ctx = {
            "phone": phone,
            "direction": "outbound",
            "call_id": call_id,
            "from_tag": str(random.randint(1000, 9999)),
            "cseq": 1,
            "local_rtp_port": self._alloc_rtp_port(),
            "answered": False,
            "ended": False,
        }
        with self.call_lock:
            self.active_calls[call_id] = ctx
        self.log(f"Araniyor: {phone}")
        self._send_invite(ctx)
        deadline = time.time() + 25
        while (
            not ctx["ended"]
            and time.time() < deadline
            and not self.stop_campaign.is_set()
        ):
            time.sleep(0.2)
        ctx["ended"] = True

    def run_campaign(self, numbers: list[str], mode: str):
        self.stop_campaign.clear()
        s = self.db.get_settings()
        limit = max(1, int(s.get("concurrent_limit") or 3))
        if mode == "sequential":
            for num in numbers:
                if self.stop_campaign.is_set():
                    break
                self.call_number(num)
        else:
            with ThreadPoolExecutor(max_workers=limit) as pool:
                for f in [pool.submit(self.call_number, n) for n in numbers]:
                    if self.stop_campaign.is_set():
                        break
                    try:
                        f.result()
                    except Exception as exc:
                        self.log(f"Arama hatasi: {exc}")
        self.log("Kampanya tamamlandi.")


# ==============================================================================
# Avalonia tarzi ozel widget'lar
# ==============================================================================
class AvaloniaDialog(tk.Toplevel):
    def __init__(
        self,
        parent,
        palette: dict,
        title: str,
        message: str,
        kind: str = "info",
        confirm: bool = False,
    ):
        super().__init__(parent)
        self.result = False
        p = palette

        self.overrideredirect(True)
        self.configure(bg=p["backdrop"])
        self.transient(parent)
        self.grab_set()

        w, h = 430, 205
        px = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{px}+{py}")

        kind_cfg = {
            "info": ("ℹ", p["accent"]),
            "success": ("✓", p["success"]),
            "warning": ("⚠", p["warning"]),
            "error": ("✕", p["danger"]),
        }
        icon, accent = kind_cfg.get(kind, ("ℹ", p["accent"]))

        shell = tk.Frame(
            self, bg=p["card_bg"], highlightbackground=accent, highlightthickness=1
        )
        shell.pack(fill="both", expand=True, padx=2, pady=2)

        top_bar = tk.Frame(shell, bg=accent, height=4)
        top_bar.pack(fill="x")

        body = tk.Frame(shell, bg=p["card_bg"], padx=22, pady=18)
        body.pack(fill="both", expand=True)

        hdr = tk.Frame(body, bg=p["card_bg"])
        hdr.pack(fill="x")
        badge = tk.Label(
            hdr,
            text=icon,
            bg=p["accent_soft"],
            fg=accent,
            font=("Segoe UI", 12, "bold"),
            width=2,
            height=1,
        )
        badge.pack(side="left", padx=(0, 12))
        tk.Label(
            hdr,
            text=title,
            bg=p["card_bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 13),
            anchor="w",
        ).pack(side="left", fill="x")

        tk.Label(
            body,
            text=message,
            bg=p["card_bg"],
            fg=p["fg_muted"],
            font=("Segoe UI", 10),
            justify="left",
            wraplength=375,
            anchor="w",
        ).pack(fill="both", expand=True, pady=(14, 16))

        btn_row = tk.Frame(body, bg=p["card_bg"])
        btn_row.pack(fill="x")

        def _finish(val: bool):
            self.result = val
            self.grab_release()
            self.destroy()

        if confirm:
            cancel_btn = tk.Button(
                btn_row,
                text="Vazgeç",
                bg=p["subtle_btn"],
                fg=p["fg"],
                activebackground=p["subtle_btn_hover"],
                activeforeground=p["fg"],
                relief="flat",
                bd=0,
                padx=16,
                pady=7,
                cursor="hand2",
                command=lambda: _finish(False),
            )
            cancel_btn.pack(side="right", padx=(8, 0))

        ok_btn = tk.Button(
            btn_row,
            text="Evet" if confirm else "Tamam",
            bg=accent,
            fg="#FFFFFF",
            activebackground=p["accent_btn_hover"],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=18,
            pady=7,
            cursor="hand2",
            command=lambda: _finish(True),
        )
        ok_btn.pack(side="right")

        self.bind("<Escape>", lambda _e: _finish(False))
        self.bind("<Return>", lambda _e: _finish(True))
        self.wait_window()


class AvaloniaToast(tk.Toplevel):
    def __init__(
        self,
        parent,
        palette: dict,
        title: str,
        message: str,
        kind: str = "info",
        duration_ms: int = 3200,
    ):
        super().__init__(parent)
        p = palette
        self.overrideredirect(True)
        self.attributes("-topmost", True)

        kind_map = {
            "info": p["accent"],
            "success": p["success"],
            "warning": p["warning"],
            "error": p["danger"],
        }
        accent = kind_map.get(kind, p["accent"])

        frame = tk.Frame(
            self, bg=p["card_bg"], highlightbackground=accent, highlightthickness=1
        )
        frame.pack(fill="both", expand=True)

        tk.Frame(frame, bg=accent, width=4).pack(side="left", fill="y")
        inner = tk.Frame(frame, bg=p["card_bg"], padx=14, pady=10)
        inner.pack(side="left", fill="both", expand=True)

        tk.Label(
            inner,
            text=title,
            bg=p["card_bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 10),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            inner,
            text=message,
            bg=p["card_bg"],
            fg=p["fg_muted"],
            font=("Segoe UI", 9),
            anchor="w",
            wraplength=290,
        ).pack(fill="x")

        self.update_idletasks()
        w, h = 330, 68
        x = parent.winfo_rootx() + parent.winfo_width() - w - 24
        y = parent.winfo_rooty() + parent.winfo_height() - h - 24
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.after(duration_ms, self._safe_destroy)

    def _safe_destroy(self):
        try:
            self.destroy()
        except Exception:
            pass


class AvaloniaNavItem(tk.Frame):
    def __init__(self, parent, key: str, icon: str, text: str, on_click, palette: dict):
        super().__init__(parent, bg=palette["nav_bg"], cursor="hand2")
        self.key = key
        self.on_click = on_click
        self.palette = palette
        self.selected = False

        self.indicator = tk.Frame(self, bg=palette["nav_bg"], width=3)
        self.indicator.pack(side="left", fill="y", padx=(5, 0), pady=9)

        self.lbl = tk.Label(
            self,
            text=f"{icon}   {text}",
            bg=palette["nav_bg"],
            fg=palette["nav_fg"],
            font=("Segoe UI", 10),
            anchor="w",
            padx=12,
            pady=10,
        )
        self.lbl.pack(side="left", fill="both", expand=True)

        for w in (self, self.indicator, self.lbl):
            w.bind("<Button-1>", lambda _e, k=key: self.on_click(k))
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)

    def _on_enter(self, _e):
        if not self.selected:
            self._set_bg(self.palette["nav_hover"])

    def _on_leave(self, _e):
        if not self.selected:
            self._set_bg(self.palette["nav_bg"])

    def _set_bg(self, color: str):
        self.configure(bg=color)
        self.lbl.configure(bg=color)
        if not self.selected:
            self.indicator.configure(bg=color)

    def set_selected(self, selected: bool):
        self.selected = selected
        if selected:
            self._set_bg(self.palette["nav_active"])
            self.indicator.configure(bg=self.palette["accent"])
            self.lbl.configure(fg=self.palette["fg"], font=("Segoe UI Semibold", 10))
        else:
            self._set_bg(self.palette["nav_bg"])
            self.indicator.configure(bg=self.palette["nav_bg"])
            self.lbl.configure(fg=self.palette["nav_fg"], font=("Segoe UI", 10))

    def apply_theme(self, palette: dict):
        self.palette = palette
        self.set_selected(self.selected)


class AvaloniaCard(tk.Frame):
    def __init__(
        self,
        parent,
        palette: dict,
        title: str | None = None,
        subtitle: str | None = None,
    ):
        super().__init__(
            parent,
            bg=palette["card_bg"],
            highlightbackground=palette["card_border"],
            highlightthickness=1,
        )
        self.body = tk.Frame(self, bg=palette["card_bg"], padx=18, pady=15)
        self.body.pack(fill="both", expand=True)

        self.title_lbl = None
        self.sub_lbl = None
        if title:
            self.title_lbl = tk.Label(
                self.body,
                text=title,
                bg=palette["card_bg"],
                fg=palette["fg"],
                font=("Segoe UI Semibold", 11),
                anchor="w",
            )
            self.title_lbl.pack(fill="x")
        if subtitle:
            self.sub_lbl = tk.Label(
                self.body,
                text=subtitle,
                bg=palette["card_bg"],
                fg=palette["fg_muted"],
                font=("Segoe UI", 9),
                anchor="w",
            )
            self.sub_lbl.pack(fill="x", pady=(2, 11))

    def apply_theme(self, palette: dict):
        self.configure(
            bg=palette["card_bg"], highlightbackground=palette["card_border"]
        )
        self.body.configure(bg=palette["card_bg"])
        if self.title_lbl:
            self.title_lbl.configure(bg=palette["card_bg"], fg=palette["fg"])
        if self.sub_lbl:
            self.sub_lbl.configure(bg=palette["card_bg"], fg=palette["fg_muted"])


# ==============================================================================
# Ana Uygulama
# ==============================================================================
class AvaloniaApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SIP IVR Studio")
        self.geometry("1180x800")
        self.minsize(960, 660)

        self.db = Database()
        self.ui_queue: queue.Queue = queue.Queue()
        self.engine = SipEngine(
            self.db, self.log_msg, self.request_refresh, self.set_status_bar
        )

        settings = self.db.get_settings()
        self.theme_name = (
            settings.get("ui_theme") if settings.get("ui_theme") in THEMES else "dark"
        )
        self.palette = THEMES[self.theme_name]

        self.audio_path_var = tk.StringVar()
        self.gain_db_var = tk.DoubleVar(value=float(settings.get("audio_gain_db", 8.0)))
        self.normalize_var = tk.BooleanVar(value=bool(settings.get("audio_normalize", 1)))
        self.gain_label_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Cevrimdisi")
        self.active_calls_var = tk.StringVar(value="0 aktif cagri")
        self.mode_var = tk.StringVar(value="sequential")
        self.sms_mode_var = tk.StringVar(
            value=settings.get("sms_trigger_mode")
            if settings.get("sms_trigger_mode") in ("dtmf", "answered")
            else "dtmf"
        )
        self.channel_var = tk.StringVar(
            value=settings.get("send_channel")
            if settings.get("send_channel") in ("sms", "whatsapp")
            else "sms"
        )
        self.theme_btn_var = tk.StringVar()

        self.engine.gain_db = self.gain_db_var.get()
        self.engine.normalize_audio = self.normalize_var.get()
        self._update_gain_label()
        self._update_theme_btn_label()

        self.cards: list[AvaloniaCard] = []
        self.themed_frames: list[tk.Frame] = []
        self.themed_labels: list[tuple[tk.Label, str]] = []
        self.themed_entries: list[tk.Entry] = []
        self.themed_radios: list[tk.Radiobutton] = []
        self.themed_checks: list[tk.Checkbutton] = []

        self._setup_styles()
        self._build_shell()
        self._build_pages()
        self.current_page = "settings"
        self._select_nav("settings")
        self._load_settings_to_form()
        self.apply_theme(self.theme_name, persist=False)
        self.refresh_tables()
        self.after(200, self._process_ui_queue)

    # ---- Mesaj yardimcilari ----
    def show_alert(self, title: str, message: str, kind: str = "info"):
        AvaloniaDialog(self, self.palette, title, message, kind=kind, confirm=False)

    def show_confirm(self, title: str, message: str, kind: str = "warning") -> bool:
        dlg = AvaloniaDialog(self, self.palette, title, message, kind=kind, confirm=True)
        return dlg.result

    def show_toast(self, title: str, message: str, kind: str = "info"):
        AvaloniaToast(self, self.palette, title, message, kind=kind)

    def _update_gain_label(self):
        g = self.gain_db_var.get()
        sign = "+" if g >= 0 else ""
        self.gain_label_var.set(f"{sign}{g:.1f} dB")

    def _update_theme_btn_label(self):
        self.theme_btn_var.set(
            "☀ Light Mod" if self.theme_name == "dark" else "🌙 Dark Mod"
        )

    def _setup_styles(self):
        p = self.palette
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Avalonia.TButton",
            background=p["accent_btn"],
            foreground="#FFFFFF",
            borderwidth=0,
            focusthickness=0,
            padding=(15, 7),
            font=("Segoe UI Semibold", 9),
        )
        style.map(
            "Avalonia.TButton",
            background=[
                ("active", p["accent_btn_hover"]),
                ("pressed", p["accent_btn_hover"]),
            ],
        )

        style.configure(
            "Subtle.TButton",
            background=p["subtle_btn"],
            foreground=p["fg"],
            borderwidth=1,
            bordercolor=p["subtle_border"],
            padding=(12, 6),
            font=("Segoe UI", 9),
        )
        style.map("Subtle.TButton", background=[("active", p["subtle_btn_hover"])])

        style.configure(
            "Avalonia.Horizontal.TScale",
            background=p["card_bg"],
            troughcolor=p["input_border"],
            bordercolor=p["card_border"],
            lightcolor=p["accent"],
            darkcolor=p["accent_btn"],
        )

        style.configure(
            "Avalonia.Treeview",
            background=p["tree_bg"],
            foreground=p["fg"],
            fieldbackground=p["tree_bg"],
            bordercolor=p["card_border"],
            rowheight=31,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Avalonia.Treeview.Heading",
            background=p["card_bg"],
            foreground=p["fg"],
            relief="flat",
            padding=(8, 6),
            font=("Segoe UI Semibold", 9),
        )
        style.map(
            "Avalonia.Treeview",
            background=[("selected", p["tree_sel"])],
            foreground=[("selected", p["fg"])],
        )

    def _build_shell(self):
        p = self.palette
        self.configure(bg=p["bg"])

        self.topbar = tk.Frame(self, bg=p["chrome_bg"], height=52)
        self.topbar.pack(fill="x")
        self.topbar.pack_propagate(False)

        self.brand_badge = tk.Label(
            self.topbar,
            text="◆",
            bg=p["chrome_bg"],
            fg=p["accent"],
            font=("Segoe UI", 14),
            padx=14,
        )
        self.brand_badge.pack(side="left")
        self.top_title_lbl = tk.Label(
            self.topbar,
            text="SIP IVR Studio",
            bg=p["chrome_bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 12),
        )
        self.top_title_lbl.pack(side="left")
        self.top_sub_lbl = tk.Label(
            self.topbar,
            text=" ",
            bg=p["chrome_bg"],
            fg=p["fg_muted"],
            font=("Segoe UI", 9),
            padx=8,
        )
        self.top_sub_lbl.pack(side="left")

        self.pill = tk.Frame(self.topbar, bg=p["pill_bg"], padx=12, pady=4)
        self.pill.pack(side="right", padx=16)
        self.status_dot = tk.Label(
            self.pill, text="●", bg=p["pill_bg"], fg="#888888", font=("Segoe UI", 9)
        )
        self.status_dot.pack(side="left", padx=(0, 6))
        self.status_lbl = tk.Label(
            self.pill,
            textvariable=self.status_var,
            bg=p["pill_bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 9),
        )
        self.status_lbl.pack(side="left")
        self.pill_sep = tk.Label(
            self.pill, text="  ·  ", bg=p["pill_bg"], fg=p["fg_muted"]
        )
        self.pill_sep.pack(side="left")
        self.active_lbl = tk.Label(
            self.pill,
            textvariable=self.active_calls_var,
            bg=p["pill_bg"],
            fg=p["fg_muted"],
            font=("Segoe UI", 9),
        )
        self.active_lbl.pack(side="left")

        self.theme_btn = ttk.Button(
            self.topbar,
            textvariable=self.theme_btn_var,
            style="Subtle.TButton",
            command=self.toggle_theme,
        )
        self.theme_btn.pack(side="right", padx=(0, 6))

        self.body = tk.Frame(self, bg=p["bg"])
        self.body.pack(fill="both", expand=True)

        self.nav_rail = tk.Frame(self.body, bg=p["nav_bg"], width=236)
        self.nav_rail.pack(side="left", fill="y")
        self.nav_rail.pack_propagate(False)

        nav_items = [
            ("settings", "⚙", "SIP & SMS Ayarlari"),
            ("campaign", "📞", "Arama & Ses"),
            ("answered", "✅", "Acan Numaralar"),
            ("dtmf", "⌨", "Tusa Basanlar"),
            ("recordings", "🎙", "Ses Kayitlari"),
        ]
        self.nav_widgets = {}
        for key, icon, label in nav_items:
            item = AvaloniaNavItem(
                self.nav_rail, key, icon, label, self._select_nav, p
            )
            item.pack(fill="x", padx=6, pady=2)
            self.nav_widgets[key] = item

        self.content_area = tk.Frame(self.body, bg=p["bg"], padx=26, pady=20)
        self.content_area.pack(side="left", fill="both", expand=True)

        self.page_title_lbl = tk.Label(
            self.content_area,
            text="",
            bg=p["bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 20),
            anchor="w",
        )
        self.page_title_lbl.pack(fill="x", pady=(0, 14))

        self.page_host = tk.Frame(self.content_area, bg=p["bg"])
        self.page_host.pack(fill="both", expand=True)

        self.themed_frames.extend([self.body, self.content_area, self.page_host])

    def _build_pages(self):
        p = self.palette
        self.pages = {k: tk.Frame(self.page_host, bg=p["bg"]) for k in self.nav_widgets}
        self.themed_frames.extend(self.pages.values())
        self._build_settings_page(self.pages["settings"])
        self._build_campaign_page(self.pages["campaign"])
        self._build_answered_page(self.pages["answered"])
        self._build_dtmf_page(self.pages["dtmf"])
        self._build_recordings_page(self.pages["recordings"])

    def _select_nav(self, key: str):
        self.current_page = key
        titles = {
            "settings": "SIP & SMS Ayarlari",
            "campaign": "Arama & Ses Kampanyasi",
            "answered": "Acan Numaralar",
            "dtmf": "Tusa Basanlar & SMS",
            "recordings": "Ses Kayitlari",
        }
        for k, w in self.nav_widgets.items():
            w.set_selected(k == key)
        for p in self.pages.values():
            p.pack_forget()
        self.page_title_lbl.configure(text=titles[key])
        self.pages[key].pack(fill="both", expand=True)

    # ---- Ayarlar sayfasi (WhatsApp dahil) ----
    def _build_settings_page(self, parent):
        p = self.palette
        card = AvaloniaCard(
            parent,
            p,
            "Baglanti, Gonderim Kanali ve Otomatik Mesaj",
            "SIP sunucu bilgileri, SMS/WhatsApp gonderim kanali, mesaj sablonu ve WhatsApp QR baglantisi.",
        )
        card.pack(fill="x")
        self.cards.append(card)

        self.entries = {}
        rows = [
            ("server", "SIP Sunucu", "IP veya domain adresi"),
            ("port", "SIP Port", "Varsayilan 5060"),
            ("username", "Kullanici Adi", "Dahili / SIP kullanici"),
            ("password", "Sifre", "SIP sifresi"),
            ("target_dtmf", "Hedef Tus", "Belirli tus modunda gonderim tetikler (orn. 1)"),
            ("concurrent_limit", "Es Zamanli Limit", "Ayni anda maksimum cagri"),
            ("backend_url", "Backend URL", "Ornek: http://localhost:3000 veya /api dahil"),
            ("sms_webhook_url", "Gonderim Webhook URL", "Ornek: http://localhost:3000/api/sms/send"),
            ("sms_api_token", "Bearer Token", "Opsiyonel API anahtari"),
            ("sms_template", "Mesaj Sablonu", "{phone}, {digit} ve {link} desteklenir"),
            ("sms_link", "Gonderilecek Link", "Sablonundaki {link} yerine yazilir"),
        ]
        grid = tk.Frame(card.body, bg=p["card_bg"])
        grid.pack(fill="x")
        self.themed_frames.append(grid)

        for i, (key, lbl, hint) in enumerate(rows):
            l1 = tk.Label(
                grid,
                text=lbl,
                bg=p["card_bg"],
                fg=p["fg"],
                font=("Segoe UI", 10),
                width=22,
                anchor="w",
            )
            l1.grid(row=i, column=0, pady=5, sticky="w")
            self.themed_labels.append((l1, "fg"))

            ent = tk.Entry(
                grid,
                width=48,
                bg=p["input_bg"],
                fg=p["fg"],
                insertbackground=p["accent"],
                relief="flat",
                highlightthickness=1,
                highlightbackground=p["input_border"],
                show="*" if key == "password" else "",
            )
            ent.grid(row=i, column=1, pady=5, padx=8, sticky="w")
            self.entries[key] = ent
            self.themed_entries.append(ent)

            l2 = tk.Label(
                grid,
                text=hint,
                bg=p["card_bg"],
                fg=p["fg_muted"],
                font=("Segoe UI", 8),
            )
            l2.grid(row=i, column=2, padx=6, sticky="w")
            self.themed_labels.append((l2, "muted"))

        # --- Gonderim Kanali: SMS / WhatsApp ---
        ch_row = tk.Frame(card.body, bg=p["card_bg"])
        ch_row.pack(fill="x", pady=(12, 0))
        self.themed_frames.append(ch_row)
        lbl_ch = tk.Label(
            ch_row,
            text="Gonderim Kanali:",
            bg=p["card_bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 10),
            width=22,
            anchor="w",
        )
        lbl_ch.pack(side="left")
        self.themed_labels.append((lbl_ch, "fg"))

        for text, val in [("SMS", "sms"), ("WhatsApp", "whatsapp")]:
            rb = tk.Radiobutton(
                ch_row,
                text=text,
                variable=self.channel_var,
                value=val,
                bg=p["card_bg"],
                fg=p["fg"],
                selectcolor=p["input_bg"],
                activebackground=p["card_bg"],
                font=("Segoe UI", 9),
            )
            rb.pack(side="left", padx=(0, 18))
            self.themed_radios.append(rb)

        # --- SMS Tetikleme Kurali ---
        sms_mode_row = tk.Frame(card.body, bg=p["card_bg"])
        sms_mode_row.pack(fill="x", pady=(8, 0))
        self.themed_frames.append(sms_mode_row)
        lbl_mode = tk.Label(
            sms_mode_row,
            text="Tetikleme Kurali:",
            bg=p["card_bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 10),
            width=22,
            anchor="w",
        )
        lbl_mode.pack(side="left")
        self.themed_labels.append((lbl_mode, "fg"))

        for text, val in [
            ("Belirli Tusa Basana Gonder", "dtmf"),
            ("Her Acana Gonder", "answered"),
        ]:
            rb = tk.Radiobutton(
                sms_mode_row,
                text=text,
                variable=self.sms_mode_var,
                value=val,
                bg=p["card_bg"],
                fg=p["fg"],
                selectcolor=p["input_bg"],
                activebackground=p["card_bg"],
                font=("Segoe UI", 9),
            )
            rb.pack(side="left", padx=(0, 18))
            self.themed_radios.append(rb)

        # --- WhatsApp kontrol butonlari ---
        wa_row = tk.Frame(card.body, bg=p["card_bg"])
        wa_row.pack(fill="x", pady=(12, 0))
        self.themed_frames.append(wa_row)
        lbl_wa = tk.Label(
            wa_row,
            text="WhatsApp:",
            bg=p["card_bg"],
            fg=p["fg"],
            font=("Segoe UI Semibold", 10),
            width=22,
            anchor="w",
        )
        lbl_wa.pack(side="left")
        self.themed_labels.append((lbl_wa, "fg"))

        ttk.Button(
            wa_row,
            text="QR ile Baglan",
            style="Avalonia.TButton",
            command=self.connect_whatsapp,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            wa_row,
            text="Baglantiyi Kes",
            style="Subtle.TButton",
            command=self.disconnect_whatsapp,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            wa_row,
            text="Durum Yenile",
            style="Subtle.TButton",
            command=self.refresh_whatsapp_status,
        ).pack(side="left")

        # --- Ana butonlar ---
        btns = tk.Frame(card.body, bg=p["card_bg"])
        btns.pack(fill="x", pady=(14, 0))
        self.themed_frames.append(btns)
        ttk.Button(
            btns, text="Kaydet", style="Avalonia.TButton", command=self.save_settings
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            btns, text="SIP Baglan", style="Subtle.TButton", command=self.connect_sip
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            btns,
            text="Baglantiyi Kes",
            style="Subtle.TButton",
            command=self.disconnect_sip,
        ).pack(side="left")

    def _build_campaign_page(self, parent):
        p = self.palette
        top = AvaloniaCard(
            parent,
            p,
            "Ses Dosyasi, Ses Seviyesi ve Arama Modu",
            "MP3/WAV sesini yukleyin, gerekiyorsa kazanci artirin.",
        )
        top.pack(fill="x", pady=(0, 10))
        self.cards.append(top)

        row = tk.Frame(top.body, bg=p["card_bg"])
        row.pack(fill="x")
        self.themed_frames.append(row)
        audio_ent = tk.Entry(
            row,
            textvariable=self.audio_path_var,
            bg=p["input_bg"],
            fg=p["fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=p["input_border"],
        )
        audio_ent.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=5)
        self.themed_entries.append(audio_ent)
        ttk.Button(
            row, text="MP3 / WAV Sec", style="Subtle.TButton", command=self.pick_audio
        ).pack(side="left")

        vol_row = tk.Frame(top.body, bg=p["card_bg"])
        vol_row.pack(fill="x", pady=(10, 0))
        self.themed_frames.append(vol_row)
        vl = tk.Label(
            vol_row,
            text="Ses Yukseligi (Gain):",
            bg=p["card_bg"],
            fg=p["fg"],
            font=("Segoe UI", 9),
        )
        vl.pack(side="left")
        self.themed_labels.append((vl, "fg"))

        scale = ttk.Scale(
            vol_row,
            from_=-12.0,
            to=24.0,
            variable=self.gain_db_var,
            orient="horizontal",
            style="Avalonia.Horizontal.TScale",
            command=self._on_gain_change,
            length=220,
        )
        scale.pack(side="left", padx=8)
        gl = tk.Label(
            vol_row,
            textvariable=self.gain_label_var,
            bg=p["card_bg"],
            fg=p["accent"],
            font=("Segoe UI Semibold", 9),
            width=8,
        )
        gl.pack(side="left")
        self.themed_labels.append((gl, "accent"))

        cb = tk.Checkbutton(
            vol_row,
            text="Otomatik Normalizasyon (Limiter)",
            variable=self.normalize_var,
            command=self._on_gain_change,
            bg=p["card_bg"],
            fg=p["fg"],
            selectcolor=p["input_bg"],
            activebackground=p["card_bg"],
            font=("Segoe UI", 9),
        )
        cb.pack(side="left", padx=(12, 8))
        self.themed_checks.append(cb)
        ttk.Button(
            vol_row,
            text="Sesi +6 dB Artir",
            style="Subtle.TButton",
            command=self.boost_audio_6db,
        ).pack(side="left")

        mode_row = tk.Frame(top.body, bg=p["card_bg"])
        mode_row.pack(fill="x", pady=(10, 0))
        self.themed_frames.append(mode_row)
        for text, val in [("Sirayla Ara", "sequential"), ("Es Zamanli Ara", "concurrent")]:
            rb = tk.Radiobutton(
                mode_row,
                text=text,
                variable=self.mode_var,
                value=val,
                bg=p["card_bg"],
                fg=p["fg"],
                selectcolor=p["input_bg"],
                activebackground=p["card_bg"],
                font=("Segoe UI", 9),
            )
            rb.pack(side="left", padx=(0, 18))
            self.themed_radios.append(rb)

        mid = AvaloniaCard(
            parent, p, "Numara Listesi", "Her satira bir numara girin veya TXT/CSV yukleyin."
        )
        mid.pack(fill="both", expand=True, pady=(0, 10))
        self.cards.append(mid)

        bar = tk.Frame(mid.body, bg=p["card_bg"])
        bar.pack(fill="x", pady=(0, 8))
        self.themed_frames.append(bar)
        ttk.Button(
            bar,
            text="TXT / CSV Yukle",
            style="Subtle.TButton",
            command=self.load_numbers_file,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            bar,
            text="Aramayi Baslat",
            style="Avalonia.TButton",
            command=self.start_campaign,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            bar, text="Durdur", style="Subtle.TButton", command=self.stop_campaign
        ).pack(side="left")

        self.numbers_text = tk.Text(
            mid.body,
            height=6,
            bg=p["input_bg"],
            fg=p["fg"],
            insertbackground=p["accent"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=p["input_border"],
        )
        self.numbers_text.pack(fill="both", expand=True)

        log_card = AvaloniaCard(parent, p, "Canli Olay Gunlugu")
        log_card.pack(fill="both", expand=True)
        self.cards.append(log_card)
        self.log_text = tk.Text(
            log_card.body,
            height=5,
            bg=p["log_bg"],
            fg=p["log_fg"],
            relief="flat",
            state="disabled",
            font=("Consolas", 9),
        )
        self.log_text.pack(fill="both", expand=True)

    def _build_answered_page(self, parent):
        self._table_card(
            parent,
            "answered_calls",
            ("id", "phone", "direction", "audio", "time", "call_id"),
            ("ID", "Numara", "Yon", "Ses", "Zaman", "Call-ID"),
            "answered_tree",
            self.answered_tree_export,
        )

    def _build_dtmf_page(self, parent):
        self._table_card(
            parent,
            "dtmf_presses",
            ("id", "phone", "direction", "digit", "sms", "time"),
            ("ID", "Numara", "Yon", "Tus/Tetik", "Gonderim Durumu", "Zaman"),
            "dtmf_tree",
            self.dtmf_tree_export,
        )

    def _build_recordings_page(self, parent):
        p = self.palette
        card = AvaloniaCard(
            parent,
            p,
            "Cagri Kayitlari",
            "Konusmalar otomatik kaydedilir ve MP3'e cevrilir.",
        )
        card.pack(fill="both", expand=True)
        self.cards.append(card)

        bar = tk.Frame(card.body, bg=p["card_bg"])
        bar.pack(fill="x", pady=(0, 10))
        self.themed_frames.append(bar)
        ttk.Button(
            bar,
            text="Secili Kaydi Dinle",
            style="Avalonia.TButton",
            command=self.play_selected_recording,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            bar,
            text="Klasoru Ac",
            style="Subtle.TButton",
            command=self.open_recordings_dir,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            bar, text="Yenile", style="Subtle.TButton", command=self.refresh_tables
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            bar,
            text="Temizle",
            style="Subtle.TButton",
            command=lambda: self._clear("call_recordings"),
        ).pack(side="left")

        tree = ttk.Treeview(
            card.body,
            columns=("id", "phone", "direction", "format", "created_at", "file_path"),
            show="headings",
            style="Avalonia.Treeview",
        )
        for c, h in zip(
            ("id", "phone", "direction", "format", "created_at", "file_path"),
            ("ID", "Numara", "Yon", "Format", "Tarih", "Dosya Yolu"),
        ):
            tree.heading(c, text=h)
            tree.column(c, width=150)
        tree.pack(fill="both", expand=True)
        self.rec_tree = tree

    def _table_card(self, parent, table, cols, headings, attr_name, export_fn):
        p = self.palette
        card = AvaloniaCard(parent, p)
        card.pack(fill="both", expand=True)
        self.cards.append(card)
        bar = tk.Frame(card.body, bg=p["card_bg"])
        bar.pack(fill="x", pady=(0, 10))
        self.themed_frames.append(bar)
        ttk.Button(
            bar, text="Yenile", style="Subtle.TButton", command=self.refresh_tables
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            bar, text="CSV Aktar", style="Avalonia.TButton", command=export_fn
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            bar,
            text="Temizle",
            style="Subtle.TButton",
            command=lambda t=table: self._clear(t),
        ).pack(side="left")
        tree = ttk.Treeview(
            card.body, columns=cols, show="headings", style="Avalonia.Treeview"
        )
        for c, h in zip(cols, headings):
            tree.heading(c, text=h)
            tree.column(c, width=150)
        tree.pack(fill="both", expand=True)
        setattr(self, attr_name, tree)

    def apply_theme(self, theme_name: str, persist: bool = True):
        if theme_name not in THEMES:
            return
        self.theme_name = theme_name
        p = THEMES[theme_name]
        self.palette = p
        self._update_theme_btn_label()
        self._setup_styles()

        self.configure(bg=p["bg"])
        self.topbar.configure(bg=p["chrome_bg"])
        self.brand_badge.configure(bg=p["chrome_bg"], fg=p["accent"])
        self.top_title_lbl.configure(bg=p["chrome_bg"], fg=p["fg"])
        self.top_sub_lbl.configure(bg=p["chrome_bg"], fg=p["fg_muted"])
        self.pill.configure(bg=p["pill_bg"])
        self.status_dot.configure(bg=p["pill_bg"])
        self.status_lbl.configure(bg=p["pill_bg"], fg=p["fg"])
        self.pill_sep.configure(bg=p["pill_bg"], fg=p["fg_muted"])
        self.active_lbl.configure(bg=p["pill_bg"], fg=p["fg_muted"])
        self.nav_rail.configure(bg=p["nav_bg"])
        self.page_title_lbl.configure(bg=p["bg"], fg=p["fg"])

        for w in self.nav_widgets.values():
            w.apply_theme(p)
        for card in self.cards:
            card.apply_theme(p)
        for fr in self.themed_frames:
            bg = p["card_bg"] if fr.master in (c.body for c in self.cards) else p["bg"]
            fr.configure(bg=bg)
        for lbl, role in self.themed_labels:
            fg = (
                p["fg_muted"]
                if role == "muted"
                else p["accent"]
                if role == "accent"
                else p["fg"]
            )
            lbl.configure(bg=p["card_bg"], fg=fg)
        for ent in self.themed_entries:
            ent.configure(
                bg=p["input_bg"],
                fg=p["fg"],
                insertbackground=p["accent"],
                highlightbackground=p["input_border"],
            )
        for rb in self.themed_radios:
            rb.configure(
                bg=p["card_bg"],
                fg=p["fg"],
                selectcolor=p["input_bg"],
                activebackground=p["card_bg"],
            )
        for cb in self.themed_checks:
            cb.configure(
                bg=p["card_bg"],
                fg=p["fg"],
                selectcolor=p["input_bg"],
                activebackground=p["card_bg"],
            )

        self.numbers_text.configure(
            bg=p["input_bg"],
            fg=p["fg"],
            insertbackground=p["accent"],
            highlightbackground=p["input_border"],
        )
        self.log_text.configure(bg=p["log_bg"], fg=p["log_fg"])

        if persist:
            self.db.save_theme(theme_name)
            self.show_toast(
                "Tema Değişti",
                f"{'Light' if theme_name == 'light' else 'Dark'} mod aktif edildi.",
                "info",
            )

    def toggle_theme(self):
        self.apply_theme("light" if self.theme_name == "dark" else "dark", persist=True)

    def _on_gain_change(self, _val=None):
        gain = round(float(self.gain_db_var.get()), 1)
        norm = bool(self.normalize_var.get())
        self.gain_db_var.set(gain)
        self._update_gain_label()
        self.engine.gain_db = gain
        self.engine.normalize_audio = norm
        self.engine.rebuild_ulaw_audio()
        self.db.save_audio_settings(gain, norm)

    def boost_audio_6db(self):
        self.gain_db_var.set(min(24.0, round(self.gain_db_var.get() + 6.0, 1)))
        self._on_gain_change()
        self.log_msg(f"Ses kazanci guncellendi: {self.gain_label_var.get()}")
        self.show_toast("Ses Kazancı", f"Seviye: {self.gain_label_var.get()}", "info")

    def _clear(self, table):
        if not self.show_confirm(
            "Kayıtları Temizle",
            "Seçili tablodaki tüm kayıtlar silinecek. Emin misiniz?",
            "warning",
        ):
            return
        self.db.clear_table(table)
        self.refresh_tables()
        self.show_toast("Temizlendi", "Tablo kayıtları silindi.", "success")

    def _load_settings_to_form(self):
        s = self.db.get_settings()
        for k, ent in self.entries.items():
            ent.delete(0, tk.END)
            ent.insert(0, str(s.get(k, "")))
        self.sms_mode_var.set(
            s.get("sms_trigger_mode")
            if s.get("sms_trigger_mode") in ("dtmf", "answered")
            else "dtmf"
        )
        self.channel_var.set(
            s.get("send_channel")
            if s.get("send_channel") in ("sms", "whatsapp")
            else "sms"
        )

    def save_settings(self):
        data = {k: e.get().strip() for k, e in self.entries.items()}
        data["sms_trigger_mode"] = self.sms_mode_var.get()
        data["send_channel"] = self.channel_var.get()
        data["ui_theme"] = self.theme_name
        data["audio_gain_db"] = self.gain_db_var.get()
        data["audio_normalize"] = 1 if self.normalize_var.get() else 0
        self.db.save_settings(data)
        self.show_alert(
            "Kaydedildi",
            "SIP, SMS ve WhatsApp ayarları başarıyla kaydedildi.",
            "success",
        )

    # ---- SIP baglanti ----
    def connect_sip(self):
        self.save_settings()
        try:
            self.engine.start_listener()
            self.show_toast("SIP Bağlantısı", "REGISTER isteği gönderildi.", "info")
        except Exception as exc:
            self.show_alert("Bağlantı Hatası", str(exc), "error")

    def disconnect_sip(self):
        self.engine.stop_listener()
        self.log_msg("SIP baglantisi kapatildi.")
        self.show_toast("SIP Bağlantısı", "Bağlantı kapatıldı.", "warning")

    # ---- WhatsApp yardimcilari ----
    def _get_backend_base(self) -> str:
        base = (self.entries.get("backend_url").get() or "").strip().rstrip("/")
        if base:
            return base
        wh = (self.entries.get("sms_webhook_url").get() or "").strip().rstrip("/")
        if wh:
            for suffix in ("/api/sms/send", "/sms/send", "/api/sms", "/sms"):
                if wh.endswith(suffix):
                    return wh[: -len(suffix)]
        return ""

    def _wa_auth_headers(self) -> dict:
        token = (self.entries.get("sms_api_token").get() or "").strip()
        h = {
            "Accept": "application/json, text/plain, */*",
            "User-Agent": "PostmanRuntime/7.42.0",
        }
        if token:
            h["Authorization"] = f"Bearer {token}"
        return h

    def _wa_url(self, path: str) -> str:
        base = self._get_backend_base().rstrip("/")
        clean_path = path if path.startswith("/") else f"/{path}"
        if base.endswith("/api") and clean_path.startswith("/api/"):
            clean_path = clean_path[4:]
        return f"{base}{clean_path}"

    def _wa_request(self, path: str, method: str = "GET", timeout: int = 10):
        base = self._get_backend_base()
        if not base:
            raise RuntimeError(
                "Backend URL ayarli degil. Ayarlar sayfasinda 'Backend URL' alanini doldurun "
                "(orn. http://localhost:3000 veya http://localhost:3000/api)."
            )
        headers = self._wa_auth_headers()
        data = b"" if method == "POST" else None
        last_err: Exception | None = None

        candidates = [path]
        if path.startswith("/whatsapp/") and not base.endswith("/api"):
            candidates.append("/api" + path)

        for cand in candidates:
            url = self._wa_url(cand)
            print(f"WA request: {method} {url}")
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    print(f"WA response: {raw[:200]}{'...' if len(raw) > 200 else ''}")
                    return json.loads(raw)
            except urllib.error.HTTPError as exc:
                print(f"WA HTTPError: {exc.code} {exc.reason} {exc.read().decode('utf-8', errors='ignore')[:2000]}")
                last_err = exc
                if exc.code == 404 and cand != candidates[-1]:
                    continue
                raise
            except Exception as exc:
                print(f"WA request error: {exc}")
                last_err = exc
                raise

        if last_err:
            raise last_err
        raise RuntimeError("WhatsApp istegi basarisiz.")

    def refresh_whatsapp_status(self):
        try:
            st = self._wa_request("/whatsapp/status")
        except urllib.error.HTTPError as exc:
            self.show_alert("WhatsApp Durum Hatasi", f"HTTP {exc.code}", "error")
            return
        except Exception as exc:
            self.show_alert("WhatsApp Durum Hatasi", str(exc), "error")
            return
        status = st.get("status", "?")
        phone = st.get("phone") or "-"
        mapping = {
            "connected": ("Bağlı", "success"),
            "qr": ("QR Bekliyor", "warning"),
            "connecting": ("Bağlanıyor", "info"),
            "disconnected": ("Bağlı Değil", "error"),
        }
        title, kind = mapping.get(status, (status, "info"))
        self.show_toast("WhatsApp", f"Durum: {title}  |  Telefon: {phone}", kind)

    def connect_whatsapp(self):
        base = self._get_backend_base()
        if not base:
            self.show_alert(
                "Ayarlar Eksik",
                "Önce 'Backend URL' alanını doldurun (örn. https://api.domain.com).",
                "warning",
            )
            return

        def do_start():
            try:
                self._wa_request("/whatsapp/start", method="POST", timeout=12)
            except urllib.error.HTTPError as exc:
                code = exc.code
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="ignore")[:200]
                except Exception:
                    pass
                self.after(
                    0,
                    lambda c=code, b=body: self.show_alert(
                        "WhatsApp Başlatma Hatası",
                        f"HTTP {c}\n{b}",
                        "error",
                    ),
                )
                return
            except Exception as exc:
                msg = str(exc)
                self.after(0, lambda m=msg: self.log_msg(f"WA start hatasi: {m}"))
                return
            self.after(0, self._open_whatsapp_qr_window)

        threading.Thread(target=do_start, daemon=True).start()
        self.show_toast("WhatsApp", "Bağlantı isteği gönderiliyor...", "info")

    def _open_whatsapp_qr_window(self):
        base = self._get_backend_base()
        if not base:
            self.show_alert("Ayarlar Eksik", "Backend URL gerekli.", "warning")
            return

        win = tk.Toplevel(self)
        win.title("WhatsApp QR Kod")
        win.geometry("460x590")
        win.configure(bg=self.palette["card_bg"])
        win.transient(self)
        win.grab_set()

        tk.Label(
            win,
            text="WhatsApp → Bağlı Cihazlar → Cihaz Bağla",
            bg=self.palette["card_bg"],
            fg=self.palette["fg"],
            font=("Segoe UI Semibold", 12),
        ).pack(pady=(18, 6))

        status_lbl = tk.Label(
            win,
            text="QR hazırlanıyor...",
            bg=self.palette["card_bg"],
            fg=self.palette["fg_muted"],
            font=("Segoe UI", 9),
            wraplength=420,
            justify="center",
        )
        status_lbl.pack(pady=(0, 10), padx=20)

        qr_holder = tk.Frame(win, bg=self.palette["card_bg"])
        qr_holder.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        state = {"running": True, "photo": None, "last_qr": None, "after_id": None}

        def fetch_and_apply(data: dict):
            if not state["running"] or not win.winfo_exists():
                return
            st = data.get("status")
            if st == "connected":
                status_lbl.configure(
                    text=f"✓ Bağlandı: {data.get('phone', '')}",
                    fg=self.palette["success"],
                )
                for w in qr_holder.winfo_children():
                    w.destroy()
                self.show_toast(
                    "WhatsApp",
                    f"Bağlantı aktif: {data.get('phone', '')}",
                    "success",
                )
                state["after_id"] = win.after(1500, lambda: close(True))
                return

            raw_qr = data.get("qr")
            if st == "qr" and raw_qr:
                if raw_qr != state["last_qr"]:
                    state["last_qr"] = raw_qr
                    for w in qr_holder.winfo_children():
                        w.destroy()
                    self._render_qr_into(qr_holder, raw_qr, state)
                status_lbl.configure(
                    text="QR kodu telefonunuzdan okutun (WhatsApp → Bağlı Cihazlar → Cihaz Bağla)",
                    fg=self.palette["fg_muted"],
                )
            else:
                msg = data.get("message") or f"Durum: {st}"
                status_lbl.configure(text=msg, fg=self.palette["fg_muted"])

        def poll():
            if not state["running"] or not win.winfo_exists():
                return

            def worker():
                try:
                    data = self._wa_request("/whatsapp/status", method="GET", timeout=8)
                    err = None
                except Exception as exc:
                    data = None
                    err = str(exc)
                if not state["running"]:
                    return
                if err is not None:
                    self.after(
                        0,
                        lambda m=err: (
                            win.winfo_exists()
                            and status_lbl.configure(
                                text=f"Sunucu hatası: {m}",
                                fg=self.palette["danger"],
                            )
                        ),
                    )
                elif data is not None:
                    self.after(0, lambda d=data: fetch_and_apply(d))

            threading.Thread(target=worker, daemon=True).start()
            if state["running"] and win.winfo_exists():
                state["after_id"] = win.after(3000, poll)

        def close(ok=False):
            state["running"] = False
            if state["after_id"] is not None:
                try:
                    win.after_cancel(state["after_id"])
                except Exception:
                    pass
                state["after_id"] = None
            try:
                win.grab_release()
                win.destroy()
            except Exception:
                pass
            if not ok:
                self.log_msg("WhatsApp QR penceresi kapatildi.")

        win.protocol("WM_DELETE_WINDOW", lambda: close(False))
        win.bind("<Escape>", lambda _e: close(False))
        poll()

    def _render_qr_into(self, holder: tk.Frame, raw_qr: str, state: dict):
        try:
            import qrcode
            from PIL import Image
        except ImportError as ie:
            txt = tk.Text(
                holder,
                height=12,
                wrap="word",
                bg=self.palette["input_bg"],
                fg=self.palette["fg"],
                relief="flat",
                font=("Consolas", 8),
            )
            txt.pack(fill="both", expand=True, padx=8, pady=8)
            txt.insert(
                "1.0",
                f'Kütüphane eksik: {ie}\nKurulum: pip install "qrcode[pil]"\n\nHam QR Verisi:\n{raw_qr}',
            )
            txt.configure(state="disabled")
            return

        try:
            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=4,
                border=2,
            )
            qr.add_data(raw_qr)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
            if img.width != 380 or img.height != 380:
                img = img.resize((380, 380), Image.NEAREST)

            tmp = os.path.join(
                tempfile.gettempdir(), f"wa_qr_{int(time.time() * 1000)}.png"
            )
            img.save(tmp)
            photo = tk.PhotoImage(file=tmp)
            state["photo"] = photo
            lbl = tk.Label(holder, image=photo, bg=self.palette["card_bg"])
            lbl.image = photo
            lbl.pack(expand=True)
            try:
                os.remove(tmp)
            except Exception:
                pass
        except Exception as exc:
            tk.Label(
                holder,
                text=f"QR çizim hatası:\n{type(exc).__name__}: {exc}",
                bg=self.palette["card_bg"],
                fg=self.palette["danger"],
                font=("Segoe UI", 9),
                wraplength=390,
                justify="left",
            ).pack(padx=20, pady=10)

    def disconnect_whatsapp(self):
        try:
            self._wa_request("/whatsapp/logout", method="POST", timeout=10)
            self.show_toast("WhatsApp", "Oturum kapatıldı.", "warning")
        except Exception as exc:
            self.show_alert("WhatsApp", str(exc), "error")

    # ---- Ses ----
    def pick_audio(self):
        path = filedialog.askopenfilename(
            filetypes=[("Ses Dosyalari", "*.mp3 *.wav"), ("Tum Dosyalar", "*.*")]
        )
        if not path:
            return
        try:
            pcm_8k = load_audio_pcm16_8k(path)
            self.engine.set_audio_source(
                pcm_8k,
                gain_db=self.gain_db_var.get(),
                normalize=self.normalize_var.get(),
            )
            self.audio_path_var.set(path)
            self.log_msg(
                f"Ses yuklendi ve islendi ({self.gain_label_var.get()}): {os.path.basename(path)}"
            )
            self.show_toast("Ses Hazır", os.path.basename(path), "success")
        except Exception as exc:
            self.show_alert("Ses Hatası", str(exc), "error")

    def load_numbers_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("Metin/CSV", "*.txt *.csv"), ("Tum Dosyalar", "*.*")]
        )
        if not path:
            return
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            nums = [line.strip().split(",")[0].strip() for line in f if line.strip()]
        self.numbers_text.delete("1.0", tk.END)
        self.numbers_text.insert("1.0", "\n".join(nums))
        self.show_toast("Liste Yüklendi", f"{len(nums)} numara eklendi.", "success")

    def start_campaign(self):
        nums = [
            re.sub(r"[^\d+]", "", line)
            for line in self.numbers_text.get("1.0", tk.END).splitlines()
            if line.strip()
        ]
        nums = [n for n in nums if n]
        if not nums:
            self.show_alert(
                "Eksik Numara",
                "Kampanya başlatmak için en az bir numara girin.",
                "warning",
            )
            return
        if not self.engine.running:
            try:
                self.engine.start_listener()
            except Exception as exc:
                self.show_alert("SIP Hatası", str(exc), "error")
                return
        threading.Thread(
            target=self.engine.run_campaign,
            args=(nums, self.mode_var.get()),
            daemon=True,
        ).start()
        self.show_toast(
            "Kampanya Başladı", f"{len(nums)} numara sıraya alındı.", "info"
        )

    def stop_campaign(self):
        self.engine.stop_campaign.set()
        self.show_toast(
            "Durduruldu", "Kampanya durdurma sinyali gönderildi.", "warning"
        )

    def play_selected_recording(self):
        sel = self.rec_tree.selection()
        if not sel:
            self.show_alert("Seçim Yok", "Lütfen listeden bir ses kaydı seçin.", "warning")
            return
        path = self.rec_tree.item(sel[0], "values")[5]
        if os.path.exists(path):
            if os.name == "nt":
                os.startfile(path)  # type: ignore
            else:
                subprocess.Popen(["xdg-open", path])
        else:
            self.show_alert("Dosya Bulunamadı", path, "error")

    def open_recordings_dir(self):
        os.makedirs(REC_DIR, exist_ok=True)
        if os.name == "nt":
            os.startfile(os.path.abspath(REC_DIR))  # type: ignore

    def set_status_bar(self, text: str, active_count: int):
        self.ui_queue.put(("status", (text, active_count)))

    def log_msg(self, msg: str):
        self.ui_queue.put(("log", f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"))

    def request_refresh(self):
        self.ui_queue.put(("refresh", None))

    def _process_ui_queue(self):
        while not self.ui_queue.empty():
            kind, payload = self.ui_queue.get_nowait()
            if kind == "log":
                self.log_text.configure(state="normal")
                self.log_text.insert(tk.END, payload + "\n")
                self.log_text.see(tk.END)
                self.log_text.configure(state="disabled")
            elif kind == "refresh":
                self.refresh_tables()
            elif kind == "status":
                text, cnt = payload
                self.status_var.set(text)
                self.active_calls_var.set(f"{cnt} aktif cagri")
                dot_color = (
                    self.palette["success"]
                    if "Kayitli" in text
                    else self.palette["accent"]
                    if "Aktif" in text
                    else "#888888"
                )
                self.status_dot.configure(fg=dot_color)
        self.after(200, self._process_ui_queue)

    def refresh_tables(self):
        for tree in (self.answered_tree, self.dtmf_tree, self.rec_tree):
            for i in tree.get_children():
                tree.delete(i)
        for r in self.db.list_answered_calls():
            self.answered_tree.insert(
                "",
                tk.END,
                values=(
                    r["id"],
                    r["phone_number"],
                    r["direction"],
                    "Evet" if r["audio_played"] else "Hayir",
                    r["answered_at"],
                    r["call_id"],
                ),
            )
        for r in self.db.list_dtmf_presses():
            self.dtmf_tree.insert(
                "",
                tk.END,
                values=(
                    r["id"],
                    r["phone_number"],
                    r["direction"],
                    r["dtmf_digit"],
                    r["sms_status"],
                    r["pressed_at"],
                ),
            )
        for r in self.db.list_recordings():
            self.rec_tree.insert(
                "",
                tk.END,
                values=(
                    r["id"],
                    r["phone_number"],
                    r["direction"],
                    r["format"],
                    r["created_at"],
                    r["file_path"],
                ),
            )

    def answered_tree_export(self):
        self._export_rows(self.db.list_answered_calls())

    def dtmf_tree_export(self):
        self._export_rows(self.db.list_dtmf_presses())

    def _export_rows(self, rows):
        if not rows:
            self.show_alert("Veri Yok", "Dışa aktarılacak kayıt bulunamadı.", "info")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")]
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        self.show_toast("CSV Aktarıldı", os.path.basename(path), "success")

    def on_close(self):
        self.engine.stop_listener()
        self.destroy()


if __name__ == "__main__":
    app = AvaloniaApp()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    app.mainloop()
