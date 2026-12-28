"""CPTEC/INPE WRF 7 km rain at the dashboard's grid point.

WRF accumulates precipitation from the model initialization. Only the
difference between two valid times from the same run matches our display.
"""
from __future__ import annotations

import math
import struct
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone
from threading import Lock

import pandas as pd
import requests

try:
    import eccodes
except (ImportError, RuntimeError):
    eccodes = None

from engine import LAT, LON, TZ

ARCHIVE = "https://dataserver.cptec.inpe.br/dataserver_modelos/wrf/ams_07km/brutos"
HOUR = timedelta(hours=1)
CYCLE = 12 * HOUR
MAX_MESSAGE = 8 * 1024 * 1024
WRF = "cptec_wrf"
MAX_RUN_AGE = 36 * HOUR
FETCH_WORKERS = 8
DECODE_LOCK = Lock()


def _read(session, url, limit, offset=None):
    headers = {"Accept-Encoding": "identity"}
    if offset is not None:
        headers["Range"] = f"bytes={offset}-{offset + limit - 1}"
    with session.get(url, headers=headers, timeout=(3, 6), stream=True) as response:
        response.raise_for_status()
        if offset is not None:
            expected = f"bytes {offset}-{offset + limit - 1}/"
            if response.status_code != 206 or not response.headers.get("Content-Range", "").startswith(expected):
                raise ValueError("O CPTEC não retornou o intervalo GRIB solicitado.")
        data = bytearray()
        for chunk in response.iter_content(65_536):
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError("Resposta WRF acima do tamanho esperado.")
    if not data or (offset is not None and len(data) != limit):
        raise ValueError("Resposta WRF incompleta ou acima do tamanho esperado.")
    return bytes(data)


def _precipitation_slot(descriptor):
    slot = 0
    in_variables = False
    for line in descriptor.splitlines():
        columns = line.split()
        if not columns:
            continue
        if columns[0].lower() == "vars":
            in_variables = True
        elif columns[0].lower() == "endvars":
            break
        elif in_variables and len(columns) >= 3 and not columns[0].startswith("*"):
            if columns[0] == "APCPsfc" and columns[2] == "0,1,8,1":
                return slot
            slot += max(1, int(columns[1].split(",")[0]))
    raise ValueError("Campo de precipitação total ausente no descritor WRF.")


def _index_header(index):
    # GrADS GRIB2 index v3: six 32-bit header values followed by offset/field pairs.
    # See https://sources.debian.org/src/grads/3:2.1.0-2/src/gagmap.c/#L4369
    if len(index) < 24:
        raise ValueError("Índice WRF incompleto.")
    order = "<" if index[0] == 3 else ">"
    version, large, records, times, members, entries = struct.unpack_from(order + "6i", index)
    if (version != 3 or large != 0 or records < 1 or times < 1 or members != 1 or
            entries != records * times * 2 or len(index) != 24 + entries * 4):
        raise ValueError("Formato de índice WRF inesperado.")
    return order, records, times


def _field_offset(index, slot, step=0):
    order, records, times = _index_header(index)
    if not 0 <= slot < records or not 0 <= step < times:
        raise ValueError("Hora ou campo ausente no índice WRF.")
    offset, field_number = struct.unpack_from(order + "2i", index, 24 + (records * step + slot) * 8)
    if offset < 0 or field_number != 1:
        raise ValueError("Precipitação WRF ausente ou mensagem com vários campos.")
    return offset


def _precipitation_at(session, prefix, slot, cycle, valid):
    url = f"{prefix}_{valid:%Y%m%d%H}.grib2"
    offset = _field_offset(_read(session, url + ".idx", 16_384), slot)
    indicator = _read(session, url, 16, offset)
    size = int.from_bytes(indicator[8:16], "big")
    if indicator[:4] != b"GRIB" or indicator[7] != 2 or not 20 <= size <= MAX_MESSAGE:
        raise ValueError("Mensagem de chuva WRF inesperada.")
    # Fetch only the indexed GRIB2 message, never the continental hourly file.
    remainder = _read(session, url, size - 16, offset + 16)
    return _decode_precipitation(indicator + remainder, cycle, valid)


def _decode_precipitation(data, cycle, valid):
    size = int.from_bytes(data[8:16], "big")
    if data[:4] != b"GRIB" or data[7] != 2 or not 20 <= size <= len(data):
        raise ValueError("Mensagem de chuva WRF incompleta.")
    with DECODE_LOCK:
        message = eccodes.codes_new_from_message(data[:size])
        try:
            def get(key):
                return eccodes.codes_get(message, key)

            if (get("shortName") != "tp" or get("units") != "kg m**-2" or get("stepType") != "accum"
                    or get("stepUnits") != 1 or get("startStep") != 0 or get("endStep") != (valid - cycle) / HOUR
                    or get("dataDate") != int(cycle.strftime("%Y%m%d")) or get("dataTime") != cycle.hour * 100
                    or get("validityDate") != int(valid.strftime("%Y%m%d")) or get("validityTime") != valid.hour * 100):
                raise ValueError("O campo WRF não corresponde ao acumulado da rodada solicitada.")
            point = eccodes.codes_grib_find_nearest(message, LAT, LON % 360)[0]
            value = float(point.value)
            if point.distance > 10 or not math.isfinite(value) or value < 0 or value == get("missingValue"):
                raise ValueError("Precipitação WRF indisponível no ponto de Ajuricaba.")
            # 1 kg/m² of water equals 1 mm.
            return value
        finally:
            eccodes.codes_release(message)


def remaining_rain(start, end):
    """Return (mm, run_utc) for a complete window, or (None, None)."""
    if eccodes is None or start.tzinfo is None or end.tzinfo is None or start >= end:
        return None, None
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if any(value.minute or value.second or value.microsecond for value in (start, end)):
        return None, None
    cycle = start.replace(hour=12 if start.hour >= 12 else 0)
    if cycle == start:
        cycle -= CYCLE

    with requests.Session() as session:
        for run in (cycle, cycle - CYCLE):
            prefix = f"{ARCHIVE}/{run:%Y/%m/%d/%H}/WRF_cpt_07KM_{run:%Y%m%d%H}"
            try:
                slot = _precipitation_slot(_read(session, prefix + ".ctl", 32_768).decode("ascii"))
                first = _precipitation_at(session, prefix, slot, run, start)
                last = _precipitation_at(session, prefix, slot, run, end)
                if last < first - 1e-6:
                    continue
                return max(0.0, last - first), run
            except (requests.RequestException, OSError, ValueError, eccodes.CodesInternalError):
                continue
    return None, None




def _indexed_precipitation(session, prefix, index, slot, run, step):
    order, records, _ = _index_header(index)
    offset = _field_offset(index, slot, step)
    start = 24 + records * step * 8
    end = start + records * 8
    next_offset = min((position for position, _ in struct.iter_unpack(order + "2i", index[start:end])
                       if position > offset), default=None)
    valid = run + step * HOUR
    if next_offset is None or next_offset - offset > MAX_MESSAGE:
        return _precipitation_at(session, prefix, slot, run, valid)
    url = f"{prefix}_{valid:%Y%m%d%H}.grib2"
    return _decode_precipitation(_read(session, url, next_offset - offset, offset), run, valid)


def _finite_accumulation(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _snapshot_run(snapshot, now):
    try:
        run = pd.Timestamp(snapshot["run_utc"])
        collected = pd.Timestamp(snapshot["collected_utc"])
        if run.tzinfo is not None and collected.tzinfo is not None and run <= collected <= now <= run + MAX_RUN_AGE:
            return run
    except (KeyError, ValueError, TypeError, OverflowError):
        pass
    return None


def hourly_rain(snapshot, now):
    """Use consecutive cumulative endpoints from one verified WRF run."""
    run = _snapshot_run(snapshot, pd.Timestamp(now))
    values = snapshot.get("accumulations", {}) if isinstance(snapshot, dict) else {}
    rain = {}
    if run is not None and isinstance(values, dict):
        for key, end in values.items():
            if not isinstance(key, str) or not key.isascii() or not key.isdecimal() or len(key) > 3:
                continue
            step = int(key)
            first = values.get(str(step - 1))
            if step > 0 and _finite_accumulation(first) and _finite_accumulation(end):
                delta = end - first
                if -1e-6 <= delta <= 200:
                    rain[run + step * HOUR] = round(max(0.0, delta), 6)
    return pd.Series(rain, index=pd.DatetimeIndex(list(rain), tz="UTC"), dtype=float, name=WRF).sort_index()


def _reusable_accumulations(snapshot):
    """Discard bad entries and both ends of an impossible hourly difference."""
    raw = snapshot.get("accumulations")
    if not isinstance(raw, dict):
        return {}
    values = {k: v for k, v in raw.items()
              if isinstance(k, str) and k.isascii() and k.isdecimal() and len(k) <= 3
              and str(int(k)) == k and _finite_accumulation(v)}
    suspect = set()
    for key, end in values.items():
        prior = str(int(key) - 1)
        if prior in values and not -1e-6 <= end - values[prior] <= 200:
            suspect.update((prior, key))
    return {k: v for k, v in values.items() if k not in suspect}


def collect_hourly(previous, now=None, attempts=None):
    """Collect at most one usable WRF cycle for the next seven local days.

    Preserve data from a previous cycle if it provides better coverage. Reuse
    successfully decoded steps of the same cycle without fetching them again.
    """
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now).tz_convert("UTC")
    start = now.ceil("h")
    end = (now.tz_convert(TZ).normalize() + pd.DateOffset(days=7)).tz_convert("UTC")
    previous_run = _snapshot_run(previous, now)
    cached = _reusable_accumulations(previous) if previous_run is not None else {}
    best = dict(previous, accumulations=cached) if previous_run is not None else {}
    if attempts is None:
        attempts = []
    if eccodes is None:
        attempts.append({"error": "ecCodes indisponível"})
        return best
    best_count = int(hourly_rain(best, now).loc[start + HOUR:end].count())
    cutoff = now - 4 * HOUR
    newest = cutoff.floor("12h")
    for run in (newest, newest - CYCLE, newest - 2 * CYCLE):
        if now - run > MAX_RUN_AGE:
            break
        report = {"run_utc": run.isoformat()}
        attempts.append(report)
        prefix = f"{ARCHIVE}/{run:%Y/%m/%d/%H}/WRF_cpt_07KM_{run:%Y%m%d%H}"
        try:
            with requests.Session() as session:
                descriptor = _read(session, prefix + ".ctl", 32_768).decode("ascii")
                slot = _precipitation_slot(descriptor)
                index = _read(session, prefix + ".grib2.idx", 512_000)
            _, _, times = _index_header(index)
            first = max(0, int((start - run) / HOUR))
            last = min(times - 1, int((end - run) / HOUR))
            if last - first <= best_count and run < pd.Timestamp(best["run_utc"] if best else newest):
                report["skipped"] = "Horizonte menor que o já disponível"
                continue
            values = dict(cached) if previous_run == run else {}
            steps = [step for step in range(first, last + 1) if str(step) not in values]

            errors = {}
            def fetch_batch(batch):
                results = {}
                with requests.Session() as session:
                    for step in batch:
                        try:
                            value = _indexed_precipitation(session, prefix, index, slot, run, step)
                            if _finite_accumulation(value):
                                results[str(step)] = value
                        except (requests.RequestException, OSError, ValueError, eccodes.CodesInternalError) as exc:
                            errors[step] = str(exc)[:180]
                return results

            if steps:
                workers = min(len(steps), FETCH_WORKERS)
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for batch in pool.map(fetch_batch, (steps[n::workers] for n in range(workers))):
                        values.update(batch)
                # Retry only isolated missing endpoints, never an entire failed run.
                absent = [n for n in steps if str(n) not in values]
                if 0 < len(absent) <= 8:
                    report["retried_steps"] = absent
                    values.update(fetch_batch(absent))
                report["missing_steps"] = [n for n in absent if str(n) not in values]
                if errors:
                    report["sample_error"] = errors[min(errors)]
            candidate = {"run_utc": run.isoformat(), "collected_utc": now.isoformat(), "accumulations": values}
            count = int(hourly_rain(candidate, now).loc[start + HOUR:end].count())
            report["valid_hours"] = count
            if count and (count > best_count or (count == best_count and run >= pd.Timestamp(best["run_utc"]))):
                best, best_count = candidate, count
                if count == int((end - start) / HOUR):
                    return best
        except (requests.RequestException, OSError, ValueError) as exc:
            report["error"] = str(exc)[:180]
            continue
    return best
