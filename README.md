# Afinador de instrumentos

Proyecto de Teoría de la Información y Sistemas de Comunicación.

## Objetivo del proyecto

Desarrollar un afinador digital que estime la frecuencia de una nota aislada mediante la FFT y muestre su nombre, octava y desviación en cents con La4 a 440 Hz. La aplicación permite afinar con el micrófono en vivo y analizar archivos WAV.

Para evaluar el afinador, se comparan ventanas de 8192 y 32 768 muestras. Las estimaciones de Python y Audacity se contrastan con las lecturas del afinador del celular. La comparación permite medir el error de frecuencia y observar en qué casos un armónico dominante provoca un error de octava.

## Abrir en Windows

Haz doble clic en **Iniciar afinador.cmd**. El programa abre el navegador en `http://localhost:8765`. Usa Chrome o Edge y mantén abierta la ventana del servidor mientras trabajas. La primera ejecución requiere Python 3.12 e internet para instalar las dependencias. En las siguientes ejecuciones, los audios se procesan en el equipo y se puede trabajar sin internet.

También puedes iniciarlo desde PowerShell, dentro de la carpeta del proyecto.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m afinador --abrir
```

Si el puerto 8765 está ocupado, agrega `--puerto 8766`. Puedes detener el servidor con `Ctrl+C`.

## Afinar y analizar

- **En vivo.** Activa el micrófono y permite el acceso en el navegador. Toca una nota aislada. La pantalla muestra su nombre y octava, la frecuencia y la desviación frente a la nota temperada más cercana. Una desviación negativa significa que suena grave, una positiva que suena aguda. El indicador muestra «Cerca de la referencia» dentro de ±5 cents. El micrófono se detiene al salir de la vista.
- **Grabar.** Pulsa **Grabar 3 segundos** con el micrófono activo y toca la nota al comenzar. La toma se abre en **Analizar WAV** para escucharla y revisar el tramo.
- **Analizar un archivo.** Carga un WAV. Mueve el centro sobre una parte estable después del ataque y antes de que la nota se apague. Los recortes se centran en la misma muestra. Las fichas muestran las estimaciones y permiten descargar ambos WAV para Audacity. El gráfico superpone las dos FFT hasta 4 kHz o hasta Nyquist si es menor. También se puede descargar en PNG.
- **Probar con tonos conocidos.** Carga un **Control sintético**. Los cinco controles también están en `audios_prueba/`. Se pueden regenerar con `python -m afinador.controles`.

## Grabaciones de guitarra y piano virtuales

En `grabaciones_virtuales/` están los **30 WAV** preparados para la evaluación. Cada instrumento tiene tres repeticiones de La3, Do4, Mi4, La4 y Do5. Los archivos duran tres segundos y están en PCM16 mono a 44,1 kHz. El [registro de tomas](grabaciones_virtuales/registro.csv) incluye el nombre del WAV, la nota prevista, la velocidad MIDI, el banco de sonidos y el centro sugerido del tramo.

Los audios se generaron con TinySoundFont a partir de dos bancos de instrumentos acústicos publicados por FreePats bajo licencia CC0. Las repeticiones usan velocidades MIDI de 60, 80 y 100, con ganancia común para el conjunto.

- La **guitarra clásica española** usa el banco de FreePats de Roberto, versión 2019-06-18. [Spanish Classical Guitar](https://freepats.zenvoid.org/Guitar/acoustic-guitar.html)
- El **piano vertical Kawai** usa el banco de FreePats de Gonzalo y Roberto, versión 2022-02-21. [Upright Piano KW](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html#UprightKW)

Para comenzar, en **Tomas** abre **Guitarra · La3 · toma 1** y carga `guitarra-la3-1.wav`. Usa **0,90 s** como centro inicial. Corresponde al tramo posterior al ataque con señal suficiente para ambas ventanas. Para comparar el timbre de La3, puedes usar la toma 2 de ambos instrumentos, que comparte la misma velocidad MIDI.

En la comprobación del conjunto, el segundo armónico de La3 en guitarra fue más fuerte que la fundamental en ese tramo. El estimador de Python detecta La4 en esas tomas, un caso que permite examinar la confusión de octava durante la evaluación.

### Regenerar los WAV

Descarga las versiones SF2 de los dos bancos anteriores e indica sus rutas al generador. Elige una carpeta de salida nueva para la tanda regenerada. [TinySoundFont 0.3.7](https://pypi.org/project/tinysoundfont/0.3.7/)

```powershell
.\.venv\Scripts\python.exe -m pip install tinysoundfont==0.3.7
.\.venv\Scripts\python.exe -m afinador.tomas_virtuales --guitarra '.\bancos\SpanishClassicalGuitar-20190618.sf2' --piano '.\bancos\UprightPianoKW-20220221.sf2' --salida '.\grabaciones_regeneradas'
```

## Completar las 30 tomas

1. En **Tomas** elige guitarra o piano, una de las cinco notas y la repetición. Graba con el micrófono o importa un WAV de al menos tres segundos. Puedes usar los timbres de una app de piano y guitarra. Guarda la toma en su casilla correspondiente. La app guarda tres segundos en PCM16 mono a 44,1 kHz. Si el archivo es más largo, ajusta el recorte alrededor del centro elegido.
2. Escucha el WAV guardado y verifica el centro del tramo. Descarga un recorte de **8192** y otro de **32 768** muestras. Abre cada archivo en Audacity, selecciona todo el recorte y entra a **Analizar → Dibujar espectro** (*Analyze → Plot Spectrum*). Elige algoritmo *Spectrum*, ventana *Hann* y tamaño igual al número de muestras del recorte. Examina los picos y registra la frecuencia de la fundamental que identifiques, teniendo en cuenta sus armónicos. [Manual de Audacity](https://manual.audacityteam.org/man/plot_spectrum.html)
3. Configura un afinador independiente del celular con La4 a 440 Hz. Toma tres lecturas estables mientras suena el mismo WAV y escribe los valores en **Afinador del celular**. Cada lectura puede ser una frecuencia, o una nota con octava y cents. La app calcula la mediana de las tres frecuencias. Acompaña las mediciones con el origen de los WAV que analizó el grupo.
4. Guarda las lecturas. Si aplicas otro centro después, descarga los nuevos recortes y registra sus lecturas de Audacity. El registro de tomas indica cuánto falta para completar los WAV y las referencias.

La base del proyecto se crea en `datos/experimento.sqlite3`. Para hacer una copia de respaldo o moverla a otro equipo, cierra el servidor antes de copiar la carpeta `datos/`. Puedes abrir otra base con el argumento `--base ruta.sqlite3`.

## Revisar y exportar resultados

- **Error y aciertos.** Compara Python y Audacity con la mediana del celular. El resumen indica cuántas observaciones sustentan el error absoluto medio, la mediana de los errores absolutos y los aciertos. Una confusión de octava ocurre cuando coincide el nombre de la nota, por ejemplo La, y la octava es diferente.
- **Comparación pareada.** Usa solo las tomas con ambos tamaños disponibles para la misma fuente y método. El cambio se calcula como el error de la ventana larga menos el de la corta, en cents.
- **Timbre.** Elige una toma de La3 por fuente para escucharla y comparar los cuatro primeros armónicos. Con 32 768 muestras, la FFT busca un pico cerca de cada múltiplo de la frecuencia del celular. El margen de búsqueda es el mayor entre dos intervalos de la FFT y el 1,5 % de la frecuencia objetivo. La magnitud se divide por la de la fundamental de cada toma.
- **Archivos.** El CSV de mediciones tiene cuatro filas por toma, 120 en total. Incluye los índices del tramo, el método, las tres lecturas en Hz, la estimación, los errores y el estado de los datos faltantes. El ZIP agrega resúmenes, armónicos, gráficas PNG, grabaciones y recortes de las tomas guardadas. En Excel usa **Datos → Desde texto/CSV**, con coma como delimitador. Los valores numéricos del CSV usan punto decimal.

## Cómo funciona el afinador

La interfaz del navegador recibe el audio del micrófono y envía las muestras al servidor local de Python por WebSocket. Si se abre un WAV, SciPy lee el archivo y su tasa de muestreo. Ambos modos usan el mismo análisis con NumPy. Para las tomas del experimento, la app guarda el WAV mono a 44,1 kHz en SQLite junto con el centro del tramo y las lecturas del grupo.

### De la forma de onda al espectro

La forma de onda muestra cómo cambia la amplitud del sonido con el tiempo. La transformada de Fourier permite mirar la misma señal por frecuencias. Por ejemplo, si el audio contiene una oscilación de 220 Hz y otra de 440 Hz, aparecen picos cerca de ambas frecuencias. La magnitud de cada pico indica cuánto aporta ese componente al sonido.

Como el audio digital tiene un número finito de muestras, se usa la **transformada discreta de Fourier (DFT)**. La **FFT** es el algoritmo que calcula esa transformada de forma eficiente. En el afinador, el análisis sigue estos pasos.

1. **Tomar un tramo de audio.** En vivo se usan las últimas 8192 muestras, con la tasa real del micrófono y una actualización aproximadamente cada 150 ms. En el análisis de archivos, las ventanas de 8192 y 32 768 muestras se ubican alrededor del mismo centro.
2. **Preparar el tramo.** Se resta la media para quitar el desplazamiento constante y se aplica una ventana de Hann. Esta reduce gradualmente la amplitud cerca de los extremos y disminuye la dispersión de energía a frecuencias vecinas causada por cortar el audio en un bloque.
3. **Calcular la FFT.** Cada punto `k` del espectro corresponde a `k × fs / N` Hz, donde `fs` es la tasa de muestreo y `N` es la cantidad de muestras del tramo. En la pantalla, la frecuencia se muestra en Hz y la magnitud en dBFS.
4. **Estimar la frecuencia.** Se busca el punto de mayor magnitud entre 100 y 1200 Hz y se usa su frecuencia directamente. Si la amplitud RMS del tramo, después de quitar la media, es menor que 0,001 de la escala completa, la app indica silencio o señal muy débil.

### Por qué se comparan dos ventanas

La separación entre puntos de la FFT se calcula como `Δf = fs / N`. Con el mismo audio a 44,1 kHz, la ventana larga ofrece puntos más cercanos entre sí y abarca un tramo de mayor duración.

| Muestras (`N`) | Duración del tramo | Separación (`Δf`) | Pico de un tono puro de 440 Hz |
| --- | ---: | ---: | ---: |
| 8192 | 185,76 ms | 5,383 Hz | 441,43 Hz |
| 32 768 | 743,04 ms | 1,346 Hz | 440,08 Hz |

En este ejemplo, el tono cae entre los puntos de la FFT y el pico de la ventana larga queda más cerca de 440 Hz. Si la nota cambia o se apaga dentro del tramo, la ventana larga abarca también esa variación. Por eso, para comparar ambos tamaños se elige una parte estable de la grabación.

### De la frecuencia a la nota y los cents

La app usa el temperamento igual con **La4 = 440 Hz**. Cada semitono multiplica la frecuencia por `2^(1/12)`. Primero se identifica la nota más cercana a la frecuencia estimada. El número de su nombre indica la octava. Por ejemplo, La3 está en 220 Hz y La4 en 440 Hz.

Para mostrar la desviación respecto a esa nota, el afinador calcula `1200 × log₂(f_medida / f_nominal)`. Un semitono equivale a 100 cents. El indicador marca un valor negativo cuando la frecuencia está por debajo de la referencia y uno positivo cuando está por encima. En el experimento se usa la mediana del celular como referencia en la misma fórmula.

### Cuándo aparece un error de octava

Una nota de guitarra o piano contiene una frecuencia fundamental y armónicos, que aparecen cerca de múltiplos de esa frecuencia. Si un La3 tiene una fundamental de 220 Hz y un segundo armónico más fuerte cerca de 440 Hz, el método detecta La4. El control **La3 con segundo armónico dominante** reproduce ese caso. El experimento permite comprobar si ocurre en las grabaciones y comparar las amplitudes de los armónicos entre instrumentos.

## Controles sintéticos

| Control | Comportamiento esperado |
| --- | --- |
| La4 puro a 440 Hz | 441,43 Hz con 8192 muestras y 440,08 Hz con 32 768. Ambos errores quedan dentro de medio intervalo de la FFT. |
| La4 a −10 y +10 cents | La estimación aparece como La4 y conserva el signo del desvío. |
| Silencio | La interfaz indica silencio y deja vacía la estimación. |
| Fundamental de 220 Hz con armónico dominante de 440 Hz | Python detecta La4. El armónico de mayor magnitud produce una confusión de octava con La3. |

## Pruebas reproducibles

Desde PowerShell, con la primera instalación terminada, ejecuta las pruebas numéricas, HTTP, SQLite y de exportación.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Para repetir la prueba integral con Chrome instalado, usa Playwright. La prueba reproduce un tono por un micrófono simulado y emplea una base temporal. Comprueba activación y detención del micrófono, grabación, carga de WAV, descargas, registro de lecturas y exportación.

```powershell
.\.venv\Scripts\python.exe -m pip install playwright==1.65.3
.\.venv\Scripts\python.exe -m tests.probar_navegador
```

## Qué falta para completar el proyecto

La aplicación local, la guía, los cinco WAV de control y las 30 tomas de instrumentos virtuales ya están disponibles. El flujo de grabación se verificó en Chrome con un micrófono simulado.

- [ ] Validar en una demostración que el afinador detecta, graba y reproduce una nota real con el micrófono del equipo.
- [ ] Completar la evaluación del afinador con **30 tomas** de guitarra y piano. Seleccionar un tramo estable por toma y registrar **60 lecturas de Audacity** y **90 lecturas del celular** para obtener las referencias.
- [ ] Interpretar cuánto cambia el error según la ventana, identificar los errores de octava y comparar los armónicos de La3 entre guitarra y piano.
- [ ] Exportar las mediciones y las gráficas de la validación en el ZIP de resultados.
- [ ] Subir el código, la guía y los audios de control al repositorio de la entrega cuando esté preparado.
