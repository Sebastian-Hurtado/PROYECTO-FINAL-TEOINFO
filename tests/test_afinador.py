import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from aiohttp.test_utils import TestClient, TestServer
import numpy as np
from scipy.io import wavfile

from afinador.controles import control_wav
from afinador.dsp import (
    EXPERIMENT_RATE, WINDOWS, Audio, InputError, compare_windows, experiment_wav,
    note_frequency, read_wav, segment, write_wav,
)
from afinador.experimento import SLOTS, ConflictError, Store, measurement_rows, paired_summary, summarize, timbre
from afinador.servidor import create_app


class DspTests(unittest.TestCase):
    def compare(self, name):
        audio = read_wav(control_wav(name))
        return compare_windows(audio, len(audio.samples) // 2)

    def test_la4_y_resolucion(self):
        results = self.compare("tono_la4")
        for size in WINDOWS:
            result = results[str(size)]
            with self.subTest(size=size):
                self.assertEqual(result["pitch"]["note"], "La4")
                self.assertAlmostEqual(result["bin_hz"], 44100 / size)
                self.assertLessEqual(abs(result["pitch"]["frequency_hz"] - 440), result["bin_hz"] / 2)
                self.assertEqual(result["stop"] - result["start"], size)
        self.assertEqual(results["8192"]["start"] + results["8192"]["stop"],
                         results["32768"]["start"] + results["32768"]["stop"])

    def test_signo_silencio_y_octava(self):
        grave, agudo, silencio, octava = map(self.compare, ("la4_grave", "la4_agudo", "silencio", "error_octava"))
        for size in map(str, WINDOWS):
            with self.subTest(size=size):
                self.assertLess(grave[size]["pitch"]["cents"], 0)
                self.assertGreater(agudo[size]["pitch"]["cents"], 0)
                self.assertEqual(grave[size]["pitch"]["note"], "La4")
                self.assertEqual(agudo[size]["pitch"]["note"], "La4")
                self.assertEqual(silencio[size]["status"], "silencio")
                self.assertIsNone(silencio[size]["pitch"])
                self.assertEqual(octava[size]["pitch"]["note"], "La4")

    def test_wav_muestras_insuficientes_y_datos_invalidos(self):
        audio = read_wav(control_wav("tono_la4"))
        short = segment(audio, 66150, 8192)
        windows = compare_windows(short, 4096)
        self.assertEqual(windows["8192"]["status"], "ok")
        self.assertEqual(windows["32768"]["status"], "muestras_insuficientes")
        with self.assertRaises(InputError):
            segment(short, 4096, 32768)
        with self.assertRaises(InputError):
            experiment_wav(write_wav(short), None)
        for corrupt in (b"", b"RIFF", b"esto no es un WAV"):
            with self.assertRaises(InputError):
                read_wav(corrupt)

    def test_recorte_canonico_estereo_48000(self):
        rate = 48000
        time = np.arange(rate * 5) / rate
        tone = np.sin(2 * np.pi * 440 * time)
        buffer = io.BytesIO()
        wavfile.write(buffer, rate, np.column_stack((tone * 0.3, tone * 0.4)).astype(np.float32))
        data, audio, center = experiment_wav(buffer.getvalue(), rate * 4)
        stored_rate, pcm = wavfile.read(io.BytesIO(data))
        self.assertEqual((stored_rate, pcm.dtype, pcm.shape), (EXPERIMENT_RATE, np.dtype("int16"), (132300,)))
        self.assertEqual(center, 2 * EXPERIMENT_RATE)
        self.assertEqual(compare_windows(audio, center)["32768"]["pitch"]["note"], "La4")


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "pruebas.sqlite3")
        self.store.initialize()
        self.slot = SLOTS["guitarra-la3-1"]

    def test_estado_inicial_y_referencias_parciales(self):
        rows = measurement_rows(self.store.all())
        self.assertEqual(len(rows), 40)
        self.assertTrue(all(row["estado_comparacion"] == "falta_wav" for row in rows))
        self.store.save_audio(self.slot, control_wav("error_octava"), None, "control.wav", "archivo", 0)
        self.store.save_references(self.slot, {"8192": 220.0}, [{"hz": 220.0}, None, None], 1)
        self.assertIsNone(self.store.get(self.slot).phone_hz)
        self.assertEqual(sum(group["comparaciones"] for group in summarize(measurement_rows(self.store.all()))), 0)

    def test_mediana_error_octava_armonicos_y_version(self):
        self.store.save_audio(self.slot, control_wav("error_octava"), None, "control.wav", "archivo", 0)
        phone = [{"hz": 219.5}, {"name": "La", "octave": 3, "cents": 0}, {"hz": 221.3}]
        self.store.save_references(self.slot, {"8192": 220, "32768": 220}, phone, 1)
        take = self.store.get(self.slot)
        self.assertEqual(take.phone_hz, note_frequency(57))
        rows = measurement_rows(self.store.all())
        match = [row for row in rows if row["toma"] == self.slot.key]
        self.assertEqual([row["confusion_octava"] for row in match], [True, False, True, False])
        self.assertGreater(match[0]["error_absoluto_cents"], 1200)
        self.assertAlmostEqual(match[1]["error_absoluto_cents"], 0)
        self.assertEqual(sum(group["pares"] for group in paired_summary(rows)), 2)

        guitar, piano = timbre(self.store.all(include_wav=True), {})
        self.assertEqual(len(guitar["points"]), 4)
        self.assertEqual(guitar["points"][0]["relative_amplitude"], 1)
        self.assertGreater(guitar["points"][1]["relative_amplitude"], 2.5)
        self.assertEqual(piano["points"], [])

        self.store.save_center(self.slot, take.center + 1, 2)
        newer = self.store.get(self.slot)
        self.assertEqual(newer.phone_hz, 220)
        self.assertEqual(newer.audacity, {})
        with self.assertRaises(ConflictError):
            self.store.save_references(self.slot, {}, phone, 2)
        self.assertEqual(self.store.get(self.slot).version, 3)

    def test_reemplazo_elimina_lecturas_del_audio_anterior(self):
        wav = control_wav("tono_la4")
        self.store.save_audio(self.slot, wav, None, "primero.wav", "archivo", 0)
        self.store.save_references(self.slot, {"8192": 440}, [{"hz": 440}] * 3, 1)
        with self.assertRaises(ConflictError):
            self.store.save_audio(self.slot, wav, None, "segundo.wav", "archivo", 0)
        self.store.save_audio(self.slot, wav, None, "segundo.wav", "micrófono", 2)
        take = self.store.get(self.slot)
        self.assertEqual((take.version, take.filename), (3, "segundo.wav"))
        self.assertEqual(take.audacity, {})
        self.assertEqual(take.phone, [None] * 3)


class HttpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client = TestClient(TestServer(create_app(Path(folder.name) / "pruebas.sqlite3")))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def test_analisis_descargas_y_exportacion(self):
        wav = control_wav("tono_la4")
        response = await self.client.post("/api/wav/analizar", data=b"RIFF")
        self.assertEqual(response.status, 400)
        self.assertIn("No se pudo leer", (await response.json())["error"])
        response = await self.client.post("/api/wav/analizar", data=wav)
        data = await response.json()
        self.assertEqual(data["windows"]["32768"]["pitch"]["note"], "La4")

        slot = "/api/tomas/piano-la4-1"
        response = await self.client.put(f"{slot}/audio", data=wav)
        self.assertEqual(response.status, 200)
        response = await self.client.put(f"{slot}/referencias", json={
            "version": 1, "audacity": {"8192": 440.0, "32768": 440.0}, "phone": [{"hz": 440}] * 3,
        })
        self.assertEqual(response.status, 200)
        legacy = "/api/tomas/piano-la4-2"
        response = await self.client.put(f"{legacy}/audio", data=wav)
        self.assertEqual(response.status, 200)
        response = await self.client.put(f"{legacy}/referencias", json={
            "version": 1, "audacity": {"8192": 440.0, "32768": 440.0}, "phone": [{"hz": 440}] * 3,
        })
        self.assertEqual(response.status, 200)
        response = await self.client.get(f"{legacy}/wav")
        self.assertEqual(response.status, 200)
        self.assertEqual(read_wav(await response.read()).rate, EXPERIMENT_RATE)

        response = await self.client.get("/api/configuracion")
        slots = (await response.json())["slots"]
        self.assertEqual(len(slots), 10)
        self.assertEqual({entry["repetition"] for entry in slots}, {1})
        response = await self.client.get("/api/tomas")
        registry = await response.json()
        self.assertEqual([entry["id"] for entry in registry["tomas"]], [entry["id"] for entry in slots])
        self.assertEqual(registry["lecturas_audacity_previstas"], 20)
        self.assertEqual((registry["comparaciones"], registry["comparaciones_previstas"]), (4, 40))
        for size in WINDOWS:
            response = await self.client.get(f"{slot}/segmento/{size}?version=2")
            rate, values = wavfile.read(io.BytesIO(await response.read()))
            self.assertEqual((rate, len(values)), (44100, size))
            response = await self.client.post(f"/api/wav/segmento/{size}?centro=66150", data=wav)
            self.assertEqual(len(read_wav(await response.read()).samples), size)

        response = await self.client.get("/api/exportar/experimento.zip")
        with ZipFile(io.BytesIO(await response.read())) as archive:
            rows = list(csv.DictReader(io.StringIO(archive.read("mediciones.csv").decode("utf-8-sig"))))
            self.assertEqual(len(rows), 40)
            self.assertEqual(sum(row["estado_comparacion"] == "completa" for row in rows), 4)
            self.assertIn("wav/piano-la4-1.wav", archive.namelist())
            self.assertFalse(any("piano-la4-2" in entry for entry in archive.namelist()))
            self.assertTrue(archive.read("graficas/errores.png").startswith(b"\x89PNG"))
            self.assertTrue(archive.read("graficas/armonicos.png").startswith(b"\x89PNG"))

    async def test_websocket_usa_tasa_real_y_ventana_8192(self):
        rate = 48000
        signal = (0.5 * np.sin(2 * np.pi * 440 * np.arange(8192) / rate)).astype("<f4")
        async with self.client.ws_connect("/ws/afinar") as socket:
            await socket.send_json({"rate": rate})
            self.assertEqual((await socket.receive_json(timeout=2))["rate"], rate)
            for block in np.split(signal, 8):
                await socket.send_bytes(block.tobytes())
            result = await socket.receive_json(timeout=2)
        self.assertEqual(result["pitch"]["note"], "La4")
        self.assertEqual((result["size"], result["bin_hz"]), (8192, rate / 8192))

    async def test_grafica_de_armonicos_de_las_tomas_del_experimento(self):
        rate = EXPERIMENT_RATE
        time = np.arange(3 * rate) / rate
        piano = write_wav(Audio(0.55 * np.sin(2 * np.pi * 220 * time) + 0.11 * np.sin(2 * np.pi * 440 * time), rate))
        for name, data in [("guitarra-la3-1", control_wav("error_octava")), ("piano-la3-1", piano)]:
            route = f"/api/tomas/{name}"
            response = await self.client.put(f"{route}/audio", data=data)
            self.assertEqual(response.status, 200)
            response = await self.client.put(f"{route}/referencias", json={
                "version": 1, "audacity": {}, "phone": [{"hz": 220}] * 3,
            })
            self.assertEqual(response.status, 200)

        response = await self.client.get("/api/resultados")
        guitar, piano = (await response.json())["harmonics"]
        self.assertEqual((guitar["repetition"], piano["repetition"]), (1, 1))
        self.assertEqual([len(guitar["points"]), len(piano["points"])], [4, 4])
        self.assertLess(piano["points"][1]["relative_amplitude"], 0.3)
        self.assertGreater(guitar["points"][1]["relative_amplitude"], 2.5)
        response = await self.client.get("/api/exportar/armonicos.png?guitarra=1&piano=1")
        self.assertTrue((await response.read()).startswith(b"\x89PNG"))
        response = await self.client.get("/api/exportar/armonicos.png?piano=2")
        self.assertEqual(response.status, 400)
