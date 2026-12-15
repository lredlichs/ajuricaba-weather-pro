"""CPTEC/INPE WRF 7 km rain at the dashboard's grid point.

WRF accumulates precipitation from the model initialization. Only the
difference between two valid times from the same run matches our display.
"""
from __future__ import annotations

import math
import struct
from datetime import timedelta, timezone

import requests

try:
    import eccodes
except (ImportError, RuntimeError):
    eccodes = None

from engine import LAT, LON

ARCHIVE = "https://dataserver.cptec.inpe.br/dataserver_modelos/wrf/ams_07km/brutos"
HOUR = timedelta(hours=1)
CYCLE = 12 * HOUR
MAX_MESSAGE = 8 * 1024 * 1024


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


def _field_offset(index, slot):
    # GrADS GRIB2 index v3: six 32-bit header values followed by offset/field pairs.
    # See https://sources.debian.org/src/grads/3:2.1.0-2/src/gagmap.c/#L4369
    if len(index) < 24:
        raise ValueError("Índice WRF incompleto.")
    order = "<" if index[0] == 3 else ">"
    version, large, records, times, members, entries = struct.unpack_from(order + "6i", index)
    if (version != 3 or large != 0 or times != 1 or members != 1 or
            not 0 <= slot < records or entries != records * 2 or len(index) != 24 + entries * 4):
        raise ValueError("Formato de índice WRF inesperado.")
    offset, field_number = struct.unpack_from(order + "2i", index, 24 + slot * 8)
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
    message = eccodes.codes_new_from_message(indicator + remainder)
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

