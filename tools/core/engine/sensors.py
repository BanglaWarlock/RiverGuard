"""
Flood-node sensors: weather shared by the whole basin, a water-level profile per node, and a GPS module.

Each node is handed one random PROFILE when the dataset is built (not stored in the database):
  stable      calm water, only a tiny random wander
  responsive  rises after rain and recedes slowly
  flashy      small catchment: rises fast and high, recedes quickly
  tidal       a 12.4 h tide on top of a calm level
  creeping    slowly drifting level (up or down), little rain response
  noisy       calm level but a poor sensor: wide noise and occasional spikes
"""
import math

PROFILES = {            # name: (weight, gain mm-per-mm-rain, tau hours, noise mm)
    "stable":     (0.20, 0.4, 6.0, 4.0),
    "responsive": (0.30, 9.0, 5.0, 4.0),
    "flashy":     (0.15, 30.0, 0.8, 5.0),
    "tidal":      (0.15, 2.0, 4.0, 4.0),
    "creeping":   (0.10, 0.8, 8.0, 4.0),
    "noisy":      (0.10, 1.0, 3.0, 24.0),
}


class Weather:
    """Basin-wide rain: a few storms (one of them big) plus light drizzle."""

    def __init__(self, rng, days):
        self.storms = []
        span = days * 86400
        for i in range(max(3, int(days * 0.9))):
            start = rng.uniform(0.15, 0.95) * span
            dur = rng.uniform(1.0, 5.0) * 3600
            peak = rng.uniform(15, 60)
            self.storms.append((start, dur, peak))
        big = rng.uniform(0.55, 0.85) * span
        self.storms.append((big, rng.uniform(2.0, 3.5) * 3600, rng.uniform(95, 125)))
        self.drizzle_phase = rng.uniform(0, 6)

    def rain(self, t):
        """Basin rain rate (mm/h) at time t seconds."""
        r = 0.0
        for start, dur, peak in self.storms:
            x = (t - start) / dur
            if 0 <= x <= 1:
                r += peak * math.sin(math.pi * x) ** 2
        drizzle = max(0.0, math.sin(t / 3600 / 5 + self.drizzle_phase) - 0.75) * 3.0
        return r + drizzle


class FloodSensor:
    DECK = ["stable", "stable", "responsive", "responsive", "responsive", "flashy", "flashy",
            "tidal", "tidal", "creeping", "noisy"]

    @classmethod
    def deal(cls, rng, count):
        """A shuffled deck, so the nodes always show a mix of profiles."""
        deck = list(cls.DECK)
        rng.shuffle(deck)
        return [deck[i % len(deck)] for i in range(count)]

    def __init__(self, rng, weather, profile=None):
        names = list(PROFILES)
        self.profile = profile or rng.choices(names, weights=[PROFILES[n][0] for n in names])[0]
        _, self.gain, self.tau_h, self.noise = PROFILES[self.profile]
        self.rng, self.weather = rng, weather
        self.base = rng.uniform(350, 1300)
        self.rain_delay = rng.uniform(0, 2400)       # storm reaches this node a little later
        self.rain_scale = rng.uniform(0.6, 1.3)
        self.level = 0.0                             # water above base from rain
        self.wander = 0.0
        self.drift = 0.0
        self.drift_rate = rng.uniform(-2.0, 3.0)     # mm per hour (creeping)
        self.tide_amp = rng.uniform(100, 280)
        self.tide_phase = rng.uniform(0, 2 * math.pi)
        self.temp_offset = rng.uniform(-1.2, 1.2)
        self.last_t = None

    def sample(self, t):
        """One reading at time t seconds -> dict wl_mm, rain_mmph, temp_c, hum_pct."""
        rng = self.rng
        dt = 150.0 if self.last_t is None else max(1.0, t - self.last_t)
        self.last_t = t
        rain = max(0.0, self.weather.rain(t - self.rain_delay) * self.rain_scale + rng.gauss(0, 0.15))
        rain_q = round(rain * 5) / 5            # the gauge counts in 0.2 mm tips
        self.level += self.gain * rain / 3600.0 * dt
        self.level -= self.level / (self.tau_h * 3600.0) * dt
        self.wander += -0.02 * self.wander * dt / 60 + rng.gauss(0, self.noise * 0.3)
        wl = self.base + self.level + self.wander
        if self.profile == "tidal":
            wl += self.tide_amp * math.sin(2 * math.pi * t / (12.42 * 3600) + self.tide_phase)
        if self.profile == "creeping":
            self.drift += self.drift_rate * dt / 3600.0
            if rng.random() < 0.002:
                self.drift_rate = rng.uniform(-2.5, 3.5)
            wl += self.drift
        wl += rng.gauss(0, self.noise)
        if self.profile == "noisy" and rng.random() < 0.01:
            wl += rng.choice([-1, 1]) * rng.uniform(120, 350)
        wl = max(0.0, min(3000.0, wl))
        hour = (t / 3600.0) % 24
        temp = 27.0 + 5.0 * math.sin(2 * math.pi * (hour - 9) / 24) + self.temp_offset
        temp -= min(4.0, rain / 8.0) + 0 * rng.random()
        temp += rng.gauss(0, 0.25)
        hum = 88.0 - 2.4 * (temp - 24.0) + min(10.0, rain / 3.0) + rng.gauss(0, 1.0)
        return {"wl_mm": round(wl), "rain_mmph": round(rain_q, 1),
                "temp_c": round(temp, 1), "hum_pct": round(max(40.0, min(100.0, hum)))}


class GpsModule:
    """Reports (0, 0) until it has a fix: after every boot, and during occasional dropouts."""

    def __init__(self, rng, lat, lng, days):
        self.rng, self.lat, self.lng = rng, lat, lng
        self.boot_t = 0.0
        self.fix_after = rng.uniform(120, 1500)
        self.dropouts = []
        for _ in range(rng.choice([0, 0, 1, 1, 2, 3])):
            s = rng.uniform(0.1, 0.95) * days * 86400
            self.dropouts.append((s, s + rng.uniform(600, 5400)))

    def reboot(self, t):
        self.boot_t = t
        self.fix_after = self.rng.uniform(60, 900)     # warm start is quicker than the first cold one

    def has_fix(self, t):
        if t - self.boot_t < self.fix_after:
            return False
        return not any(a <= t <= b for a, b in self.dropouts)

    def read(self, t):
        if not self.has_fix(t):
            return 0.0, 0.0
        return (round(self.lat + self.rng.gauss(0, 1.0) / 111_320.0, 6),
                round(self.lng + self.rng.gauss(0, 1.0) / 111_320.0, 6))
