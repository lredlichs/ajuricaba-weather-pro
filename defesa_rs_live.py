"""Public Defesa Civil RS rain observations near Ajuricaba.

Source: https://sistemas.defesacivil.rs.gov.br/api-redehidrometeorologica
The API accepts only the exact documented Tags_data query (field order matters).
No neighboring station is ever labeled a direct Ajuricaba observation.
"""
import math
import requests
import pandas as pd

URL = "https://redehidrometeorologica.defesacivil.rs.gov.br/graphql"
LAT, LON = -28.2208, -53.6736
TZ = "America/Sao_Paulo"
MAX_AGE_MIN = 30
RADIUS_KM = 90

TAGS_QUERY = """query Tags_data {
  tags_data(clients: ["casa-militar-defesa-civil-rs"]) {
    qualle_meteorologia {
      codigo
      name {
        prefix
        general
        local
      }
      show
      timestamp
      position {
        bacia
        latitude
        longitude
        regiao
        altitude
        filtros {
          outros {
            crepdec {
              nome {
                value
              }
              codigo {
                value
              }
            }
          }
        }
      }
      data {
        rio {
          rio_alarmes {
            inundacao {
              ativo {
                value
              }
              status {
                value
              }
            }
          }
          rio_nome {
            value
          }
          rio_nivel {
            value
          }
          rio_nivel_tendencia {
            value
          }
          rio_area_drenagem {
            value
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
        chuva {
          acumulado {
            min005 {
              value
            }
            h001 {
              value
            }
            h003 {
              value
            }
            h006 {
              value
            }
            h012 {
              value
            }
            h024 {
              value
            }
            h048 {
              value
            }
            h168 {
              value
            }
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
        pressaoatmos {
          atual {
            value
          }
          historico {
            diaanterior {
              media {
                value
              }
            }
            diaatual {
              media {
                value
              }
            }
          }
          tendencia {
            value
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
        senstermica {
          atual {
            value
          }
          historico {
            diaatual {
              media {
                value
              }
            }
            diaanterior {
              media {
                value
              }
            }
          }
          tendencia {
            value
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
        radiacaosolar {
          atual {
            value
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
        temperatura {
          atual {
            value
          }
          historico {
            diaanterior {
              media {
                value
              }
            }
            diaatual {
              media {
                value
              }
              maxima {
                value
              }
              minima {
                value
              }
            }
          }
          tendencia {
            value
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
        umidade {
          atual {
            value
          }
          historico {
            diaanterior {
              media {
                value
              }
            }
            diaatual {
              media {
                value
              }
            }
          }
          tendencia {
            value
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
        vento {
          direcao {
            value
          }
          velocidade_maxima {
            value
          }
          velocidade_media {
            value
          }
          homologacao {
            relacao {
              valido {
                value
              }
            }
          }
        }
      }
      type
      filter {
        relacao {
          tem_chuva_acumulada
          tem_nivel_do_rio
          tem_pressao_atmosferica
          tem_sensacao_termica
          tem_umidade
          tem_vazao_do_rio
          tem_vento
        }
      }
      resource {
        estacao {
          estado {
            manutencao {
              value
            }
          }
        }
      }
    }
    proximaAtualizacaoEm
  }
}"""


def nested(obj, *path):
    for key in path:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def nonnegative(value, upper=1000):
    if type(value) not in (int, float, str):
        return None
    try:
        num = float(value)
        return round(num, 2) if math.isfinite(num) and 0 <= num <= upper else None
    except (TypeError, ValueError):
        return None


def coordinate(value, limit):
    try:
        val = float(value)
        return val if math.isfinite(val) and abs(val) <= limit else None
    except (TypeError, ValueError):
        return None


def distance_km(lat1, lon1, lat2, lon2):
    r1, r2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((r2-r1)/2)**2 + math.cos(r1)*math.cos(r2)*math.sin(math.radians(lon2-lon1)/2)**2
    return 12742 * math.asin(min(1, math.sqrt(a)))


def observed_time(value):
    """Documented tags_data timestamps are Brazilian local time, without offset."""
    try:
        stamp = pd.Timestamp(value)
        if pd.isna(stamp):
            return None
        return stamp.tz_localize(TZ) if stamp.tzinfo is None else stamp.tz_convert(TZ)
    except (ValueError, TypeError, OverflowError):
        return None


def parse_nearby(payload, now=None, radius_km=RADIUS_KM):
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    stations = nested(payload, "data", "tags_data", "qualle_meteorologia")
    if not isinstance(stations, list):
        return {"state": "Resposta incompleta da Defesa Civil", "stations": [], "station_count": 0}
    rows = []
    for item in stations:
        if not isinstance(item, dict):
            continue
        pos = item.get("position")
        lat, lon = coordinate(nested(pos, "latitude"), 90), coordinate(nested(pos, "longitude"), 180)
        if lat is None or lon is None:
            continue
        distance = distance_km(LAT, LON, lat, lon)
        if distance > radius_km:
            continue
        parts = [str(v).strip() for v in (nested(item, "name", "prefix"),
                 nested(item, "name", "general"), nested(item, "name", "local"))
                 if v is not None and str(v).strip()]
        name = " · ".join(dict.fromkeys(parts)) or "Estação sem nome"
        ts = observed_time(item.get("timestamp"))
        age = (now-ts.tz_convert("UTC")).total_seconds()/60 if ts is not None else None
        maintenance = nested(item, "resource", "estacao", "estado", "manutencao", "value")
        homologated = nested(item, "data", "chuva", "homologacao", "relacao", "valido", "value")
        if maintenance is True:
            state = "Em manutenção"
        elif age is None or age < -5 or age > MAX_AGE_MIN:
            state = "Atrasada ou sem horário"
        elif homologated is False:
            state = "Chuva não homologada"
        elif homologated is not True:
            state = "Homologação não informada"
        else:
            state = "Recente e homologada"
        accumulated = nested(item, "data", "chuva", "acumulado")
        measures = {}
        for key, label in (("min005", "rain_5m_mm"), ("h001", "rain_1h_mm"),
                           ("h003", "rain_3h_mm"), ("h024", "rain_24h_mm")):
            measures[label] = (nonnegative(nested(accumulated, key, "value"))
                               if state == "Recente e homologada" else None)
        if state == "Recente e homologada" and all(v is None for v in measures.values()):
            state = "Sem leitura de chuva"
        rows.append({"code": str(item.get("codigo") or "").strip(),
                     "name": name, "distance_km": round(distance, 1),
                     "latitude": lat, "longitude": lon,
                     "observed_local": ts.isoformat() if ts is not None else None,
                     "age_min": round(age, 1) if age is not None else None,
                     "state": state, **measures})
    rows.sort(key=lambda item: item["distance_km"])
    return {"state": "Consulta realizada", "stations": rows[:8],
            "station_count": len(rows), "radius_km": radius_km,
            "source": "Defesa Civil RS - Rede Hidrometeorológica"}


def get_nearby(now=None):
    """Single all-stations public query. Call at most every five minutes."""
    try:
        result = requests.post(URL, json={"query": TAGS_QUERY},
                               timeout=(5, 15), headers={"Accept": "application/json"})
        result.raise_for_status()
        payload = result.json()
        if not isinstance(payload, dict) or payload.get("errors"):
            return {"state": "Consulta recusada pela API", "stations": [], "station_count": 0}
        return parse_nearby(payload, now=now)
    except (requests.RequestException, ValueError, TypeError):
        return {"state": "API indisponível", "stations": [], "station_count": 0}
