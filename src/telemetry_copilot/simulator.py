"""Deterministic simulator for industrial device telemetry.

Generates one reading per minute per metric for a fleet of devices, with daily
cycles, per-device variation, sensor noise, and a schedule of injected anomalies.
The injected anomalies are recorded as ground truth so that anomaly detection and
the LLM agent can be evaluated against known answers.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd

METRICS: tuple[str, ...] = ("temperature_c", "pressure_bar", "vibration_mm_s", "current_a")
MINUTES_PER_DAY = 1440
DEFAULT_START = datetime(2026, 10, 1, tzinfo=UTC)


@dataclass(frozen=True)
class MetricProfile:
    baseline: float
    daily_amplitude: float
    noise_sd: float


@dataclass(frozen=True)
class ModelProfile:
    model: str
    kind: str
    metrics: dict[str, MetricProfile]
    # Alarm limits per metric, as (low, high). None means no limit on that side.
    alarm_limits: dict[str, tuple[float | None, float | None]]


MODEL_PROFILES: dict[str, ModelProfile] = {
    "CP-200": ModelProfile(
        model="CP-200",
        kind="Centrifugal pump",
        metrics={
            "temperature_c": MetricProfile(58.0, 2.5, 0.8),
            "pressure_bar": MetricProfile(4.6, 0.10, 0.05),
            "vibration_mm_s": MetricProfile(2.2, 0.15, 0.25),
            "current_a": MetricProfile(18.0, 1.0, 0.4),
        },
        alarm_limits={
            "temperature_c": (None, 75.0),
            "pressure_bar": (3.8, None),
            "vibration_mm_s": (None, 4.5),
            "current_a": (None, 24.0),
        },
    ),
    "AC-500": ModelProfile(
        model="AC-500",
        kind="Air compressor",
        metrics={
            "temperature_c": MetricProfile(78.0, 3.0, 1.0),
            "pressure_bar": MetricProfile(8.2, 0.20, 0.08),
            "vibration_mm_s": MetricProfile(3.1, 0.20, 0.30),
            "current_a": MetricProfile(42.0, 2.0, 0.8),
        },
        alarm_limits={
            "temperature_c": (None, 95.0),
            "pressure_bar": (7.0, None),
            "vibration_mm_s": (None, 7.1),
            "current_a": (None, 52.0),
        },
    ),
    "CH-300": ModelProfile(
        model="CH-300",
        kind="Water chiller",
        metrics={
            "temperature_c": MetricProfile(36.0, 4.0, 0.7),
            "pressure_bar": MetricProfile(12.5, 0.40, 0.10),
            "vibration_mm_s": MetricProfile(1.4, 0.10, 0.15),
            "current_a": MetricProfile(55.0, 4.0, 1.0),
        },
        alarm_limits={
            "temperature_c": (None, 45.0),
            "pressure_bar": (11.5, None),
            "vibration_mm_s": (None, 2.8),
            "current_a": (None, 68.0),
        },
    ),
    "CM-100": ModelProfile(
        model="CM-100",
        kind="Conveyor drive motor",
        metrics={
            "temperature_c": MetricProfile(45.0, 2.0, 0.6),
            "pressure_bar": MetricProfile(6.0, 0.05, 0.03),
            "vibration_mm_s": MetricProfile(2.8, 0.30, 0.35),
            "current_a": MetricProfile(12.0, 1.5, 0.5),
        },
        alarm_limits={
            "temperature_c": (None, 60.0),
            "pressure_bar": (5.5, None),
            "vibration_mm_s": (None, 5.0),
            "current_a": (None, 16.0),
        },
    ),
}


@dataclass(frozen=True)
class Device:
    device_id: str
    model: str
    site: str
    installed_on: date

    @property
    def profile(self) -> ModelProfile:
        return MODEL_PROFILES[self.model]


def default_fleet() -> list[Device]:
    """20 devices across two plants."""
    spec = [("PUMP", "CP-200", 6), ("COMP", "AC-500", 5), ("CHIL", "CH-300", 5), ("CONV", "CM-100", 4)]
    devices: list[Device] = []
    for prefix, model, count in spec:
        for i in range(1, count + 1):
            site = "Plant North" if i % 2 else "Plant South"
            installed = date(2019 + (i % 5), 1 + (i * 3) % 12, 1 + (i * 7) % 27)
            devices.append(Device(f"{prefix}-{i:02d}", model, site, installed))
    return devices


# Anomaly kinds and the metrics they touch. The first metric is the primary signal.
ANOMALY_METRICS: dict[str, tuple[str, ...]] = {
    "overheat": ("temperature_c", "current_a"),
    "pressure_drop": ("pressure_bar",),
    "vibration_rise": ("vibration_mm_s",),
    "current_surge": ("current_a", "temperature_c"),
    "sensor_dropout": (),
}

ERROR_CODES: dict[str, tuple[str, str]] = {
    "overheat": ("E201", "High temperature"),
    "pressure_drop": ("E310", "Low discharge pressure"),
    "vibration_rise": ("E402", "Vibration above threshold"),
    "current_surge": ("E515", "Motor overcurrent"),
    "sensor_dropout": ("E900", "Communication loss"),
}


@dataclass(frozen=True)
class AnomalySpec:
    anomaly_id: str
    device_id: str
    kind: str
    start_offset_min: int
    duration_min: int
    magnitude: float
    root_cause: str
    ticketed: bool = True

    def start(self, sim_start: datetime) -> datetime:
        return sim_start + timedelta(minutes=self.start_offset_min)

    def end(self, sim_start: datetime) -> datetime:
        return self.start(sim_start) + timedelta(minutes=self.duration_min)

    @property
    def metrics(self) -> tuple[str, ...]:
        return ANOMALY_METRICS[self.kind]


def _at(day: int, hour: int = 0, minute: int = 0) -> int:
    return day * MINUTES_PER_DAY + hour * 60 + minute


def default_anomalies() -> list[AnomalySpec]:
    """The fixed anomaly schedule for the default 30-day run starting 2026-10-01 UTC.

    A mix of obvious and subtle events, so detection is not trivially perfect.
    Day 0 is 2026-10-01.
    """
    a = AnomalySpec
    return [
        a("A01", "PUMP-02", "pressure_drop", _at(3, 20), 60, -0.4,
          "Partially closed suction valve after maintenance"),
        a("A02", "PUMP-01", "pressure_drop", _at(5, 9, 30), 240, -1.2,
          "Mechanical seal leak"),
        a("A03", "COMP-02", "vibration_rise", _at(8), 2880, 2.5,
          "Motor bearing wear"),
        a("A04", "CHIL-05", "vibration_rise", _at(10, 12), 720, 1.5,
          "Loose compressor mounting bolts"),
        a("A05", "CHIL-04", "overheat", _at(12, 16), 120, 7.0,
          "Fouled condenser coil"),
        a("A06", "CONV-02", "current_surge", _at(14, 10, 15), 45, 6.0,
          "Belt jam from misaligned load"),
        a("A07", "PUMP-05", "sensor_dropout", _at(16, 2), 95, 0.0,
          "Gateway network switch reboot", ticketed=False),
        a("A08", "COMP-04", "overheat", _at(18, 13), 300, 15.0,
          "Clogged intake air filter"),
        a("A09", "CHIL-01", "pressure_drop", _at(22, 6), 180, -0.6,
          "Refrigerant leak at service valve"),
        a("A10", "PUMP-03", "vibration_rise", _at(24), 3000, 0.8,
          "Cooling fan bearing wear (precursor to A11)"),
        a("A11", "PUMP-03", "overheat", _at(26, 14), 180, 24.0,
          "Cooling fan failure"),
        a("A12", "CONV-04", "current_surge", _at(25, 18, 40), 30, 4.0,
          "Debris on conveyor rollers"),
        a("A13", "COMP-01", "sensor_dropout", _at(27, 11), 60, 0.0,
          "Telemetry gateway firmware update", ticketed=False),
        a("A14", "PUMP-06", "overheat", _at(28, 3), 150, 10.0,
          "Low lubricant level"),
    ]


# Incidents that happened before the simulation window, to give devices a history.
HISTORICAL_INCIDENTS: list[dict[str, str]] = [
    {"device_id": "PUMP-03", "opened_at": "2026-03-14T08:20:00Z", "closed_at": "2026-03-14T15:05:00Z",
     "summary": "Temperature alarm during high-load shift", "root_cause": "Cooling fan intake blocked"},
    {"device_id": "PUMP-01", "opened_at": "2026-06-02T11:00:00Z", "closed_at": "2026-06-03T09:30:00Z",
     "summary": "Low discharge pressure", "root_cause": "Mechanical seal leak"},
    {"device_id": "COMP-02", "opened_at": "2026-05-19T22:10:00Z", "closed_at": "2026-05-20T06:45:00Z",
     "summary": "Elevated vibration on motor end", "root_cause": "Coupling misalignment"},
    {"device_id": "COMP-04", "opened_at": "2026-08-07T13:40:00Z", "closed_at": "2026-08-07T16:00:00Z",
     "summary": "Discharge temperature high", "root_cause": "Clogged intake air filter"},
    {"device_id": "CHIL-01", "opened_at": "2026-07-22T04:15:00Z", "closed_at": "2026-07-24T12:00:00Z",
     "summary": "Suction pressure low", "root_cause": "Refrigerant leak at brazed joint"},
    {"device_id": "CONV-02", "opened_at": "2026-09-11T10:05:00Z", "closed_at": "2026-09-11T10:50:00Z",
     "summary": "Overcurrent trip", "root_cause": "Belt jam from misaligned load"},
]


@dataclass
class SimulationResult:
    devices: list[Device]
    anomalies: list[AnomalySpec]
    start: datetime
    days: int
    events: pd.DataFrame
    incidents: pd.DataFrame
    readings_per_device: dict[str, int] = field(default_factory=dict)


def _shape(kind: str, n: int) -> np.ndarray:
    """Normalized time profile (0..1) of an anomaly over its n minutes."""
    t = np.linspace(0.0, 1.0, n, endpoint=False)
    if kind == "overheat":  # ramp up over 70%, cool down over 30%
        return np.where(t < 0.7, t / 0.7, (1.0 - t) / 0.3)
    if kind == "pressure_drop":  # smooth step down and back up
        edge = max(n * 0.1, 1.0) / n
        return np.clip(np.minimum(t / edge, (1.0 - t) / edge), 0.0, 1.0)
    if kind == "vibration_rise":  # gradual wear, then fixed at the end
        return t
    if kind == "current_surge":  # near-square bump
        return np.ones(n)
    raise ValueError(f"no shape for {kind}")


class TelemetrySimulator:
    def __init__(
        self,
        devices: list[Device] | None = None,
        anomalies: list[AnomalySpec] | None = None,
        start: datetime = DEFAULT_START,
        days: int = 30,
        seed: int = 42,
    ) -> None:
        if start.tzinfo is None:
            raise ValueError("start must be timezone-aware (UTC)")
        self.devices = devices if devices is not None else default_fleet()
        self.anomalies = anomalies if anomalies is not None else default_anomalies()
        self.start = start.astimezone(UTC)
        self.days = days
        self.seed = seed
        self.n_minutes = days * MINUTES_PER_DAY
        known = {d.device_id for d in self.devices}
        horizon = self.n_minutes
        self.anomalies = [
            a for a in self.anomalies if a.device_id in known and a.start_offset_min < horizon
        ]

    # ------------------------------------------------------------------ signals
    def _device_signals(self, device: Device) -> tuple[dict[str, np.ndarray], np.ndarray]:
        """Return metric arrays and a keep-mask (False where data is dropped)."""
        # A per-device RNG keeps each device's data stable when the fleet changes.
        dev_seed = self.seed * 1_000 + sum(ord(c) * (i + 1) for i, c in enumerate(device.device_id))
        rng = np.random.default_rng(dev_seed)
        t = np.arange(self.n_minutes)
        phase = rng.uniform(-0.05, 0.05)
        # Load peaks mid-afternoon (~15:00 UTC); the curve is 1 at peak, -1 at trough.
        daily = np.cos(2 * np.pi * (t / MINUTES_PER_DAY - 15 / 24 - phase))
        drift = np.cumsum(rng.normal(0.0, 0.002, self.n_minutes))  # slow random walk

        signals: dict[str, np.ndarray] = {}
        for metric, prof in device.profile.metrics.items():
            base = prof.baseline * (1.0 + rng.normal(0.0, 0.03))
            values = (
                base
                + prof.daily_amplitude * daily
                + prof.noise_sd * drift
                + rng.normal(0.0, prof.noise_sd, self.n_minutes)
            )
            signals[metric] = values

        keep = np.ones(self.n_minutes, dtype=bool)
        for anomaly in self.anomalies:
            if anomaly.device_id != device.device_id:
                continue
            s = anomaly.start_offset_min
            e = min(s + anomaly.duration_min, self.n_minutes)
            if e <= s:
                continue
            n = e - s
            if anomaly.kind == "sensor_dropout":
                keep[s:e] = False
                continue
            shape = _shape(anomaly.kind, anomaly.duration_min)[:n]
            primary = anomaly.metrics[0]
            if anomaly.kind == "vibration_rise":
                signals[primary][s:e] *= 1.0 + anomaly.magnitude * shape
            else:
                signals[primary][s:e] += anomaly.magnitude * shape
            # Secondary effects: an overheating motor draws a bit more current, etc.
            if anomaly.kind == "overheat":
                signals["current_a"][s:e] += 0.08 * anomaly.magnitude * shape
            elif anomaly.kind == "current_surge":
                signals["temperature_c"][s:e] += 0.5 * anomaly.magnitude * shape

        signals["vibration_mm_s"] = np.clip(signals["vibration_mm_s"], 0.05, None)
        signals["current_a"] = np.clip(signals["current_a"], 0.0, None)
        return signals, keep

    def iter_device_frames(self) -> Iterator[tuple[Device, pd.DataFrame]]:
        """Yield (device, long-format readings frame) one device at a time."""
        ts = pd.date_range(self.start, periods=self.n_minutes, freq="min", tz="UTC")
        for device in self.devices:
            signals, keep = self._device_signals(device)
            kept_ts = ts[keep]
            frames = [
                pd.DataFrame(
                    {
                        "device_id": device.device_id,
                        "ts": kept_ts,
                        "metric": metric,
                        "value": np.round(signals[metric][keep], 3),
                    }
                )
                for metric in METRICS
            ]
            yield device, pd.concat(frames, ignore_index=True)

    # ------------------------------------------------------------------ events
    def build_events(self) -> pd.DataFrame:
        rng = np.random.default_rng(self.seed + 7)
        rows: list[dict[str, object]] = []
        for a in self.anomalies:
            code, label = ERROR_CODES[a.kind]
            start, end = a.start(self.start), a.end(self.start)
            if a.kind == "sensor_dropout":
                rows.append(dict(device_id=a.device_id, ts=start, code=code, severity="critical",
                                 message=f"{label}: no data received from device"))
                rows.append(dict(device_id=a.device_id, ts=end, code="E901", severity="info",
                                 message="Communication restored"))
                continue
            big = abs(a.magnitude) >= {"overheat": 12, "pressure_drop": 1.0,
                                       "vibration_rise": 2.0, "current_surge": 5}[a.kind]
            first = start + timedelta(minutes=int(a.duration_min * 0.3))
            rows.append(dict(device_id=a.device_id, ts=first, code=code, severity="warning",
                             message=f"{label} warning"))
            if big:
                peak = start + timedelta(minutes=int(a.duration_min * 0.65))
                rows.append(dict(device_id=a.device_id, ts=peak, code=code, severity="critical",
                                 message=f"{label} alarm limit exceeded"))
        # Background noise: routine informational events.
        routine = [("E105", "Scheduled self-test passed"), ("E110", "Firmware integrity check OK"),
                   ("E120", "Heartbeat delayed (>30 s)")]
        for device in self.devices:
            for day in range(self.days):
                for _ in range(rng.poisson(1.5)):
                    code, msg = routine[rng.integers(len(routine))]
                    minute = int(rng.integers(MINUTES_PER_DAY))
                    rows.append(dict(device_id=device.device_id,
                                     ts=self.start + timedelta(days=day, minutes=minute),
                                     code=code, severity="info", message=msg))
        df = pd.DataFrame(rows, columns=["device_id", "ts", "code", "severity", "message"])
        return df.sort_values(["ts", "device_id"], ignore_index=True)

    def build_incidents(self) -> pd.DataFrame:
        rows: list[dict[str, object]] = []
        known = {d.device_id for d in self.devices}
        for h in HISTORICAL_INCIDENTS:
            if h["device_id"] in known:
                rows.append(dict(device_id=h["device_id"],
                                 opened_at=pd.Timestamp(h["opened_at"]),
                                 closed_at=pd.Timestamp(h["closed_at"]),
                                 summary=h["summary"], root_cause=h["root_cause"],
                                 anomaly_id=None))
        for a in self.anomalies:
            if not a.ticketed:
                continue
            _, label = ERROR_CODES[a.kind]
            opened = a.start(self.start) + timedelta(minutes=int(a.duration_min * 0.35))
            rows.append(dict(device_id=a.device_id, opened_at=opened,
                             closed_at=a.end(self.start) + timedelta(hours=2),
                             summary=f"{label} on {a.device_id}", root_cause=a.root_cause,
                             anomaly_id=a.anomaly_id))
        df = pd.DataFrame(rows, columns=["device_id", "opened_at", "closed_at", "summary",
                                         "root_cause", "anomaly_id"])
        df = df.sort_values("opened_at", ignore_index=True)
        df.insert(0, "incident_id", [f"INC-{1001 + i}" for i in range(len(df))])
        return df

    def ground_truth(self) -> list[dict[str, object]]:
        out = []
        for a in self.anomalies:
            d = asdict(a)
            d["start"] = a.start(self.start).isoformat()
            d["end"] = a.end(self.start).isoformat()
            d["metrics"] = list(a.metrics)
            out.append(d)
        return out
