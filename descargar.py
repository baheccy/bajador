#!/usr/bin/env python3
"""Descarga un video o una playlist de YouTube a MP3 con portada."""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, TRCK, WOAS
from pytubefix import Playlist, YouTube
from pytubefix.cli import on_progress


def detectar_tipo(url: str) -> tuple[str, str]:
    """Devuelve ('playlist' | 'video', url normalizada) según la URL."""
    if "://" not in url:
        url = "https://" + url
    partes = urlparse(url)
    host = (partes.hostname or "").lower()
    if (
        host != "youtu.be"
        and host != "youtube.com"
        and not host.endswith(".youtube.com")
    ):
        raise ValueError("La URL no es de YouTube.")

    params = parse_qs(partes.query)
    lista = params.get("list", [""])[0]
    video = params.get("v", [""])[0]
    if host == "youtu.be":
        video = partes.path.strip("/")
    elif partes.path.startswith(("/shorts/", "/live/")):
        video = partes.path.split("/")[2]

    # Los "Mix" (RD...) son listas automáticas sin fin: se baja solo el video
    if lista and not (lista.startswith("RD") and video):
        return "playlist", f"https://www.youtube.com/playlist?list={lista}"
    if video:
        return "video", f"https://www.youtube.com/watch?v={video}"
    raise ValueError("No encontré un video ni una playlist en la URL.")


# "Clientes" de YouTube a probar en orden (None = el predeterminado)
CLIENTES = (None, "IOS", "MWEB", "WEB", "TV", "ANDROID", "VISION_OS")


def bajar_audio(url: str, carpeta: str):
    """Prueba cada cliente hasta que uno entregue el audio completo."""
    ultimo_error = None
    for cliente in CLIENTES:
        nombre = cliente or "predeterminado"
        try:
            extra = {"client": cliente} if cliente else {}
            yt = YouTube(url, on_progress_callback=on_progress, **extra)
            stream = mejor_audio(yt)
            print(f"  Fuente: {stream.audio_codec} {stream.abr} (cliente {nombre})")
            # Nombre distinto por cliente: no reutilizar archivos a medias
            origen = stream.download(
                output_path=carpeta, filename=f"audio_{nombre}.{stream.subtype}"
            )
            print()
            return yt, origen
        except Exception as e:
            ultimo_error = e
            print(f"\n  Falló el cliente {nombre}: {e}")
    raise RuntimeError(f"Ningún cliente funcionó. Último error: {ultimo_error}")


def limpiar_nombre(texto: str) -> str:
    texto = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", texto).strip(" .")
    # Límite en bytes: ext4 admite 255 por nombre
    return texto.encode()[:180].decode(errors="ignore") or "sin_titulo"


def mejor_audio(yt: YouTube):
    streams = list(yt.streams.filter(only_audio=True))
    if not streams:
        raise RuntimeError("No hay pistas de audio disponibles.")
    # Primero la pista original (no doblada), después el mayor bitrate
    return max(
        streams,
        key=lambda s: (
            bool(getattr(s, "is_default_audio_track", False)),
            int(re.sub(r"\D", "", s.abr or "") or 0),
        ),
    )


def ffmpeg(*args) -> None:
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
        check=True,
    )


def obtener_portada(yt: YouTube, tmp: Path) -> bytes | None:
    """Miniatura en la mayor resolución disponible, convertida a JPEG."""
    base = f"https://i.ytimg.com/vi/{yt.video_id}/"
    urls = [base + n for n in ("maxresdefault.jpg", "sddefault.jpg", "hqdefault.jpg")]
    for url in [*urls, yt.thumbnail_url]:
        try:
            origen, jpg = tmp / "miniatura", tmp / "portada.jpg"
            with urllib.request.urlopen(url, timeout=30) as r:
                origen.write_bytes(r.read())
            ffmpeg("-i", origen, "-frames:v", "1", "-q:v", "2", jpg)
            return jpg.read_bytes()
        except (OSError, subprocess.CalledProcessError):
            continue
    return None


def etiquetar(mp3: Path, yt: YouTube, portada, album=None, pista=None) -> None:
    tags = ID3()
    tags.add(TIT2(encoding=1, text=yt.title))
    tags.add(TPE1(encoding=1, text=yt.author))
    tags.add(WOAS(url=yt.watch_url))
    if album:
        tags.add(TALB(encoding=1, text=album))
    if pista:
        tags.add(TRCK(encoding=0, text=pista))
    if portada:
        tags.add(APIC(encoding=0, mime="image/jpeg", type=3, desc="", data=portada))
    tags.save(mp3, v2_version=3)  # ID3v2.3: máxima compatibilidad


def descargar(url: str, carpeta: Path, album=None, pista=None) -> None:
    # El ID en el nombre permite reanudar sin repetir ni sobrescribir
    video_id = url.split("v=")[-1].split("&")[0]
    existente = next(carpeta.glob(f"*[[]{video_id}[]].mp3"), None)
    if existente:
        print(f"  Ya existe: {existente.name}")
        return

    with tempfile.TemporaryDirectory(dir=carpeta, prefix=".tmp_") as d:
        tmp = Path(d)
        yt, origen = bajar_audio(url, d)
        print(f"  {yt.title}")
        final = carpeta / f"{limpiar_nombre(yt.title)} [{yt.video_id}].mp3"
        mp3 = tmp / "salida.mp3"
        ffmpeg("-i", origen, "-vn", "-c:a", "libmp3lame", "-b:a", "320k", mp3)
        portada = obtener_portada(yt, tmp)
        if not portada:
            print("  Aviso: no se pudo obtener la portada.")
        etiquetar(mp3, yt, portada, album, pista)
        mp3.replace(final)  # solo aparece si todo salió bien


def main() -> int:
    ap = argparse.ArgumentParser(description="YouTube a MP3 (video o playlist)")
    ap.add_argument("url", nargs="?", help="URL del video o de la playlist")
    ap.add_argument(
        "--solo",
        action="store_true",
        help="bajar solo el video aunque la URL incluya una playlist",
    )
    args = ap.parse_args()

    if not shutil.which("ffmpeg"):
        print("Falta ffmpeg: sudo apt install ffmpeg")
        return 1

    url = (args.url or input("URL: ")).strip()
    if args.solo:
        url = url.split("&list=")[0]
    try:
        tipo, url = detectar_tipo(url)
    except ValueError as e:
        print(f"Error: {e}")
        return 1

    carpeta = Path.cwd()
    album = None
    urls = [url]
    if tipo == "playlist":
        try:
            pl = Playlist(url)
            urls = list(pl.video_urls)
            album = pl.title
        except Exception as e:
            print(f"No pude leer la playlist (¿es privada?): {e}")
            return 1
        print(f"Playlist: {album} ({len(urls)} videos)")

    fallos = []
    for i, u in enumerate(urls, 1):
        print(f"\n[{i}/{len(urls)}]")
        try:
            descargar(u, carpeta, album, f"{i}/{len(urls)}" if album else None)
        except Exception as e:  # un video caído no detiene el resto
            print(f"  Error: {e}")
            fallos.append(u)

    print(f"\nTerminado: {len(urls) - len(fallos)} correctos, {len(fallos)} con error.")
    for u in fallos:
        print(f"  {u}")
    return 1 if fallos or not urls else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCancelado.")
        sys.exit(130)
