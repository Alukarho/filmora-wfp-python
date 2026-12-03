"""filmora_wfp - create native Wondershare Filmora (.wfp) projects from Python, with video and audio tracks and clips
already placed and fully editable in Filmora. No Filmora API involved: the undocumented .wfp format was reverse-engineered
from real projects (Filmora 15.0.12, Windows). See README.md for the format and the pitfalls.

    from filmora_wfp import create_wfp
    create_wfp("project.wfp", [
        {"type": "audio", "clips": [{"path": "voice1.wav", "start": 12.5, "name": "Line 1"}]},
        {"type": "audio", "clips": [{"path": "music.wav", "start": 0, "in": 0, "end": 300}]},
        {"type": "video", "clips": [{"path": "video.mp4", "start": 0}]},
    ], fps=24)

Clip keys: path, start (s on the timeline), in (s inside the file, default 0), end (s on the timeline, default: until the
end of the file), name (optional). Track order = order in Filmora's JSON (audio tracks first, video last, like Filmora).
Open the result in Filmora with File > Open Project (not Import)."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import uuid
import zipfile

AQUI = Path(__file__).resolve().parent
PLANTILLA = AQUI / "template.wfp"  # minimal real Filmora 15.0.12 project (1 audio + 1 video track)
FFPROBE = os.environ.get("FFPROBE", "ffprobe")  # ffprobe on PATH, or set the FFPROBE variable
U = 10_000_000  # unidades de tiempo de Filmora por segundo (100 ns)


def _guid():
    h = uuid.uuid4().hex.upper()
    return "{" + f"{h[:8]}-{h[8:12]}-{h[12:16].lower()}-{h[16:20]}-{h[20:]}" + "}"


def _uid():
    return str(uuid.uuid4())


def _b64(x, relleno=None):
    b = x.encode("utf-8") if isinstance(x, str) else x
    if relleno:
        b = b + b"\x00" * (relleno - len(b))
    return {"data": base64.b64encode(b).decode(), "size": len(b)}


def _ud_poner(lista, clave, valor, relleno=None):
    nuevo = _b64(valor, relleno)
    for u in lista:
        if u["key"] == clave:
            u.update(nuevo)
            return
    lista.append({"key": clave, **nuevo})


def _ud_quitar(lista, clave):
    lista[:] = [u for u in lista if u["key"] != clave]


def _param_vacio():
    return '{"Version": 2,"ParameterType": 0,"keyframeSets": [],"MD5":"d41d8cd98f00b204e9800998ecf8427e"}'


def _param_velocidad(dur_s):
    """Velocidad 1 con DOS puntos. Con keyframeSets vacío el motor falla (SpeedParameterImpl::GetRenderTotalTime) y no
    reproduce nada. El MD5 real de Filmora no se ha podido reproducir; uno propio funciona."""
    kf = (f'[{{"_time": 0.0,"Interpolation": 6,"_value": 1.0}},{{"_time": {dur_s:.8f},"Interpolation": 6,'
          f'"_value": 1.0}}]')
    return (f'{{"Version": 2,"ParameterType": 0,"keyframeSets": {kf},"MD5": "{hashlib.md5(kf.encode()).hexdigest()}",'
            f'"_totalTime": {dur_s:.8f}}}')


def _renovar_efectos(cadena):
    cadena = copy.deepcopy(cadena)
    for grupo in cadena:
        for ef in grupo.get("effectList", []):
            ef["thisUId"] = _uid()
            for u in ef.get("userData", []):
                if u["key"] == 3:
                    u.update(_b64(_guid(), 64))
    return cadena


def _sondear(ruta):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(ruta)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


class _Proyecto:
    def __init__(self, plantilla, fps):
        self.fps = fps
        self.z = zipfile.ZipFile(plantilla)
        self.nombres = self.z.namelist()
        n_tl = next(n for n in self.nombres if n.endswith("timeline.wesproj"))
        self.tl = json.loads(self.z.read(n_tl))
        self.extra = json.loads(self.z.read(n_tl.replace("timeline.wesproj", "extra.json")))
        self.info = json.loads(self.z.read("ProjectFolder/project_info.json"))
        self.media_video_tpl = json.loads(next(self.z.read(n) for n in self.nombres if n.endswith("media.json")
                                               and b'"streamType":2' in self.z.read(n)))
        self.res_audio_tpl = next(r for r in self.tl["resources"] if r["streamType"] == 3)
        self.res_video_tpl = next(r for r in self.tl["resources"] if r["streamType"] == 2)
        pistas = self.tl["timelineInfos"][0]["trackInfos"]
        self.pista_audio_tpl = next(p for p in pistas if p["trackType"] == 2 and not p.get("mute"))
        self.pista_video_tpl = next(p for p in pistas if p["trackType"] == 1)
        self.clip_audio_tpl = self.pista_audio_tpl["clipList"][0]
        self.clip_video_tpl = self.pista_video_tpl["clipList"][0]
        self.medios = {}
        self.clips_medio = {}
        self.ahora = int(time.time())

    def u(self, t):  # segundos -> unidades, alineado a fotogramas
        return int(round(round(t * self.fps) * U / self.fps))

    def medio(self, ruta):
        ruta = Path(ruta)
        if str(ruta) in self.medios:
            return self.medios[str(ruta)]
        p = _sondear(ruta)
        dur = float(p["format"]["duration"])
        m = {"id": _guid(), "src": _uid(), "ruta": ruta, "nombre": ruta.stem, "dur": int(round(dur * U)), "dur_s": dur}
        v = next((s for s in p["streams"] if s["codec_type"] == "video"), None)
        a = next((s for s in p["streams"] if s["codec_type"] == "audio"), None)
        if v is not None and ruta.suffix.lower() not in (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"):
            num, den = (int(x) for x in v.get("avg_frame_rate", "24/1").split("/"))
            m.update(video=True, stream=int(v["index"]), ancho=int(v["width"]), alto=int(v["height"]),
                     fr_num=num, fr_den=den or 1, frames=int(round(dur * num / (den or 1))))
        else:
            m.update(video=False, stream=int(a["index"]), sr=int(a["sample_rate"]), ch=int(a["channels"]))
        self.medios[str(ruta)] = m
        return m

    def recurso(self, m):
        fn = "file:/" + str(m["ruta"]).replace("\\", "/")
        if m["video"]:
            r = copy.deepcopy(self.res_video_tpl)
            r.update(filename=fn, mediaLength=m["dur"], sourceUuid=m["src"], modifyDate=self.ahora, audioStreamCount=0)
            r["audStreamInfo"] = []
            for v in r.get("vidStreamInfo", []):
                v.update(vidStreamId=m["stream"], frameRate={"den": m["fr_den"], "num": m["fr_num"]},
                         lastframeRate={"den": m["fr_den"], "num": m["fr_num"]}, totalFrames=m["frames"],
                         maxFrameRate={"den": 1000 * m["fr_den"], "num": 1000 * m["fr_num"]},
                         streamLength=m["dur"], width=m["ancho"], height=m["alto"], xRatio=m["ancho"], yRatio=m["alto"])
            return r
        r = copy.deepcopy(self.res_audio_tpl)
        bps = m["sr"] * m["ch"] * 2
        r.update(filename=fn, mediaLength=m["dur"], sourceUuid=m["src"], modifyDate=self.ahora, bitRate=bps * 8)
        r["audStreamInfo"] = [{**r["audStreamInfo"][0], "audStreamId": m["stream"], "channels": m["ch"],
                               "sampleRate": m["sr"], "duration": m["dur_s"], "streamLength": m["dur"],
                               "bytesPerSecond": bps, "bitRate": bps * 8}]
        return r

    def media_json(self, m):
        if m["video"]:
            d = copy.deepcopy(self.media_video_tpl)
            d["file_name"] = str(m["ruta"]).replace("\\", "/")
            d["sourceInfo"]["basicInfo"].update(mediaLength=m["dur"], audioStreamCount=0)
            d["sourceInfo"]["audStreamInfos"] = []
            for v in d["sourceInfo"]["vidStreamInfos"]:
                v.update(vidStreamId=m["stream"], frameRate={"den": m["fr_den"], "num": m["fr_num"]},
                         lastframeRate={"den": m["fr_den"], "num": m["fr_num"]}, totalFrames=m["frames"],
                         maxFrameRate={"den": 1000 * m["fr_den"], "num": 1000 * m["fr_num"]},
                         streamLength=m["dur"], width=m["ancho"], height=m["alto"], xRatio=m["ancho"], yRatio=m["alto"])
            return d
        bps = m["sr"] * m["ch"] * 2
        return {"version": "1.1.7", "file_name": str(m["ruta"]).replace("\\", "/"), "sourceInfo": {
            "basicInfo": {"streamType": 3, "fourCC": 7758199, "mediaLength": m["dur"], "programCount": 1,
                          "videoStreamCount": 0, "audioStreamCount": 1, "subPicStreamCount": 0, "bitRate": bps * 8,
                          "createDate": -1},
            "audStreamInfos": [{"audStreamId": m["stream"], "fourCC": 541934416, "streamLength": m["dur"],
                                "sampleRate": m["sr"], "channels": m["ch"], "layout": 0, "duration": m["dur_s"],
                                "bytesPerSecond": bps, "bitRate": bps * 8, "bitDepth": 16,
                                "description": "Uncompressed PCM"}], "recordInfos": {}}}

    def clip(self, spec, video):
        spec = {"ruta": spec.get("path", spec.get("ruta")), "inicio": spec.get("start", spec.get("inicio", 0)),
                "entrada": spec.get("in", spec.get("entrada", 0)), "fin": spec.get("end", spec.get("fin")),
                "nombre": spec.get("name", spec.get("nombre"))}
        m = self.medio(spec["ruta"])
        entrada = self.u(spec.get("entrada", 0))
        ini = self.u(spec["inicio"])
        # final alineado a fotograma (como hace Filmora) y nunca más allá del archivo
        fin = self.u(spec["fin"]) if spec.get("fin") is not None else ini + self.u((m["dur"] - entrada) / U)
        fin = min(fin, ini + m["dur"] - entrada)
        tpl = self.clip_video_tpl if video else self.clip_audio_tpl
        c = copy.deepcopy(tpl)
        c.update(filename="file:/" + str(m["ruta"]).replace("\\", "/"), sourceUuid=m["src"], thisUId=_uid(),
                 tlBegin=ini, tlEnd=fin, inPoint=entrada, outPoint=entrada + (fin - ini), streamId=m["stream"])
        c["speed"] = {"offset": entrada / U, "offsetEnd": (entrada + fin - ini) / U, "reverse": False,
                      "speedParam": _param_velocidad(m["dur"] / U)}
        if not video:
            c["volumeKeyframe"] = {"parameter": _param_vacio()}
            c["audioDuckingframe"] = {"parameter": _param_vacio()}
        c["effectChainList"] = _renovar_efectos(tpl["effectChainList"])
        for clave in (73, 74):  # efectos de IA desactivados de la plantilla (llevan la ruta del vídeo viejo)
            _ud_quitar(c["userData"], clave)
        cg = _guid()
        _ud_poner(c["userData"], 10, m["id"])
        _ud_poner(c["userData"], 3, cg, 64)
        _ud_poner(c["userData"], 50, spec.get("nombre") or m["nombre"])
        self.clips_medio[cg] = (m["id"], video)
        return c

    def escribir(self, destino, pistas, ancho, alto, nombre):
        ti = self.tl["timelineInfos"][0]
        nuevas, total = [], 0
        for p in pistas:
            video = p.get("type", p.get("tipo")) == "video"
            t = copy.deepcopy(self.pista_video_tpl if video else self.pista_audio_tpl)
            t["uuid"] = _uid()
            t["clipList"] = [self.clip(c, video) for c in p["clips"]]
            total = max([total] + [c["tlEnd"] for c in t["clipList"]])
            nuevas.append(t)
        ti["trackInfos"] = nuevas
        ti.update(frameRate={"den": 1, "num": self.fps}, resolutionWidth=ancho, resolutionHeight=alto)
        self.tl["resources"] = [self.recurso(m) for m in self.medios.values()]
        tl_uuid = _guid()
        for u in ti["userData"]:
            if u["key"] == 11000:
                u.update(_b64(tl_uuid))
            elif u["key"] == 11001:
                u.update(_b64(json.dumps({"data": [0, total]}, separators=(",", ":"))))
            elif u["key"] == 50:
                u.update(_b64(nombre[:60]))
        self.extra["mediaClipsMapInfo"] = {cg: {"mediaId": mid, "subClips": {}}
                                           for cg, (mid, _) in self.clips_medio.items()}
        self.extra["allMarkersInfo"] = {**self.extra.get("allMarkersInfo", {}), "beatDetectInfo": {
            cg: {"algorithmType": 0, "level": 0} for cg, (_, video) in self.clips_medio.items() if not video}}
        tl_media = _guid()
        items = {m["id"]: {"download_url": str(m["ruta"]).replace("\\", "/"), "id": m["id"],
                           "media_type": 8 if m["video"] else 4, "media_length": m["dur"], "name": m["nombre"],
                           "mediaCreationInfo": '{"creationType":0}', "import_time": self.ahora,
                           "src_md5": hashlib.md5(str(m["ruta"]).encode()).hexdigest(), "stream_idx": 0,
                           "mark_info_list": [{"mark_in": -1, "mark_out": -1}], "scence_info": []}
                 for m in self.medios.values()}
        items[tl_media] = {"name": "", "download_url": "", "id": tl_media, "timeline_uuid": tl_uuid,
                           "media_type": 1048576, "create_time": self.ahora, "duration": total,
                           "enable_modify_mediaId": 0, "mark_info_list": [{"mark_in": -1, "mark_out": -1}]}
        carpeta = ",".join(f'"media_item":"{m["id"]}"' for m in self.medios.values())
        # claves «media_item» repetidas: no es JSON estándar, se escribe a mano
        medias_info = ('{"media_structure":{"visible":"true","SerializeDataOnlyProjectUsered":"false","Folder":{'
                       f'"visible":"true","SerializeDataOnlyProjectUsered":"false",{carpeta}}},"media_item":"{tl_media}"}},'
                       f'"media_items":{json.dumps(items, ensure_ascii=False, separators=(",", ":"))}}}')
        destino = Path(destino)
        self.info.update(project_file_name=destino.stem, project_date_create=self.ahora, project_date_modify=self.ahora,
                         project_timeline_duration=total, project_current_position=0,
                         project_timeline_framerate=[self.fps, 1], project_timeline_resolution=[ancho, alto],
                         timeline_mediaId=tl_media, project_guid=_guid(),
                         proj_zip_save_path=str(destino).replace("\\", "/"), project_cover=False,
                         project_custom_cover=False, proj_cover_proj_path="")
        destino.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_STORED) as out:
            for n in self.nombres:
                if n.startswith("ProjectFolder/Anon/"):
                    out.writestr(n, self.z.read(n))
            out.writestr("ProjectFolder/project_info.json", json.dumps(self.info, ensure_ascii=False, indent=4))
            out.writestr("ProjectFolder/Medias/medias_info.json", medias_info)
            for m in self.medios.values():
                out.writestr(f"ProjectFolder/Medias/{m['id']}/media.json",
                             json.dumps(self.media_json(m), ensure_ascii=False, separators=(",", ":")))
            out.writestr(f"ProjectFolder/Medias/{tl_media}/timeline.wesproj",
                         json.dumps(self.tl, ensure_ascii=False, separators=(",", ":")))
            out.writestr(f"ProjectFolder/Medias/{tl_media}/extra.json",
                         json.dumps(self.extra, ensure_ascii=False, separators=(",", ":")))
        return {"pistas": len(nuevas), "clips": sum(len(t["clipList"]) for t in nuevas), "medios": len(self.medios),
                "duracion_s": total / U}


def create_wfp(dest, tracks, fps=24, width=1920, height=1080, name=None, template=PLANTILLA):
    """Write the .wfp project. Returns a summary {pistas, clips, medios, duracion_s} (tracks, clips, media, duration)."""
    return _Proyecto(template, fps).escribir(dest, tracks, width, height, name or Path(dest).stem)


crear_wfp = create_wfp  # nombre en español
