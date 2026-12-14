import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any, Dict, List, Optional, Tuple
from google import genai
from google.genai import errors, types
from core.config import MODELOS_OPERATIVOS, TIMEOUT_GEMINI_SEG

_LOCK = threading.Lock()
_COOLDOWN: Dict[str, float] = {}
_STATS = {"llamadas": 0, "tokens_in": 0, "tokens_out": 0}


def obtener_api_keys() -> List[str]:
    pares: List[Tuple[int, str]] = []
    for k, v in os.environ.items():
        val = str(v or "").strip()
        if not val:
            continue
        if k == "GEMINI_API_KEY":
            pares.append((1, val))
        elif re.fullmatch(r"GEMINI_API_KEY_\d+", k):
            pares.append((int(k.split("_")[-1]), val))
    pares.sort(key=lambda x: x[0])
    keys = [v for _, v in pares]
    for extra in re.split(r"[,;\s]+", os.getenv("GEMINI_API_KEYS", "")):
        if extra.strip():
            keys.append(extra.strip())
    return list(dict.fromkeys(keys))


def estadisticas_gemini() -> Dict[str, int]:
    with _LOCK:
        return dict(_STATS)


def _llamar_sync(api_key: str, modelo: str, prompt: str, schema_cls: Any = None) -> str:
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=TIMEOUT_GEMINI_SEG * 1000),
    )
    cfg: Dict[str, Any] = {"temperature": 0.15}
    if schema_cls is not None:
        cfg["response_mime_type"] = "application/json"
        cfg["response_schema"] = schema_cls

    resp = client.models.generate_content(
        model=modelo,
        contents=prompt,
        config=types.GenerateContentConfig(**cfg),
    )
    meta = getattr(resp, "usage_metadata", None)
    if meta:
        with _LOCK:
            _STATS["llamadas"] += 1
            _STATS["tokens_in"] += int(getattr(meta, "prompt_token_count", 0) or 0)
            _STATS["tokens_out"] += int(getattr(meta, "candidates_token_count", 0) or 0)
    return resp.text or ""


def consultar_gemini(prompt: str, schema_cls: Any = None) -> Tuple[str, str]:
    keys = obtener_api_keys()
    if not keys:
        raise RuntimeError("Falta GEMINI_API_KEY en los Secrets del repositorio.")

    ahora = time.monotonic()
    ordenadas = sorted(keys, key=lambda k: 0 if _COOLDOWN.get(k, 0.0) <= ahora else 1)
    ultimo_err: Optional[Exception] = None

    for key in ordenadas:
        idx = keys.index(key) + 1
        for modelo in MODELOS_OPERATIVOS:
            try:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    fut = pool.submit(_llamar_sync, key, modelo, prompt, schema_cls)
                    texto = fut.result(timeout=TIMEOUT_GEMINI_SEG)
                return texto, f"{modelo} (Key #{idx}/{len(keys)})"
            except FuturesTimeoutError:
                ultimo_err = TimeoutError(f"Timeout {TIMEOUT_GEMINI_SEG}s en {modelo}")
            except (errors.ClientError, errors.ServerError, Exception) as err:
                ultimo_err = err
                msg = str(err)
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    with _LOCK:
                        _COOLDOWN[key] = time.monotonic() + 65.0
                    break
                time.sleep(1.5)

    raise RuntimeError(f"Gemini falló tras rotar modelos/keys: {ultimo_err}")
