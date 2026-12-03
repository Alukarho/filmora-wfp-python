"""Minimal example / Ejemplo mínimo.

    python examples/example.py video.mp4 music.wav voice.wav out.wfp

Builds a Filmora project with the video, the music from 0 s and the voice at 5 s, each on its own track.
Crea un proyecto de Filmora con el vídeo, la música desde el segundo 0 y la voz en el segundo 5, cada uno en su pista.
Open it in Filmora with File > Open Project. / Ábrelo en Filmora con Archivo > Abrir proyecto."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from filmora_wfp import create_wfp  # noqa: E402

video, music, voice, out = (Path(a).resolve() for a in sys.argv[1:5])
summary = create_wfp(out, [
    {"type": "audio", "clips": [{"path": voice, "start": 5.0, "name": "Voice"}]},
    {"type": "audio", "clips": [{"path": music, "start": 0.0, "name": "Music"}]},
    {"type": "video", "clips": [{"path": video, "start": 0.0}]},
], fps=24)
print(summary)
