"""Single forecast point, importable before Actions installs dependencies."""

LAT, LON, ELEV = -28.2585, -53.6974, 345
LOCATION = {
    "station": "SIMAGRORS064-FETAG-LINHA 26",
    "lat": LAT, "lon": LON, "elevation": ELEV,
    "elevation_estimated": True,
    "source": "https://www.estacoesrs.com/840/detalhes",
}


def current_site(snapshot):
    return isinstance(snapshot, dict) and snapshot.get("location") == LOCATION
