# Connecting real sensor nodes

The simulator and real hardware share one ingestion path
(`backend/app/ingest.py`), so a reading posted by an ESP32 is stored,
audited, evaluated by the rule engine and alerted on exactly like a
simulated one. This guide covers what a node has to do.

## 1. Register the node and get its key

An admin does this once per device:

```bash
# Optional: add an extra node to a site (every site starts with "Main node")
curl -X POST "$BASE/api/v1/sites/$SITE_ID/nodes" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"label": "Reservoir 2", "connectivity": "gsm"}'

# Issue the device key. It is shown ONCE: flash it onto the device now.
curl -X POST "$BASE/api/v1/sites/$SITE_ID/nodes/$NODE_ID/key" \
  -H "Authorization: Bearer $ADMIN_TOKEN"
# -> {"node_id": "…", "device_key": "vbk_…"}
```

Calling the key endpoint again **rotates** the key (the old one stops
working at once). `DELETE` on the same URL revokes it, for a lost or stolen
device. The site page shows only a key's prefix (`vbk_Ab3xYz…`) and when it
was issued.

Once a node has a key, the simulator stops generating data for it: from
then on its readings come only from the device. For an installation with
no demo sites at all, set `SIM_ENABLED=false`.

## 2. Post readings

```http
POST /api/v1/ingest
X-Device-Key: vbk_…
Content-Type: application/json

{"readings": [
  {"parameter": "ph", "value": 6.12, "ts": "2026-08-04T09:15:00Z"},
  {"parameter": "ec", "value": 1043},
  {"parameter": "water_temp", "value": 22.4}
]}
```

- `parameter` is one of `ph`, `ec` (µS/cm), `water_temp` (°C), `air_temp`
  (°C), `humidity` (%RH), `water_level` (cm from the sensor), `light`
  (lux).
- `ts` is the measurement time in UTC. Leave it out and the server's
  arrival time is used. A timestamp without a zone is taken as UTC.
- Up to 200 readings per request.

The answer says what was kept:

```json
{"accepted": 2,
 "rejected": [{"index": 1, "reason": "85 is a temperature-probe error code"}]}
```

A reading is rejected, on its own and without failing the batch, when:

| Reason | Why |
|---|---|
| outside the physical range | a disconnected or broken probe (pH above 14, humidity above 100 %, …) |
| temperature-probe error code | DS18B20 reports 85 °C or −127 °C on bus errors |
| timestamp in the future | more than `INGEST_MAX_CLOCK_SKEW_SECONDS` ahead: fix the node's NTP |
| older than the retention window | would be pruned immediately anyway |
| duplicate reading | the same node already sent this parameter at this exact time |

Rejections are audited (`readings_rejected`) so a failing probe shows up
in the admin console instead of disappearing silently, and they never
reach the rule engine, so a hardware fault cannot page an operator about
their crop.

### Buffering offline (GSM nodes)

A node that loses signal should keep measuring, buffer with timestamps,
and flush when it reconnects. The server sorts each batch oldest first, so
history is replayed in order whatever order the buffer is sent in. A
reading older than the newest one already stored for its channel is kept
for the charts and CSV export but does not move the alert state machine:
an hour-old value must not resolve, or re-raise, an alert about now.

## 3. Heartbeat

```http
POST /api/v1/ingest/heartbeat
X-Device-Key: vbk_…
Content-Type: application/json

{"battery_pct": 78, "rssi_dbm": -91, "firmware": "1.4.2"}
```

All fields are optional. Any successful ingest or heartbeat marks the node
as seen, so a node whose sampling interval is longer than the offline
window (`NODE_OFFLINE_AFTER_SECONDS`) should heartbeat in between. Battery,
signal and firmware show up in `GET /admin/health`.

### Switch commands

The heartbeat reply lists commands queued for the node's relays:

```json
{"commands": [{"id": "…", "channel": 2, "on": true}]}
```

Switch relay `channel`, then confirm:

```http
POST /api/v1/ingest/commands/{id}/ack
X-Device-Key: vbk_…
```

Until it is acknowledged a command is repeated in every heartbeat, so a
node that reboots mid-switch picks it up again. Commands come from manual
switching on the dashboard, daily schedules, and rules that react to
alerts (for example: water level low → refill pump on). A node with
actuators should heartbeat at least once a minute.

## Status codes

| Code | Meaning | What the node should do |
|---|---|---|
| 200 / 204 | Processed (check `rejected`) | Drop the sent readings from the buffer |
| 401 | Key missing, malformed or unknown (revoked or rotated) | Stop and flag for re-provisioning; retrying will not help |
| 403 | The node's site has been deactivated | Stop sending |
| 422 | Malformed body (bad parameter name, `NaN`, empty batch, > 200 readings) | Fix the firmware; do not retry the same body |
| 5xx / network error | Server trouble | Keep the buffer, retry with backoff |

## Minimal ESP32 sketch (Arduino core)

```cpp
#include <WiFi.h>
#include <HTTPClient.h>

const char* URL = "https://your-host/api/v1/ingest";
const char* KEY = "vbk_…";  // from step 1; keep it out of version control

void postReading(const char* param, float value) {
  HTTPClient http;
  http.begin(URL);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", KEY);
  String body = String("{\"readings\":[{\"parameter\":\"") + param +
                "\",\"value\":" + String(value, 2) + "}]}";
  int code = http.POST(body);
  if (code == 401 || code == 403) { /* stop and signal re-provisioning */ }
  http.end();
}
```

A production firmware batches several parameters per request, includes
`ts` from an NTP-synced clock, and buffers to flash while offline.
