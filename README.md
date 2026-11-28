# Laberintos WiZ

Tablero de control de luces para el proyecto Laberintos. Permite controlar lamparas WiZ, organizar el espacio escenico, guardar escenas, ejecutar efectos y disparar acciones por MIDI.

## Requisitos

- Windows 10/11
- Python 3.11.16 (version validada para este proyecto)
- Red local donde esten conectadas las lamparas WiZ (solo para el modo Real)
- Opcional: APC Mini / controlador MIDI
- Opcional: loopMIDI si se quiere disparar escenas desde Ableton

## Instalacion en una PC nueva

Abrir PowerShell en la carpeta donde se quiera descargar el proyecto y ejecutar:

```powershell
git clone https://github.com/Laberitos/laberintos-wiz.git
cd laberintos-wiz
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuracion de lamparas

El archivo real `lamp_names.json` no se sube a Git porque contiene IPs locales. Para preparar una PC nueva:

```powershell
copy lamp_names.example.json lamp_names.json
```

Luego editar `lamp_names.json` y reemplazar las IPs de ejemplo por las IPs reales de las lamparas en esa red.

Ejemplo:

```json
{
  "192.168.0.109": "L9",
  "192.168.0.110": "L10"
}
```

## Ejecutar el tablero

Con el entorno activado:

```powershell
python -m tablero.main
```

También puede abrirse con doble clic en `Abrir_Tablero_Laberintos.cmd`. El
lanzador busca el proyecto junto al archivo y en las ubicaciones locales
recomendadas, y utiliza el entorno `.venv` de la instalación.

## Simulacion de luces

Selecciona **Simulacion > Reabrir en modo Ensayo**. Tambien puedes empezar
directamente en ese modo, sin encender ni consultar las lamparas WiZ:

```powershell
python -m tablero.main --simulacion
```

La vista central muestra la planta de **Espacio Laberintos**, el color y el
brillo de cada lampara, y la mezcla de sus halos. Los controles de escenas,
**Ensayo desde** y los disparos por MIDI funcionan con el mismo motor que
en modo Real. Los medidores laterales muestran el porcentaje de brillo
sin suavizado y el modo Blanco o Color de cada lampara. Selecciona una fila
para ubicarla en la planta; desmarca **Suavizar brillo** para ver tambien
los cambios sin suavizado en el escenario.

En escenas programadas, **Pausa** congela el reloj y las luces virtuales.
Pulsa **Seguir** o **Play** sobre la misma escena para continuar desde ese
punto. **Parar** cancela la escena. Sin el enlace de abajo, la pausa es local.

### Transporte de Ableton (opcional, solo Ensayo)

1. En **loopMIDI**, crea dos puertos (nombres exactos): `Laberintos Control` y
   `Laberintos Estado`. No cambies el puerto de disparos `Laberintos MIDI`.
2. Copia la carpeta completa
   `integraciones/ableton/Laberintos_Ensayo` dentro de
   `Documentos/Ableton/User Library/Remote Scripts` (o de la biblioteca de
   usuario que tengas configurada en Live). Crea `Remote Scripts` si falta y
   reinicia Live para que se cargue la nueva superficie.
3. En **Preferencias > Link, Tempo y MIDI**, elige **Laberintos_Ensayo** en
   una ranura libre de **Superficie de control**. Selecciona
   `Laberintos Control` como **Entrada** y `Laberintos Estado` como
   **Salida**. No uses esos dos puertos para ruteo de pistas ni para el APC.
4. En el tablero en modo Ensayo, marca **Simulacion > Vincular transporte de
   Ableton**. Cuando la franja indique **Ableton: Listo**, arranca desde
   Ableton usando la nota de escena de siempre.

En una escena programada vinculada, **Pausa** detiene Live y congela las
luces; **Seguir** (o **Play** en la misma escena pausada) espera la
confirmacion de Live para continuar. Si paras desde Live, tambien se
pausan las luces. Reanuda desde el tablero para no relanzar el marcador de
Ableton. Si se pierde la conexion, el ensayo queda pausado y nunca se
reanuda solo.

**Parar** cancela solo el ensayo de luces. **Ensayo desde** sigue siendo
local; no mueve el cursor de Live. El enlace no afecta a escenas iniciadas
desde el tablero ni al modo Real.

Si no hay un `lamps_config.json` con lamparas activas, el ensayo usa un
montaje virtual de ejemplo y no guarda escenas con esas direcciones ficticias.
La luz en pantalla es una aproximacion: no reproduce la optica del recinto
ni la latencia Wi-Fi de una bombilla real.

## Faders APC de refuerzo

En la APC Mini MK2, el fader 7 (CC 54) ajusta L19 y el fader 8 (CC 55)
ajusta L20. Conservan el modo Blanco o Color configurado y apagan la
lampara en cero. Son refuerzos manuales: no se graban en las escenas ni
se alteran al reproducirlas, incluso en la escena 0-Blackout. El comando
manual Apagar todo sigue incluyendo ambas. El fader 1 sigue manejando
el Maestro.

## Flujo de versiones

- `dev`: rama de trabajo y pruebas. El desarrollo nuevo se guarda aqui.
- `main`: version estable para las computadoras que operan el show.

El responsable del desarrollo trabaja siempre en `dev`:

1. Ejecuta `Publicar_DEV.cmd` para guardar y subir el trabajo a GitHub.
2. Prueba el tablero desde `dev`.
3. Cuando la version este validada, ejecuta `Crear_VERSION_ESTABLE.cmd`.

El segundo equipo trabaja siempre en `main`. Para recibir una version estable:

1. Cierra el tablero.
2. Ejecuta `Actualizar_TABLERO.cmd`.
3. Abre nuevamente el tablero.

El actualizador conserva los archivos locales ignorados por Git, como las IP de
las lamparas. Si encuentra otros cambios locales, los guarda temporalmente antes
de actualizar para evitar que se pierdan.

## Archivos que no se comparten

Estos archivos quedan fuera de Git porque son locales de cada computadora o generados automaticamente:

- `.venv/`
- `__pycache__/`
- `*.pyc`
- `lamp_names.json`
- `lamp_ips.txt`
- `lamp_groups.json`
- `lamps_config.json`
- `backups/`

Las escenas y proyectos principales si se versionan para que el show pueda viajar con el codigo.
