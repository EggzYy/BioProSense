# Synthetic Data Generation API

Base URL: `/api/v1/synthetic`

All endpoints require JWT authentication via `Authorization: Bearer <token>` header.
All responses use the standard envelope format:

```json
{
  "success": true,
  "data": { ... },
  "error": null
}
```

---

## Endpoints

### POST /api/v1/synthetic/batches

Generate a single synthetic batch record with time-series process data.

**Required Role:** `analyst` or `admin`

**Request Body:**

| Field                  | Type     | Required | Default    | Description                                      |
|------------------------|----------|----------|------------|--------------------------------------------------|
| `product`              | string   | Yes      | —          | Product identifier (e.g. `"mAb-A"`, `"mAb-B"`)  |
| `facility`             | string   | Yes      | —          | Facility code (e.g. `"FAC-001"`)                 |
| `scale_liters`         | float    | Yes      | —          | Bioreactor scale, 0.1–20,000 L                   |
| `duration_days`        | int      | Yes      | —          | Batch duration, 1–30 days                        |
| `sampling_frequency_hz`| float    | Yes      | —          | Sensor sampling rate, 0.0000116–0.0167 Hz        |
| `scenario`             | string   | No       | `"normal"` | Scenario template name (see Scenarios below)      |
| `seed`                 | int/null | No       | `null`     | Random seed for reproducibility (≥ 0)            |
| `quality_outcome`      | string/null | No    | `null`     | Target quality: `"high"`, `"normal"`, or `"low"` |
| `include_lims_data`    | bool     | No       | `true`     | Whether to generate LIMS analytical data          |

**Example Request:**

```bash
curl -X POST http://localhost:8000/api/v1/synthetic/batches \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "product": "mAb-A",
    "facility": "FAC-001",
    "scale_liters": 2000,
    "duration_days": 14,
    "sampling_frequency_hz": 0.0003,
    "scenario": "normal",
    "seed": 42
  }'
```

**Response (201 Created):**

```json
{
  "success": true,
  "data": {
    "batch_id": "SYN-20250101-001",
    "seed_used": 42,
    "generation_time_seconds": 2.35,
    "record_count": 362,
    "scenario": "normal"
  },
  "error": null
}
```

**Error Responses:**

| Status | Condition                          |
|--------|------------------------------------|
| 401    | Missing or invalid JWT token       |
| 403    | Insufficient role (requires analyst) |
| 422    | Invalid request parameters         |
| 500    | Generation or persistence failure  |

---

### POST /api/v1/synthetic/batches/bulk

Generate multiple synthetic batches in a single request (1–100).

**Required Role:** `analyst` or `admin`

**Request Body:**

| Field   | Type   | Required | Description                              |
|---------|--------|----------|------------------------------------------|
| `config`| object | Yes      | Same fields as single batch request above |
| `count` | int    | Yes      | Number of batches to generate (1–100)     |

**Example Request:**

```bash
curl -X POST http://localhost:8000/api/v1/synthetic/batches/bulk \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "product": "mAb-A",
      "facility": "FAC-001",
      "scale_liters": 2000,
      "duration_days": 14,
      "sampling_frequency_hz": 0.0003,
      "scenario": "normal",
      "seed": 100
    },
    "count": 5
  }'
```

**Response (200 OK):**

```json
{
  "success": true,
  "data": {
    "batches": [
      {
        "batch_id": "SYN-20250101-001",
        "seed_used": 100,
        "generation_time_seconds": 2.1,
        "record_count": 362,
        "scenario": "normal"
      },
      {
        "batch_id": "SYN-20250101-002",
        "seed_used": 101,
        "generation_time_seconds": 2.3,
        "record_count": 362,
        "scenario": "normal"
      }
    ],
    "total_generation_time_seconds": 11.5
  },
  "error": null
}
```

---

### GET /api/v1/synthetic/scenarios

List all available scenario templates with descriptions and use cases.

**Required Role:** Any authenticated user

**Example Request:**

```bash
curl http://localhost:8000/api/v1/synthetic/scenarios \
  -H "Authorization: Bearer $TOKEN"
```

**Response (200 OK):**

```json
{
  "success": true,
  "data": [
    {
      "name": "normal",
      "description": "Normal batch operation with typical variability",
      "typical_use_case": "Baseline testing and ML model training with realistic data",
      "quality_impact": "none"
    },
    {
      "name": "spc_violation",
      "description": "Batch with SPC rule violations",
      "typical_use_case": "Validating SPC alerting and Western Electric rule detection",
      "quality_impact": "minor"
    },
    {
      "name": "equipment_failure",
      "description": "Simulated sensor dropout or bioreactor malfunction",
      "typical_use_case": "Testing sensor dropout handling and alarm systems",
      "quality_impact": "major"
    },
    {
      "name": "contamination",
      "description": "Contamination event with rapid pH drop and viability loss",
      "typical_use_case": "Verifying contamination detection and emergency workflows",
      "quality_impact": "major"
    },
    {
      "name": "optimization",
      "description": "Optimized process with improved parameter control",
      "typical_use_case": "Demonstrating process improvement outcomes",
      "quality_impact": "none"
    },
    {
      "name": "golden",
      "description": "Reference batch with minimal variability and optimal outcomes",
      "typical_use_case": "Creating reference batches for comparison analytics",
      "quality_impact": "none"
    }
  ],
  "error": null
}
```

---

### DELETE /api/v1/synthetic/batches/{batch_id}

Delete a synthetic batch and its associated data. Production batches cannot be deleted.

**Required Role:** `admin`

**Path Parameters:**

| Parameter  | Type   | Description                |
|------------|--------|----------------------------|
| `batch_id` | string | ID of the batch to delete  |

**Example Request:**

```bash
curl -X DELETE http://localhost:8000/api/v1/synthetic/batches/SYN-20250101-001 \
  -H "Authorization: Bearer $TOKEN"
```

**Response (200 OK):**

```json
{
  "success": true,
  "data": {
    "batch_id": "SYN-20250101-001",
    "deleted": 1
  },
  "error": null
}
```

**Error Responses:**

| Status | Condition                                    |
|--------|----------------------------------------------|
| 403    | Batch is production data (not synthetic)     |
| 404    | Batch not found                              |
| 500    | Deletion failure                             |

---

### POST /api/v1/synthetic/stream/start

Start a real-time synthetic data streaming session over WebSocket.

**Required Role:** `analyst` or `admin`

**Request Body:**

| Field      | Type   | Required | Description                              |
|------------|--------|----------|------------------------------------------|
| `config`   | object | Yes      | Same fields as single batch request       |
| `batch_id` | string | Yes      | Identifier for this streaming session     |

**Example Request:**

```bash
curl -X POST http://localhost:8000/api/v1/synthetic/stream/start \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "product": "mAb-A",
      "facility": "FAC-001",
      "scale_liters": 2000,
      "duration_days": 14,
      "sampling_frequency_hz": 0.0003,
      "scenario": "normal"
    },
    "batch_id": "STREAM-001"
  }'
```

**Response (201 Created):**

```json
{
  "success": true,
  "data": { "batch_id": "STREAM-001", "status": "streaming" },
  "error": null
}
```

---

### POST /api/v1/synthetic/stream/stop

Stop an active streaming session.

**Required Role:** `analyst` or `admin`

**Query Parameters:**

| Parameter  | Type   | Description                          |
|------------|--------|--------------------------------------|
| `batch_id` | string | ID of the streaming session to stop  |

**Example Request:**

```bash
curl -X POST "http://localhost:8000/api/v1/synthetic/stream/stop?batch_id=STREAM-001" \
  -H "Authorization: Bearer $TOKEN"
```

**Response (200 OK):**

```json
{
  "success": true,
  "data": { "batch_id": "STREAM-001", "status": "stopped" },
  "error": null
}
```

---

### GET /api/v1/synthetic/batches/{batch_id}/status

Get the status of a streaming session for a batch.

**Required Role:** Any authenticated user

**Example Request:**

```bash
curl http://localhost:8000/api/v1/synthetic/batches/STREAM-001/status \
  -H "Authorization: Bearer $TOKEN"
```

**Response (200 OK):**

```json
{
  "success": true,
  "data": {
    "batch_id": "STREAM-001",
    "is_active": true,
    "current_day": 3.5,
    "data_points_sent": 1200
  },
  "error": null
}
```

---

## Scenario Types

| Scenario            | Key                  | Quality Impact | Description                                                    |
|---------------------|----------------------|----------------|----------------------------------------------------------------|
| Normal Operation    | `normal`             | none           | Baseline batch with typical process variability                |
| SPC Violation       | `spc_violation`      | minor          | Triggers Western Electric rule violations in control charts    |
| Equipment Failure   | `equipment_failure`  | major          | Simulates sensor dropout or bioreactor malfunction             |
| Contamination       | `contamination`      | major          | Rapid pH drop and viability loss from contamination event      |
| Process Optimization| `optimization`       | none           | Improved parameter control demonstrating process improvements  |
| Golden Batch        | `golden`             | none           | Reference batch with minimal variability and optimal outcomes  |

## Configuration Parameters

### Sampling Frequency

The `sampling_frequency_hz` field controls how often sensor readings are generated:

| Value      | Meaning          | Points per 14-day batch |
|------------|------------------|-------------------------|
| 0.0167     | Once per minute  | ~20,160                 |
| 0.0028     | Once per 6 min   | ~3,360                  |
| 0.0003     | ~Once per hour   | ~336                    |
| 0.0000116  | Once per day     | ~14                     |

### Quality Outcome

Controls the target quality of the generated batch:

- `"high"` — Optimal titer, low impurities, high viability
- `"normal"` — Typical manufacturing variability
- `"low"` — Suboptimal conditions, reduced titer and quality

When set to `null`, quality is determined automatically based on the scenario.

### Process Parameters Generated

Each batch includes time-series data for these parameters:

| Parameter   | Unit          | Typical Range  | Trajectory Pattern                    |
|-------------|---------------|----------------|---------------------------------------|
| pH          | —             | 6.5–7.5        | Stable around 7.0 ± 0.2              |
| DO          | %             | 20–80          | 40–60% typical operating range        |
| Temperature | °C            | 35–38          | Stable at 36–37°C                     |
| Glucose     | g/L           | 0–10           | Consumption over time                 |
| Lactate     | g/L           | 0–3            | Accumulation then consumption         |
| VCD         | M cells/mL    | 0–20           | Lag → exponential → stationary → decline |
| Titer       | g/L           | 0–8            | Accumulation correlated with VCD      |
| DCW         | g/L           | 10–100         | Dry cell weight                       |
