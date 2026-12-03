# filmora-wfp-python

Create **native Wondershare Filmora projects (`.wfp`) from Python**, with video and audio tracks and every clip already
placed on the timeline and fully editable in Filmora. Built to hand a programmatic edit (an AI dub, a podcast cut, a
montage) to a human editor without dragging dozens of files by hand.

*[Español más abajo](#español)*

Tested with **Filmora 15.0.12 for Windows**: a 5-minute dub with 1 video track, 3 audio tracks and 92 clips opens and
plays correctly.

## Why

Filmora's web guides talk about importing timeline XML (Final Cut Pro 7 / FCPXML), but **Filmora 15 for Windows does
not expose that import in its menus** (*File > Import Project > Import from other applications* only lists Google
Drive, OneDrive and Dropbox; *Import Media* rejects XML as "not compatible"). Writing the `.wfp` directly is the only
way we found to deliver an editable project.

## Usage

Requires Python 3.9+ and `ffprobe` (FFmpeg) on `PATH`, or the `FFPROBE` environment variable pointing to it.

```python
from filmora_wfp import create_wfp

create_wfp("project.wfp", [
    {"type": "audio", "clips": [
        {"path": "voices/line1.wav", "start": 12.5, "name": "Line 1"},
        {"path": "voices/line2.wav", "start": 20.0, "in": 0.3, "end": 21.4},
    ]},
    {"type": "audio", "clips": [{"path": "music.wav", "start": 0}]},
    {"type": "video", "clips": [{"path": "video.mp4", "start": 0, "end": 300}]},
], fps=24, width=1920, height=1080)
```

- Clip keys: `path`, `start` (seconds on the timeline), `in` (seconds inside the file, default 0), `end` (seconds on
  the timeline, default: until the end of the file), `name` (optional label in Filmora).
- The same file can appear in many clips (pieces of one long track): it becomes a single media item.
- Track order follows Filmora's own JSON: audio tracks first, video track last.
- **Video files should have no audio stream** (`ffmpeg -i in.mp4 -an -c:v libx264 out.mp4`); put the audio on its own
  audio track as WAV. That is the tested setup.
- Open the result in Filmora with **File > Open Project** (not Import). If another project is open, don't save it
  over the generated file.

`examples/example.py` builds a project from a video, a music file and a voice.

## The `.wfp` format (reverse-engineered, undocumented)

A `.wfp` is an **uncompressed ZIP**:

| Entry | Content |
|---|---|
| `ProjectFolder/project_info.json` | Project name, duration, frame rate `[fps, 1]`, resolution, `timeline_mediaId` (GUID of the timeline in `Medias`), `project_guid` (Filmora extracts the project to `%APPDATA%\Wondershare\Wondershare Filmora\Backup\{project_guid}\`, so use a new one each time). |
| `ProjectFolder/Medias/medias_info.json` | **Not standard JSON**: the `Folder` object repeats the key `"media_item"` once per media. Write it by hand. `media_items` describes each media (`media_type` 4 = audio, 8 = video, 1048576 = the timeline, with its `timeline_uuid`). |
| `ProjectFolder/Medias/{GUID}/media.json` | One per file: stream information (`vidStreamId` / `audStreamId` = the real stream index in the file). |
| `ProjectFolder/Medias/{timeline GUID}/timeline.wesproj` | JSON. `resources`: one entry per file (`filename` = `file:/C:/...`, `sourceUuid`). `timelineInfos[0]`: `frameRate` and `trackInfos` (tracks, `trackType` 1 = video, 2 = audio) with their `clipList`. |
| `ProjectFolder/Medias/{timeline GUID}/extra.json` | `mediaClipsMapInfo` (clip GUID → media GUID) and `allMarkersInfo.beatDetectInfo` for audio clips. |

Clips:

- `tlBegin` / `tlEnd` (position on the timeline) and `inPoint` / `outPoint` (range inside the file) are in **units of
  100 ns** (1 s = 10,000,000), aligned to frames.
- `speed.offset` / `speed.offsetEnd` are the same range **in seconds**.
- `streamId` = stream index inside the file.
- `userData` holds base64 blobs: key **10** = media GUID, key **3** = the clip's own GUID (padded with zeros to 64
  bytes), key **50** = name. In the timeline's `userData`: 11000 = `timeline_uuid`, 11001 = `{"data":[0,duration]}`.

The library copies tracks, clips and basic effects from `template.wfp` (a minimal real Filmora 15.0.12 project with
one audio and one video track, with no personal data) and fills in your media.

## Pitfalls (each one cost a failed test)

1. **An empty `speedParam` makes nothing play.** Filmora's render engine fails with
   `core::SpeedParameterImpl::GetRenderTotalTime0` (in the `WES_*.log`). Every clip needs a speed parameter with **two
   keyframes at value 1.0** and `_totalTime` = file duration. Filmora stores an `MD5` next to the keyframes that we could
   not reproduce (it is not the MD5 of the JSON string nor of the packed values); a self-computed MD5 is accepted.
   Parameters without keyframes (volume, ducking) use the MD5 of the empty string `d41d8cd98f00b204e9800998ecf8427e`.
2. **`streamId` must be the real stream index.** Real projects often have audio as stream 0 and video as stream 1. With
   a video-only MP4 (video = stream 0) and `streamId` 1, Filmora logs
   `Thumbnail adapter load ... failed (stream index is '1')` and shows no picture.
3. Remove keys 73/74 from the video clip's `userData` if you start from a real project: they store disabled AI effects
   with the path of the original video.

## Debugging

Filmora's logs: `%LOCALAPPDATA%\Wondershare\Wondershare Filmora\<version>\log\`

- `APP@MAIN_*.log`: user interface (which menu was used, `openProject`, `importMediaFiles`).
- `VBL@MAIN_*.log`: media, thumbnails, `checkMediaInfo`.
- `WES_*.log`: render engine (parameter errors).

Log files are named after the date they were created; new lines are appended at the end. Filter `Warn|Error` and ignore
network noise (`net error`, `token`, `wspush`, `banner`, `prodweb`).

## Related projects

- [remotion2Filmora](https://github.com/tarek99allam/remotion2Filmora): generates `.wfp` projects from Remotion motion graphics.
- [automate-filmora](https://github.com/mikecann/automate-filmora): inspects and makes small guarded edits to existing projects.
- [WFP-Renderer-bypass](https://github.com/ItsQuesty/WFP-Renderer-bypass): reads `.wfp` projects and renders them with FFmpeg.

The format is undocumented and may change between Filmora versions. Keep backups and test with your version.

---

## Español

Crea **proyectos nativos de Wondershare Filmora (`.wfp`) desde Python**, con pistas de vídeo y audio y cada clip ya
colocado en la línea de tiempo y editable en Filmora. Nació para pasarle a un editor humano un montaje hecho por
programa (un doblaje con IA, un podcast, un montaje) sin arrastrar decenas de archivos a mano.

Probado con **Filmora 15.0.12 para Windows**: un doblaje de 5 minutos con 1 pista de vídeo, 3 de audio y 92 clips se
abre y se reproduce bien.

**Por qué:** las guías de Filmora hablan de importar XML de línea de tiempo, pero **Filmora 15 para Windows no tiene esa
importación en sus menús** (Archivo > Importar proyecto > «Importar desde otras aplicaciones» solo trae Google Drive,
OneDrive y Dropbox, e «Importar medios» rechaza el XML). Escribir el `.wfp` directamente es la única vía que
encontramos.

**Uso:** igual que arriba, con `create_wfp` (o su alias en español `crear_wfp`, que también acepta las claves `ruta`,
`inicio`, `entrada`, `fin`, `nombre` y `tipo`). Hace falta `ffprobe` en el `PATH` o en la variable `FFPROBE`. El vídeo,
mejor sin pista de audio, y el audio aparte en WAV. Se abre con **Archivo > Abrir proyecto**.

**Formato y trampas:** ver las secciones en inglés. Lo esencial:

1. Si el parámetro de velocidad de un clip va vacío, **no se reproduce nada**: hacen falta dos puntos a velocidad 1.
2. El `streamId` del vídeo tiene que ser el índice real de su pista en el archivo, o no se ve la imagen.
3. Tiempos en unidades de 100 ns alineadas a fotogramas; `medias_info.json` lleva claves repetidas y se escribe a mano.

## License

MIT
