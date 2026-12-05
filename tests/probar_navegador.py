"""Prueba integral en Chrome con un micrófono simulado y una base temporal."""

import argparse
import asyncio
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright, expect
from scipy.io import wavfile

from afinador.controles import control_wav
from afinador.servidor import create_app


async def download(page, button):
    async with page.expect_download() as pending:
        await button.click()
    return Path(await (await pending.value).path()).read_bytes()


async def check_app(captures: Path | None) -> None:
    if captures:
        captures.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        files = Path(folder)
        tone = files / "microfono.wav"
        tone.write_bytes(control_wav("tono_la4"))
        app = create_app(files / "pruebas.sqlite3")
        async with TestServer(app) as server, async_playwright() as playwright:
            browser = await playwright.chromium.launch(channel="chrome", args=[
                "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={tone}",
            ])
            context = await browser.new_context(permissions=["microphone"], viewport={"width": 1440, "height": 960})
            page = await context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.add_init_script("""
                if (navigator.mediaDevices) {
                    const getAudio = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
                    navigator.mediaDevices.getUserMedia = async (...args) => {
                        const stream = await getAudio(...args);
                        window.testAudioTrack = stream.getAudioTracks()[0];
                        return stream;
                    };
                }
            """)
            await page.goto(str(server.make_url("/")))
            await expect(page.get_by_role("heading", name="Afinador en vivo")).to_be_visible()
            await page.get_by_role("button", name="Activar micrófono").click()
            await expect(page.locator("#live-note")).to_have_text("La", timeout=12000)
            await expect(page.locator("#live-octave")).to_have_text("4")
            if captures:
                await page.screenshot(path=captures / "en-vivo.png", full_page=True)
            await page.get_by_role("button", name="Detener", exact=True).click()
            await expect(page.locator("#live-badge")).to_have_text("Micrófono apagado")
            assert await page.evaluate("window.testAudioTrack.readyState === 'ended'")

            await page.get_by_role("button", name="Activar micrófono").click()
            await expect(page.locator("#live-note")).to_have_text("La")
            await page.get_by_role("button", name="Grabar 3 segundos").click()
            await expect(page.locator("#wav-inspector")).to_be_visible(timeout=12000)
            await expect(page.locator("#wav-metadata")).to_contain_text("3,00 s")
            assert await page.evaluate("window.testAudioTrack.readyState === 'ended'")
            await page.wait_for_function("document.querySelector('#wav-player').readyState >= 1")
            await expect(page.locator("#wav-windows .window-pitch").first).to_contain_text("La4")
            await page.locator("#wav-center").press("ArrowRight")
            await expect(page.locator("#wav-windows button").first).to_be_enabled()

            for size, label in ((8192, "8192"), (32768, "32 768")):
                data = await download(page, page.get_by_role("button", name=f"Descargar recorte de {label} muestras", exact=True))
                assert len(wavfile.read(io.BytesIO(data))[1]) == size
            image = await download(page, page.get_by_role("button", name="Descargar PNG", exact=True))
            assert image.startswith(b"\x89PNG")
            if captures:
                await page.screenshot(path=captures / "analizar-wav.png", full_page=True)

            await page.locator("#wav-slot").select_option("piano-la4-1")
            await page.get_by_role("button", name="Guardar toma", exact=True).click()
            await expect(page.locator("#take-heading")).to_have_text("Piano · La4 · toma 1")
            await expect(page.locator("#take-known")).to_be_visible()
            await page.locator("#audacity-short").fill("440,16")
            await page.locator("#audacity-long").fill("440,04")
            phones = page.locator(".phone-row")
            await phones.nth(0).locator(".phone-hz input").fill("439,95")
            await phones.nth(1).locator(".phone-mode").select_option("note")
            await phones.nth(1).locator(".phone-name").select_option("La")
            await phones.nth(1).locator(".phone-octave").fill("4")
            await phones.nth(1).locator(".phone-cents").fill("0")
            await phones.nth(2).locator(".phone-hz input").fill("440,05")
            await page.get_by_role("button", name="Guardar lecturas").click()
            await expect(page.locator("#phone-median")).to_have_text("Mediana · 440,00 Hz")
            if captures:
                await page.screenshot(path=captures / "toma.png", full_page=True)

            await page.get_by_role("link", name="Resultados", exact=True).click()
            await expect(page.locator("#result-progress")).to_have_text("4 de 120 comparaciones completas.")
            csv_data = await download(page, page.get_by_role("link", name="Descargar CSV"))
            assert len(list(csv.DictReader(io.StringIO(csv_data.decode("utf-8-sig"))))) == 120
            zip_data = await download(page, page.get_by_role("button", name="Exportar ZIP"))
            with ZipFile(io.BytesIO(zip_data)) as archive:
                rate, samples = wavfile.read(io.BytesIO(archive.read("wav/piano-la4-1.wav")))
                assert (rate, samples.shape, str(samples.dtype)) == (44100, (132300,), "int16")
                assert len(wavfile.read(io.BytesIO(archive.read("recortes/piano-la4-1-32768.wav")))[1]) == 32768
                assert archive.read("graficas/errores.png").startswith(b"\x89PNG")
                assert archive.read("graficas/armonicos.png").startswith(b"\x89PNG")
            if captures:
                await page.screenshot(path=captures / "resultados.png", full_page=True)

            await page.get_by_role("link", name="Tomas", exact=True).click()
            await page.locator("#take-center").press("ArrowRight")
            page.once("dialog", lambda dialog: asyncio.create_task(dialog.accept()))
            await page.get_by_role("button", name="Aplicar centro", exact=True).click()
            await expect(page.locator("#center-message")).to_contain_text("Centro actualizado")
            await expect(page.locator("#audacity-short")).to_have_value("")
            await expect(page.locator("#phone-median")).to_have_text("Mediana · 440,00 Hz")
            await page.get_by_role("button", name="Todas las tomas", exact=False).click()
            await expect(page.locator("#take-rows tr")).to_have_count(30)
            if captures:
                await page.screenshot(path=captures / "tomas.png", full_page=False)

            await page.get_by_role("link", name="Analizar WAV", exact=True).click()
            await page.locator("#wav-file").set_input_files({"name": "ilegible.wav", "mimeType": "audio/wav", "buffer": b"RIFF"})
            await expect(page.locator("#wav-message")).to_contain_text("No se pudo leer")
            async with page.expect_file_chooser() as pending_file:
                await page.get_by_role("button", name="Seleccionar WAV", exact=True).click()
            await (await pending_file.value).set_files(tone)
            await expect(page.locator("#wav-inspector")).to_be_visible()
            await expect(page.locator("#wav-windows .window-pitch").nth(1)).to_contain_text("La4")
            await page.locator("#wav-control").select_option("silencio")
            await page.get_by_role("button", name="Cargar control").click()
            await expect(page.locator("#wav-windows .window-pitch").first).to_have_text("Silencio o señal muy débil")
            await expect(page.locator("#save-take-card")).to_be_hidden()

            await page.set_viewport_size({"width": 390, "height": 844})
            await page.get_by_role("link", name="En vivo", exact=True).click()
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if captures:
                await page.screenshot(path=captures / "movil.png", full_page=True)
            assert not errors, errors
            await browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capturas", type=Path)
    args = parser.parse_args()
    asyncio.run(check_app(args.capturas))
    print("Chrome: micrófono simulado, captura, análisis WAV, SQLite y exportaciones verificados.")


if __name__ == "__main__":
    main()
