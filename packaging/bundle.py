#!/usr/bin/python3
"""Build from pinned UbuntuHandbook archives, never from local user data."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

BASE = "https://ppa.launchpadcontent.net/ubuntuhandbook1/howdy/ubuntu/pool/main/"
ARCHIVES = {
    "h/howdy/howdy_3.0.0+git20251003~0stonking1_all.deb":
        "1aa8865db48216212f537c865dd5abe837a0d357152a816222b56dce03282a57",
    "p/python-dlib/python3-dlib_19.24-0build1~2610_amd64.deb":
        "de6439701e26cebdfefa8ee54f3cfae1596f6fb87eb5e84cd1ff1cd981ab5bc5",
    "d/dlib-models/dlib-models_1.0.0-0build1~2610_all.deb":
        "f843165bb688de1ca35c5d36b29c8edad1aa3cb4e1ce202c7db9ccb563e7b9d5",
}
MODELS = ("shape_predictor_5_face_landmarks.dat", "mmod_human_face_detector.dat",
          "dlib_face_recognition_resnet_model_v1.dat")


def extract(directory):
    for source, digest in ARCHIVES.items():
        name = Path(source).name
        archive = Path("/var/cache/apt/archives") / name
        if not archive.is_file():
            archive = directory / name
            with urllib.request.urlopen(BASE + source.replace("+", "%2B"), timeout=60) as response:
                with archive.open("wb") as output:
                    shutil.copyfileobj(response, output)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise SystemExit(f"SHA-256 inválido para {name}")
        subprocess.run(["dpkg-deb", "-x", archive, directory], check=True)


def bundle(stage, directory):
    extract(directory)
    source = directory / "usr"
    backend = stage / "usr/lib/howdy"
    shutil.copytree(source / "lib/howdy", backend)
    module = Path("lib/security/howdy/pam_howdy.so")
    (stage / "usr" / module.parent).mkdir(parents=True)
    shutil.copyfile(source / module, stage / "usr" / module)
    cli = stage / "usr/bin/howdy"
    cli.write_text('#!/bin/sh\numask 077\nexec /usr/bin/python3 -EsB /usr/lib/howdy/cli.py "$@"\n')
    cli.chmod(0o755)
    config = (directory / "etc/howdy/config.ini").read_text().replace("timeout = 4\n", "timeout = 8\n")
    (stage / "usr/lib/facial-unlock/howdy.ini").write_text(config)
    # Keep the user model location used by the native PAM module. Ship the
    # three public models separately so a package upgrade cannot replace IDs.
    (stage / "usr/share/dlib").mkdir()
    models = backend / "models"
    models.mkdir()
    for name in MODELS:
        shutil.copyfile(source / "share/dlib" / name, models / name)
    paths = backend / "paths.py"
    paths.write_text(paths.read_text().replace('dlib_data_dir = PurePath("/usr/share/dlib")',
                                              'dlib_data_dir = PurePath("/usr/lib/howdy/models")')
                     .replace('PurePath("/usr/share/howdy")', 'PurePath("/usr/lib/howdy")'))
    python = source / "lib/python3/dist-packages"
    shutil.copytree(python / "dlib", backend / "dlib")
    shutil.copy(python / "_dlib_pybind11.cpython-314-x86_64-linux-gnu.so", backend)
    docs = stage / "usr/share/doc/facial-unlock"
    docs.mkdir(parents=True)
    for package in ("howdy", "python3-dlib", "dlib-models"):
        shutil.copyfile(source / "share/doc" / package / "copyright", docs / (package + ".copyright"))
    shutil.copyfile("packaging/howdy-license", docs / "howdy-license")
    for license_name in ("BSL-1.0", "CC0-1.0"):
        shutil.copyfile(Path("/usr/share/common-licenses") / license_name, docs / license_name)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        bundle(Path(sys.argv[1]), Path(temp))
