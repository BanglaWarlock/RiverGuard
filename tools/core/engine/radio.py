"""
Radio model: link cost and packet reception probability.
"""
import math

RSSI_MIN, RSSI_MAX = -105.0, -48.0
SNR_MIN, SNR_MAX = 1.0, 12.5


def cost_from(rssi: float, snr: float) -> float:
    """Link cost, 0 (excellent) to 10 (terrible)."""
    r = max(0.0, min(1.0, (rssi - RSSI_MIN) / (RSSI_MAX - RSSI_MIN)))
    s = max(0.0, min(1.0, (snr - SNR_MIN) / (SNR_MAX - SNR_MIN)))
    return round(10.0 * (1.0 - (r + s) / 2.0), 2)


def reception_probability(rssi: float) -> float:
    """Chance that one broadcast is received. ~1 above -90 dBm, 50% near -99 dBm."""
    return 1.0 / (1.0 + math.exp(-(rssi + 99.0) / 2.0))


def rssi_at_distance(metres: float) -> float:
    """Log-distance path loss, calibrated for 868/923 MHz LoRa on a river."""
    return -55.0 - 30.0 * math.log10(max(metres, 50.0) / 100.0)


def snr_from_rssi(rssi: float) -> float:
    return max(SNR_MIN, min(SNR_MAX, 2.0 + (rssi + 100.0) * 0.25))
