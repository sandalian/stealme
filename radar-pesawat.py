#!/usr/bin/env python3
"""
Yogyakarta Flight Radar (readsb JSON viewer)
Zero-dependency Python 3 web server using only the standard library.
"""

import json
import math
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# Yogyakarta center (Tugu / City Center)
YOGYA_LAT = -7.7829
YOGYA_LON = 110.3671
DEFAULT_RADIUS_KM = 100.0

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
JSON_DIR = os.path.join(BASE_DIR, "json")
HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8080"))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two lat/lon points."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate initial bearing in degrees from point 1 to point 2."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    x = math.sin(dlambda) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def read_json_safe(filename: str) -> dict:
    """Read a JSON file from JSON_DIR safely, returning {} on transient errors."""
    path = os.path.join(JSON_DIR, filename)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def get_yogya_aircraft(radius_km: float = DEFAULT_RADIUS_KM) -> dict:
    """Load readsb aircraft.json and filter to aircraft within radius_km of Yogyakarta."""
    data = read_json_safe("aircraft.json")
    status = read_json_safe("status.json")

    raw_aircraft = data.get("aircraft", [])
    filtered = []

    for ac in raw_aircraft:
        lat = ac.get("lat")
        lon = ac.get("lon")
        if lat is None or lon is None:
            continue

        dist = haversine_km(YOGYA_LAT, YOGYA_LON, lat, lon)
        if dist <= radius_km:
            ac_copy = dict(ac)
            ac_copy["dist_km"] = round(dist, 2)
            ac_copy["bearing_deg"] = round(bearing_deg(YOGYA_LAT, YOGYA_LON, lat, lon), 1)
            if "flight" in ac_copy and isinstance(ac_copy["flight"], str):
                ac_copy["flight"] = ac_copy["flight"].strip()
            filtered.append(ac_copy)

    filtered.sort(key=lambda x: x["dist_km"])

    return {
        "now": data.get("now"),
        "messages": data.get("messages", 0),
        "center": {"lat": YOGYA_LAT, "lon": YOGYA_LON, "name": "Yogyakarta"},
        "radius_km": radius_km,
        "total_seen": len(raw_aircraft),
        "aircraft": filtered,
        "status": {
            "uptime": status.get("uptime"),
            "aircraft_with_pos": status.get("aircraft_with_pos", 0),
            "aircraft_without_pos": status.get("aircraft_without_pos", 0),
        },
    }


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Yogyakarta Flight Radar</title>
  <style>
    :root {
      --bg: #0b1117;
      --panel: #111922;
      --border: #1e2d3d;
      --text: #e2e8f0;
      --muted: #7b8fa3;
      --accent: #38bdf8;
      --green: #22c55e;
      --amber: #f59e0b;
      --red: #ef4444;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace;
      background: var(--bg);
      color: var(--text);
      height: 100vh;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 10px 18px;
      background: var(--panel);
      border-bottom: 1px solid var(--border);
      font-size: 13px;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 600;
      font-size: 15px;
      letter-spacing: 0.4px;
    }
    .dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: var(--green);
      box-shadow: 0 0 8px var(--green);
    }
    .dot.err { background: var(--red); box-shadow: 0 0 8px var(--red); }
    .stats {
      display: flex;
      gap: 18px;
      color: var(--muted);
      align-items: center;
    }
    .stats span strong { color: var(--text); }
    select {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 4px;
      padding: 3px 8px;
      font-size: 12px;
    }
    main {
      flex: 1;
      display: grid;
      grid-template-columns: 1fr 340px;
      min-height: 0;
    }
    .radar-wrap {
      position: relative;
      display: flex;
      align-items: center;
      justify-content: center;
      background: radial-gradient(circle at center, #0f1b26 0%, #090e14 75%);
      overflow: hidden;
    }
    canvas {
      display: block;
      width: 100%;
      height: 100%;
    }
    .sidebar {
      background: var(--panel);
      border-left: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      min-height: 0;
    }
    .sidebar-header {
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.8px;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
    }
    .ac-list {
      flex: 1;
      overflow-y: auto;
    }
    .ac-item {
      padding: 10px 14px;
      border-bottom: 1px solid var(--border);
      cursor: pointer;
      transition: background 0.15s;
      font-size: 12px;
    }
    .ac-item:hover, .ac-item.selected {
      background: #172330;
    }
    .ac-top {
      display: flex;
      justify-content: space-between;
      font-weight: 600;
      margin-bottom: 4px;
    }
    .ac-callsign { color: var(--accent); font-size: 13px; }
    .ac-meta {
      display: flex;
      justify-content: space-between;
      color: var(--muted);
      font-size: 11px;
    }
    .empty {
      padding: 28px 16px;
      text-align: center;
      color: var(--muted);
      font-size: 13px;
      line-height: 1.5;
    }
    .detail-box {
      border-top: 1px solid var(--border);
      padding: 12px 14px;
      background: #0d141c;
      font-size: 12px;
      display: none;
    }
    .detail-box.visible { display: block; }
    .detail-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px 12px;
      margin-top: 8px;
    }
    .detail-grid div span { color: var(--muted); display: block; font-size: 10px; }
    @media (max-width: 820px) {
      main { grid-template-columns: 1fr; grid-template-rows: 1fr 240px; }
      .sidebar { border-left: none; border-top: 1px solid var(--border); }
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <div id="statusDot" class="dot"></div>
      <span>Yogyakarta Flight Radar</span>
    </div>
    <div class="stats">
      <span>Radius:
        <select id="radiusSelect">
          <option value="50">50 km</option>
          <option value="100" selected>100 km</option>
          <option value="150">150 km</option>
          <option value="250">250 km</option>
        </select>
      </span>
      <span>Aircraft: <strong id="acCount">0</strong></span>
      <span>Messages: <strong id="msgCount">0</strong></span>
      <span id="lastUpdate">--:--:--</span>
    </div>
  </header>

  <main>
    <div class="radar-wrap">
      <canvas id="radarCanvas"></canvas>
    </div>
    <aside class="sidebar">
      <div class="sidebar-header">
        <span>Tracked Flights (Jogja)</span>
        <span id="totalSeen">0 total</span>
      </div>
      <div id="acList" class="ac-list">
        <div class="empty">Waiting for aircraft in Yogyakarta area...</div>
      </div>
      <div id="detailBox" class="detail-box">
        <strong id="detTitle" style="color: var(--accent)">-</strong>
        <div class="detail-grid" id="detGrid"></div>
      </div>
    </aside>
  </main>

  <script>
    const CENTER = { lat: -7.7829, lon: 110.3671, name: "YOGYA" };
    const LANDMARKS = [
      { name: "JOG (Adisutjipto)", lat: -7.7881, lon: 110.4317, color: "#f59e0b" },
      { name: "YIA (Kulon Progo)", lat: -7.9050, lon: 110.0540, color: "#f59e0b" },
      { name: "Merapi", lat: -7.5407, lon: 110.4457, color: "#ef4444" }
    ];

    const canvas = document.getElementById("radarCanvas");
    const ctx = canvas.getContext("2d");
    const radiusSelect = document.getElementById("radiusSelect");
    let currentData = { aircraft: [], radius_km: 100 };
    let selectedHex = null;
    let trails = {}; // hex -> [{lat, lon}]
    let sweepAngle = 0; // degrees 0..360
    let lastFrameTime = performance.now();
    let pingTimes = {}; // hex -> timestamp (ms) when last swept by radar
    const tileCache = {}; // "z/x/y" -> Image

    function lon2tileX(lon, z) {
      return ((lon + 180) / 360) * Math.pow(2, z);
    }
    function lat2tileY(lat, z) {
      const rad = lat * Math.PI / 180;
      return ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * Math.pow(2, z);
    }
    function getTileImage(z, x, y) {
      const n = Math.pow(2, z);
      const wx = ((x % n) + n) % n;
      if (y < 0 || y >= n) return null;
      const key = `${z}/${wx}/${y}`;
      if (!tileCache[key]) {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.src = `https://tile.openstreetmap.org/${z}/${wx}/${y}.png`;
        tileCache[key] = img;
      }
      return tileCache[key];
    }

    function resizeCanvas() {
      const rect = canvas.parentElement.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = rect.width * dpr;
      canvas.height = rect.height * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      drawRadar();
    }
    window.addEventListener("resize", resizeCanvas);

    function latLonToXY(lat, lon, cx, cy, maxR, radiusKm) {
      const kmPerDegLat = 111.32;
      const kmPerDegLon = 111.32 * Math.cos(CENTER.lat * Math.PI / 180);
      const dxKm = (lon - CENTER.lon) * kmPerDegLon;
      const dyKm = (lat - CENTER.lat) * kmPerDegLat;
      const scale = maxR / radiusKm;
      return {
        x: cx + dxKm * scale,
        y: cy - dyKm * scale
      };
    }

    function drawRadar() {
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      ctx.clearRect(0, 0, w, h);

      const cx = w / 2;
      const cy = h / 2;
      const maxR = Math.min(w, h) * 0.44;
      const radiusKm = Number(radiusSelect.value);

      // Draw OpenStreetMap tiles clipped to radar circle
      const kmPerPx = radiusKm / maxR;
      const metersPerPx = kmPerPx * 1000;
      const cosLat = Math.cos(CENTER.lat * Math.PI / 180);
      const z = Math.max(7, Math.min(13, Math.round(Math.log2((156543.03392 * cosLat) / metersPerPx))));
      const tileSize = 256;
      const earthCircumferenceKm = 40075.016686 * cosLat;
      const worldPx = Math.pow(2, z) * tileSize;
      const pxPerKm = worldPx / earthCircumferenceKm;
      const tileScale = (1 / pxPerKm) / kmPerPx; // scale factor from OSM px to canvas px
      const drawTileSize = tileSize * tileScale;

      const centerTileX = lon2tileX(CENTER.lon, z);
      const centerTileY = lat2tileY(CENTER.lat, z);
      const tilesNeeded = Math.ceil(maxR / drawTileSize) + 1;

      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, maxR, 0, Math.PI * 2);
      ctx.clip();
      ctx.filter = "invert(90%) hue-rotate(180deg) brightness(65%) contrast(105%) saturate(60%)";

      const baseTx = Math.floor(centerTileX);
      const baseTy = Math.floor(centerTileY);
      const offsetX = (centerTileX - baseTx) * drawTileSize;
      const offsetY = (centerTileY - baseTy) * drawTileSize;

      for (let dx = -tilesNeeded; dx <= tilesNeeded; dx++) {
        for (let dy = -tilesNeeded; dy <= tilesNeeded; dy++) {
          const tx = baseTx + dx;
          const ty = baseTy + dy;
          const img = getTileImage(z, tx, ty);
          if (img && img.complete && img.naturalWidth > 0) {
            const px = cx - offsetX + dx * drawTileSize;
            const py = cy - offsetY + dy * drawTileSize;
            ctx.drawImage(img, px, py, drawTileSize + 0.5, drawTileSize + 0.5);
          }
        }
      }
      ctx.restore();

      // Range rings
      const rings = 4;
      ctx.strokeStyle = "rgba(56, 189, 248, 0.16)";
      ctx.fillStyle = "rgba(123, 143, 163, 0.7)";
      ctx.font = "11px monospace";
      ctx.lineWidth = 1;

      for (let i = 1; i <= rings; i++) {
        const r = (maxR / rings) * i;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.stroke();
        const km = Math.round((radiusKm / rings) * i);
        ctx.fillText(km + " km", cx + 4, cy - r + 12);
      }

      // Crosshairs
      ctx.strokeStyle = "rgba(56, 189, 248, 0.12)";
      ctx.beginPath();
      ctx.moveTo(cx - maxR, cy); ctx.lineTo(cx + maxR, cy);
      ctx.moveTo(cx, cy - maxR); ctx.lineTo(cx, cy + maxR);
      ctx.stroke();

      // Animated rotating radar sweep
      const sweepRad = (sweepAngle - 90) * Math.PI / 180;
      const trailArc = Math.PI / 4; // 45-degree trailing glow
      const steps = 18;
      for (let i = 0; i < steps; i++) {
        const a0 = sweepRad - (trailArc * (i + 1)) / steps;
        const a1 = sweepRad - (trailArc * i) / steps;
        const alpha = 0.18 * (1 - i / steps);
        ctx.fillStyle = `rgba(34, 197, 94, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, maxR, a0, a1);
        ctx.closePath();
        ctx.fill();
      }
      ctx.strokeStyle = "rgba(74, 222, 128, 0.85)";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + Math.cos(sweepRad) * maxR, cy + Math.sin(sweepRad) * maxR);
      ctx.stroke();

      // Landmarks
      LANDMARKS.forEach(lm => {
        const p = latLonToXY(lm.lat, lm.lon, cx, cy, maxR, radiusKm);
        ctx.fillStyle = lm.color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, 3.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.font = "10px monospace";
        ctx.fillText(lm.name, p.x + 6, p.y + 3);
      });

      // Aircraft
      const nowMs = performance.now();
      (currentData.aircraft || []).forEach(ac => {
        const p = latLonToXY(ac.lat, ac.lon, cx, cy, maxR, radiusKm);
        const isSel = ac.hex === selectedHex;

        // Check if radar sweep is hovering over this aircraft's bearing
        const acBearing = (Math.atan2(p.x - cx, -(p.y - cy)) * 180 / Math.PI + 360) % 360;
        const angleDiff = Math.abs(((sweepAngle - acBearing + 540) % 360) - 180);
        if (angleDiff < 4.5) {
          pingTimes[ac.hex] = nowMs;
        }
        const pingAge = nowMs - (pingTimes[ac.hex] || 0);
        const isBlinking = pingAge < 900;
        const blinkPhase = isBlinking ? Math.abs(Math.sin(pingAge * 0.025)) : 0;

        // Trail
        const tr = trails[ac.hex] || [];
        if (tr.length > 1) {
          ctx.strokeStyle = isSel ? "rgba(56, 189, 248, 0.7)" : "rgba(34, 197, 94, 0.35)";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          tr.forEach((pt, idx) => {
            const tp = latLonToXY(pt.lat, pt.lon, cx, cy, maxR, radiusKm);
            if (idx === 0) ctx.moveTo(tp.x, tp.y);
            else ctx.lineTo(tp.x, tp.y);
          });
          ctx.stroke();
        }

        // Radar-ping blink ring
        if (isBlinking) {
          const ringR = 8 + (pingAge / 900) * 18;
          const ringAlpha = (1 - pingAge / 900) * 0.85;
          ctx.strokeStyle = `rgba(74, 222, 128, ${ringAlpha.toFixed(3)})`;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(p.x, p.y, ringR, 0, Math.PI * 2);
          ctx.stroke();
        }

        // Plane icon / heading vector
        const trackRad = ((ac.track || 0) - 90) * Math.PI / 180;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(trackRad + Math.PI / 2);

        if (isBlinking && blinkPhase > 0.45) {
          ctx.fillStyle = "#ffffff";
          ctx.shadowColor = "#4ade80";
          ctx.shadowBlur = 12;
        } else {
          ctx.fillStyle = isSel ? "#38bdf8" : "#22c55e";
        }
        ctx.beginPath();
        ctx.moveTo(0, -8);
        ctx.lineTo(5, 6);
        ctx.lineTo(0, 3);
        ctx.lineTo(-5, 6);
        ctx.closePath();
        ctx.fill();
        ctx.restore();

        // Label
        const label = ac.flight || ac.hex.toUpperCase();
        const alt = ac.alt_baro !== undefined ? ac.alt_baro + "ft" : "";
        ctx.fillStyle = isSel ? "#ffffff" : "#cbd5e1";
        ctx.font = "11px monospace";
        ctx.fillText(label, p.x + 9, p.y - 2);
        if (alt) {
          ctx.fillStyle = "#7b8fa3";
          ctx.font = "10px monospace";
          ctx.fillText(alt, p.x + 9, p.y + 9);
        }
      });
    }

    function renderSidebar() {
      const list = document.getElementById("acList");
      const acs = currentData.aircraft || [];
      document.getElementById("acCount").textContent = acs.length;
      document.getElementById("msgCount").textContent = currentData.messages || 0;
      document.getElementById("totalSeen").textContent = (currentData.total_seen || 0) + " total";

      if (acs.length === 0) {
        list.innerHTML = '<div class="empty">No aircraft currently detected within ' +
          radiusSelect.value + ' km of Yogyakarta.</div>';
        return;
      }

      list.innerHTML = acs.map(ac => {
        const call = ac.flight || ac.hex.toUpperCase();
        const alt = ac.alt_baro !== undefined ? ac.alt_baro + " ft" : "—";
        const gs = ac.gs !== undefined ? Math.round(ac.gs) + " kt" : "—";
        const sel = ac.hex === selectedHex ? "selected" : "";
        return `
          <div class="ac-item ${sel}" onclick="selectAircraft('${ac.hex}')">
            <div class="ac-top">
              <span class="ac-callsign">${call}</span>
              <span>${ac.dist_km} km</span>
            </div>
            <div class="ac-meta">
              <span>Alt: ${alt} | Spd: ${gs}</span>
              <span>Hdg: ${ac.track !== undefined ? Math.round(ac.track) + "°" : "—"}</span>
            </div>
          </div>
        `;
      }).join("");

      if (selectedHex) {
        const found = acs.find(a => a.hex === selectedHex);
        if (found) showDetails(found);
      }
    }

    function selectAircraft(hex) {
      selectedHex = hex;
      const found = (currentData.aircraft || []).find(a => a.hex === hex);
      if (found) showDetails(found);
      renderSidebar();
      drawRadar();
    }

    function showDetails(ac) {
      const box = document.getElementById("detailBox");
      box.classList.add("visible");
      document.getElementById("detTitle").textContent = (ac.flight || "N/A") + " (" + ac.hex.toUpperCase() + ")";
      document.getElementById("detGrid").innerHTML = `
        <div><span>ALTITUDE</span>${ac.alt_baro ?? "—"} ft</div>
        <div><span>GROUND SPEED</span>${ac.gs !== undefined ? Math.round(ac.gs) : "—"} kt</div>
        <div><span>TRACK</span>${ac.track !== undefined ? Math.round(ac.track) + "°" : "—"}</div>
        <div><span>VERT RATE</span>${ac.baro_rate ?? "—"} fpm</div>
        <div><span>SQUAWK</span>${ac.squawk ?? "—"}</div>
        <div><span>DISTANCE</span>${ac.dist_km} km (${ac.bearing_deg}°)</div>
        <div><span>LAT / LON</span>${ac.lat.toFixed(4)}, ${ac.lon.toFixed(4)}</div>
        <div><span>RSSI</span>${ac.rssi ?? "—"} dBFS</div>
      `;
    }

    async function poll() {
      try {
        const r = await fetch("/api/aircraft?radius_km=" + radiusSelect.value);
        if (!r.ok) throw new Error("HTTP " + r.status);
        currentData = await r.json();

        (currentData.aircraft || []).forEach(ac => {
          if (!trails[ac.hex]) trails[ac.hex] = [];
          const arr = trails[ac.hex];
          const last = arr[arr.length - 1];
          if (!last || last.lat !== ac.lat || last.lon !== ac.lon) {
            arr.push({ lat: ac.lat, lon: ac.lon });
            if (arr.length > 40) arr.shift();
          }
        });

        document.getElementById("statusDot").classList.remove("err");
        document.getElementById("lastUpdate").textContent = new Date().toLocaleTimeString();
        renderSidebar();
        drawRadar();
      } catch (e) {
        document.getElementById("statusDot").classList.add("err");
      }
    }

    function animate(now) {
      const dt = (now - lastFrameTime) / 1000;
      lastFrameTime = now;
      sweepAngle = (sweepAngle + dt * 72) % 360; // 1 full rotation every 5s
      drawRadar();
      requestAnimationFrame(animate);
    }

    radiusSelect.addEventListener("change", poll);
    resizeCanvas();
    poll();
    setInterval(poll, 1000);
    requestAnimationFrame(animate);
  </script>
</body>
</html>
"""


class RadarHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/api/aircraft":
            qs = parse_qs(parsed.query)
            try:
                radius = float(qs.get("radius_km", [DEFAULT_RADIUS_KM])[0])
            except ValueError:
                radius = DEFAULT_RADIUS_KM
            payload = json.dumps(get_yogya_aircraft(radius)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        # Keep terminal output quiet during 1s polling
        pass


def main():
    if not os.path.isdir(JSON_DIR):
        print(f"Warning: {JSON_DIR} does not exist yet.", file=sys.stderr)
    server = ThreadingHTTPServer((HOST, PORT), RadarHandler)
    print(f"Yogyakarta Flight Radar running at http://{HOST}:{PORT}")
    print(f"Reading readsb JSON from: {JSON_DIR}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
