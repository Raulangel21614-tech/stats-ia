"""Cliente HTTP con reintentos, límite de ritmo por host y User-Agent genérico (copiado de Parley)."""
from __future__ import annotations

import threading
import time
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_session: requests.Session | None = None
_last_call: dict[str, float] = {}
_lock = threading.Lock()
# Intervalo mínimo entre llamadas por host (segundos): respeta a las fuentes gratuitas.
_min_interval = {"api.elections.kalshi.com": 1 / 8, "site.api.espn.com": 0.25, "github.com": 0.5}


class SourceError(Exception):
    """Error de una fuente externa."""


def session() -> requests.Session:
    global _session
    if _session is None:
        s = requests.Session()
        retry = Retry(total=4, backoff_factor=1.5, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=("GET",), respect_retry_after_header=True)
        s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
        s.headers.update({"User-Agent": "stats-ia/0.1 (open-source sports research)"})
        _session = s
    return _session


def _throttle(url: str) -> None:
    host = urlparse(url).netloc
    with _lock:
        wait = _last_call.get(host, 0) + _min_interval.get(host, 0.1) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call[host] = time.monotonic()


def get(url: str, params: dict | None = None, timeout: int = 30) -> requests.Response:
    _throttle(url)
    try:
        r = session().get(url, params=params, timeout=timeout)
    except requests.RequestException as e:
        raise SourceError(f"{urlparse(url).netloc}: {e.__class__.__name__}") from e
    if r.status_code >= 400:
        raise SourceError(f"{urlparse(url).netloc}: HTTP {r.status_code}")
    return r


def get_json(url: str, params: dict | None = None, timeout: int = 30) -> dict:
    try:
        return get(url, params, timeout=timeout).json()
    except ValueError as e:
        raise SourceError(f"{urlparse(url).netloc}: respuesta no es JSON") from e
