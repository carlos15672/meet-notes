"""Install the public ONNX speaker models used by live captures."""
import hashlib
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "backend" / "modelos" / "diarizacion"
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
ARCHIVE = "sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
MODEL = "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"
EMBEDDING = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
ARCHIVE_SHA256 = "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488"
EMBEDDING_SHA256 = "f1ee61be04000b50392a63442e5dd9feaea7e81dddd494d3647cf1c3d88a1498"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, path, expected):
    if path.is_file() and sha256(path) == expected:
        print(f"Disponible: {path.name}", flush=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".partial")
    request = urllib.request.Request(url, headers={"User-Agent": "meet-notes/1.0"})
    print(f"Descargando {path.name}...", flush=True)
    with urllib.request.urlopen(request, timeout=90) as response, partial.open("wb") as output:
        for block in iter(lambda: response.read(1024 * 1024), b""):
            output.write(block)
    if sha256(partial) != expected:
        raise RuntimeError(f"La descarga de {path.name} no coincide con su SHA256.")
    partial.replace(path)


def main():
    archive = DEST / ARCHIVE
    download(f"{BASE}/speaker-segmentation-models/{ARCHIVE}", archive, ARCHIVE_SHA256)
    model = DEST / MODEL
    if not model.is_file():
        with tarfile.open(archive, "r:bz2") as source:
            member = source.getmember(MODEL)
            if not member.isfile():
                raise RuntimeError("El modelo de segmentación no está en el archivo.")
            model.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as input_file, model.open("wb") as output:
                for block in iter(lambda: input_file.read(1024 * 1024), b""):
                    output.write(block)
    download(f"{BASE}/speaker-recongition-models/{EMBEDDING}", DEST / "embedding.onnx", EMBEDDING_SHA256)
    sys.path.insert(0, str(ROOT / "backend"))
    from speaker_diarization import available
    if not available():
        raise RuntimeError("Los modelos de hablantes no están disponibles.")
    print("Modelos locales de hablantes listos.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"No se pudieron preparar los modelos de hablantes: {error}", file=sys.stderr)
        sys.exit(1)
