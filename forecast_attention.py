"""Experimental weather attention signals, never official or Windy alerts.

All amounts are model forecasts at Ajuricaba, NOT measured rainfall. Missing
hours are never interpreted as zero. These configurable-looking thresholds
are local heuristics rather than safety warnings.
"""
import math

THRESHOLD_6H_MM = 15.0
THRESHOLD_24H_MM = 35.0
THRESHOLD_GUST_KMH = 60.0


def _valid(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return float(value)


def evaluate_attention(rain_hours, gust_hours, age_hours):
    """Assess 24 future hourly forecasts, using complete 6h windows only."""
    age = _valid(age_hours)
    if age is None or age > 8:
        return {"status": "desatualizada", "signals": [],
                "reason": "Previsão sem atualização suficientemente recente para gerar avisos experimentais."}
    rain = [_valid(x) for x in list(rain_hours)[:24]]
    gust = [_valid(x) for x in list(gust_hours)[:24]]
    signals = []
    complete_six = [sum(window) for start in range(max(0, len(rain)-5))
                    if len(window := rain[start:start+6]) == 6 and all(v is not None for v in window)]
    max6 = max(complete_six, default=None)
    full_day = sum(rain) if len(rain) == 24 and all(v is not None for v in rain) else None
    max_gust = max((g for g in gust if g is not None), default=None)
    if max6 is not None and max6 >= THRESHOLD_6H_MM:
        signals.append({"type": "chuva_6h", "label": "Chuva concentrada prevista",
                        "value": round(max6, 1), "unit": "mm em 6h"})
    if full_day is not None and full_day >= THRESHOLD_24H_MM:
        signals.append({"type": "chuva_24h", "label": "Acumulado elevado previsto",
                        "value": round(full_day, 1), "unit": "mm em 24h"})
    if max_gust is not None and max_gust >= THRESHOLD_GUST_KMH:
        signals.append({"type": "rajada", "label": "Rajadas elevadas previstas",
                        "value": round(max_gust, 0), "unit": "km/h"})
    enough = max6 is not None or full_day is not None or max_gust is not None
    status = "atenção" if signals else ("sem_limite_atingido" if enough else "dados_insuficientes")
    return {"status": status, "signals": signals,
            "reason": "Limiares experimentais: 15 mm/6h, 35 mm/24h, rajadas de 60 km/h."}
