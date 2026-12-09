import asyncio
import json
from pathlib import Path

from aiohttp import WSMsgType, web
import numpy as np

from .controles import CONTROLS, control_wav
from .dsp import (
    EXPERIMENT_RATE, LIVE_WINDOW, NOTE_NAMES, WINDOWS, Audio, InputError, describe_audio,
    check_center, measure, read_wav, segment, write_wav,
)
from .experimento import (
    EXPERIMENT_SLOTS, SOURCES, SLOTS, ConflictError, Store, measurement_rows, paired_summary, summarize, timbre,
)
from .exportacion import csv_bytes, draw_errors, draw_harmonics, experiment_zip, plot_png


STATIC = Path(__file__).with_name("static")
MAX_BYTES = 24 * 1024 * 1024
MAX_PCM_MESSAGE = 32 * 1024
DB = web.AppKey("store", Store)
routes = web.RouteTableDef()


@web.middleware
async def local_error_handling(request: web.Request, handler):
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        return web.json_response({"error": "Abre el afinador desde localhost."}, status=403)
    origin = request.headers.get("Origin")
    if origin and origin != f"{request.scheme}://{request.host}":
        return web.json_response({"error": "La solicitud debe venir de esta aplicación local."}, status=403)
    try:
        response = await handler(request)
    except InputError as exc:
        response = web.json_response({"error": str(exc)}, status=400)
    except ConflictError:
        response = web.json_response({"error": "La toma cambió. Vuelve a abrirla antes de guardar."}, status=409)
    except web.HTTPRequestEntityTooLarge:
        response = web.json_response({"error": "El WAV supera el límite de 24 MiB."}, status=413)
    except web.HTTPNotFound as exc:
        response = web.json_response({"error": exc.reason}, status=404)
    if not response.prepared:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Permissions-Policy"] = "microphone=(self)"
        response.headers["Cache-Control"] = "no-cache" if request.path.startswith("/static/") else "no-store"
    return response


def integer(value: object, label: str, *, minimum=0, maximum=MAX_BYTES) -> int:
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 10:
        value = int(value)
    if type(value) is not int or not minimum <= value <= maximum:
        raise InputError(f"El valor de {label} debe ser un entero entre {minimum} y {maximum}.")
    return value


def optional_center(request: web.Request) -> int | None:
    value = request.query.get("centro")
    return integer(value, "centro") if value is not None else None


def window_size(value: str) -> int:
    size = integer(value, "ventana")
    if size not in WINDOWS:
        raise InputError("La ventana debe tener 8192 o 32 768 muestras.")
    return size


async def object_body(request: web.Request) -> dict:
    try:
        value = await request.json()
    except (UnicodeError, ValueError) as exc:
        raise InputError("El formulario contiene datos no válidos.") from exc
    if not isinstance(value, dict):
        raise InputError("No se pudo leer el formulario.")
    return value


def lookup_slot(request: web.Request):
    slot = SLOTS.get(request.match_info["slot"])
    if slot is None:
        raise web.HTTPNotFound(reason="Esa toma no existe en el diseño del experimento.")
    return slot


async def saved_take(request: web.Request):
    slot = lookup_slot(request)
    take = await asyncio.to_thread(request.app[DB].get, slot)
    if take is None:
        raise web.HTTPNotFound(reason="Esta toma todavía no tiene un WAV guardado.")
    return take


def download(body: bytes, content_type: str, name: str, *, inline: bool = False) -> web.Response:
    disposition = "inline" if inline else "attachment"
    return web.Response(body=body, content_type=content_type, headers={"Content-Disposition": f'{disposition}; filename="{name}"'})


@routes.get("/")
async def home(request: web.Request):
    return web.FileResponse(STATIC / "index.html")


@routes.get("/api/configuracion")
async def configuration(request: web.Request):
    return web.json_response({
        "controls": CONTROLS, "note_names": NOTE_NAMES, "slots": [slot.describe() for slot in EXPERIMENT_SLOTS.values()],
        "rate": EXPERIMENT_RATE, "windows": WINDOWS,
    })


@routes.get("/api/controles/{name}")
async def control(request: web.Request):
    name = request.match_info["name"]
    if name not in CONTROLS:
        raise web.HTTPNotFound(reason="No se encontró el tono de control.")
    data = await asyncio.to_thread(control_wav, name)
    return download(data, "audio/wav", f"{name}.wav")


@routes.post("/api/wav/analizar")
async def analyze_wav(request: web.Request):
    center = optional_center(request)
    data = await request.read()
    return web.json_response(await asyncio.to_thread(lambda: describe_audio(read_wav(data), center)))


@routes.post("/api/wav/escuchar")
async def listen_wav(request: web.Request):
    data = await request.read()
    wav = await asyncio.to_thread(lambda: write_wav(read_wav(data)))
    return download(wav, "audio/wav", "audio.wav", inline=True)


def wav_excerpt(data: bytes, center: int | None, size: int) -> bytes:
    audio = read_wav(data)
    return write_wav(segment(audio, check_center(audio, center), size))


@routes.post("/api/wav/segmento/{size}")
async def analyze_segment(request: web.Request):
    size = window_size(request.match_info["size"])
    body = await asyncio.to_thread(wav_excerpt, await request.read(), optional_center(request), size)
    return download(body, "audio/wav", f"segmento-{size}.wav")


@routes.get("/api/tomas")
async def list_takes(request: web.Request):
    takes = await asyncio.to_thread(request.app[DB].all)
    rows = measurement_rows(takes)
    return web.json_response({
        "tomas": [takes[key].describe() if key in takes else slot.describe() for key, slot in EXPERIMENT_SLOTS.items()],
        "lecturas_audacity_previstas": len(EXPERIMENT_SLOTS) * len(WINDOWS),
        "comparaciones": sum(row["estado_comparacion"] == "completa" for row in rows),
        "comparaciones_previstas": len(rows),
    })


@routes.get("/api/tomas/{slot}")
async def take_detail(request: web.Request):
    take = await saved_take(request)
    data = take.describe(detail=True)
    data["audio"] = await asyncio.to_thread(lambda: describe_audio(read_wav(take.wav), take.center))
    return web.json_response(data)


@routes.put("/api/tomas/{slot}/audio")
async def save_audio(request: web.Request):
    slot = lookup_slot(request)
    version = integer(request.query.get("version", "0"), "versión")
    filename = (request.query.get("nombre") or f"{slot.key}.wav")[:180]
    origin = request.query.get("origen", "archivo")
    if origin not in ("archivo", "micrófono"):
        raise InputError("Usa una grabación del micrófono o un archivo WAV del experimento.")
    await asyncio.to_thread(request.app[DB].save_audio, slot, await request.read(), optional_center(request), filename, origin, version)
    return web.json_response({"id": slot.key})


@routes.put("/api/tomas/{slot}/centro")
async def save_center(request: web.Request):
    slot = lookup_slot(request)
    body = await object_body(request)
    center = integer(body.get("center"), "centro")
    version = integer(body.get("version"), "versión", minimum=1)
    await asyncio.to_thread(request.app[DB].save_center, slot, center, version)
    return web.json_response({"id": slot.key})


@routes.put("/api/tomas/{slot}/referencias")
async def save_references(request: web.Request):
    slot = lookup_slot(request)
    body = await object_body(request)
    version = integer(body.get("version"), "versión", minimum=1)
    await asyncio.to_thread(request.app[DB].save_references, slot, body.get("audacity"), body.get("phone"), version)
    return web.json_response({"id": slot.key})


@routes.get("/api/tomas/{slot}/wav")
async def take_wav(request: web.Request):
    take = await saved_take(request)
    return download(take.wav, "audio/wav", f"{take.slot.key}.wav", inline=request.query.get("descarga") != "1")


@routes.get("/api/tomas/{slot}/segmento/{size}")
async def take_segment(request: web.Request):
    take = await saved_take(request)
    version = request.query.get("version")
    if version is not None and integer(version, "versión", minimum=1) != take.version:
        raise ConflictError
    size = window_size(request.match_info["size"])
    body = await asyncio.to_thread(wav_excerpt, take.wav, take.center, size)
    return download(body, "audio/wav", f"{take.slot.key}-{size}.wav")


def harm_choices(request: web.Request) -> dict[str, int]:
    return {source: integer(request.query[source], "toma de La3", minimum=1, maximum=3)
            for source in SOURCES if source in request.query}


@routes.get("/api/resultados")
async def results(request: web.Request):
    takes = await asyncio.to_thread(request.app[DB].all, include_wav=True)
    rows = measurement_rows(takes)
    series = await asyncio.to_thread(timbre, takes, harm_choices(request))
    return web.json_response({
        "valid": sum(row["estado_comparacion"] == "completa" for row in rows),
        "planned": len(rows), "summary": summarize(rows), "paired": paired_summary(rows), "harmonics": series,
    })


@routes.get("/api/exportar/mediciones.csv")
async def csv_download(request: web.Request):
    takes = await asyncio.to_thread(request.app[DB].all)
    return download(csv_bytes(measurement_rows(takes)), "text/csv", "mediciones-afinador.csv")


@routes.get("/api/exportar/{chart:errores|armonicos}.png")
async def chart_download(request: web.Request):
    name = request.match_info["chart"]
    takes = await asyncio.to_thread(request.app[DB].all, include_wav=name == "armonicos")
    if name == "armonicos":
        series = await asyncio.to_thread(timbre, takes, harm_choices(request))
        body = await asyncio.to_thread(plot_png, draw_harmonics, series)
    else:
        body = await asyncio.to_thread(plot_png, draw_errors, summarize(measurement_rows(takes)))
    return download(body, "image/png", f"{name}-afinador.png")


@routes.get("/api/exportar/experimento.zip")
async def zip_download(request: web.Request):
    takes = await asyncio.to_thread(request.app[DB].all, include_wav=True)
    body = await asyncio.to_thread(experiment_zip, takes, harm_choices(request))
    return download(body, "application/zip", "experimento-afinador.zip")


@routes.get("/ws/afinar")
async def live(request: web.Request):
    socket = web.WebSocketResponse(max_msg_size=MAX_PCM_MESSAGE, heartbeat=15)
    await socket.prepare(request)
    rate = None
    hop = 0
    rolling = np.empty(0, dtype=np.float32)
    since = 0
    try:
        async for message in socket:
            if rate is None:
                if message.type != WSMsgType.TEXT:
                    raise InputError("Falta la tasa de muestreo del micrófono.")
                config = json.loads(message.data)
                if not isinstance(config, dict):
                    raise InputError("La configuración del micrófono no es válida.")
                rate = integer(config.get("rate"), "tasa de muestreo", minimum=8000, maximum=192000)
                hop = round(rate * 0.15)
                await socket.send_json({"type": "ready", "rate": rate, "window": LIVE_WINDOW})
            elif message.type == WSMsgType.BINARY:
                if len(message.data) % 4 or not message.data:
                    raise InputError("Las muestras del micrófono no se pudieron leer.")
                pcm = np.frombuffer(message.data, dtype="<f4")
                if not np.all(np.isfinite(pcm)):
                    raise InputError("El micrófono envió muestras no válidas.")
                rolling = np.concatenate((rolling, pcm.clip(-1, 1)))[-LIVE_WINDOW:]
                since += len(pcm)
                if len(rolling) == LIVE_WINDOW and since >= hop:
                    await socket.send_json({"type": "pitch", **measure(Audio(rolling, rate))})
                    since %= hop
    except (InputError, json.JSONDecodeError) as exc:
        await socket.send_json({"type": "error", "error": str(exc) if isinstance(exc, InputError) else "Configuración de audio inválida."})
    finally:
        await socket.close()
    return socket


def create_app(database: Path) -> web.Application:
    store = Store(database)
    store.initialize()
    app = web.Application(client_max_size=MAX_BYTES, middlewares=[local_error_handling])
    app[DB] = store
    app.router.add_routes(routes)
    app.router.add_static("/static", STATIC)
    return app
