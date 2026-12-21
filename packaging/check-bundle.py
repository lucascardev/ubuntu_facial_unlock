#!/usr/bin/python3 -I
"""Smoke test the packaged backend without camera access or root privileges."""
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

root = Path(sys.argv[1]).resolve()
backend = root / "usr/lib/howdy"
sys.path.insert(0, str(backend))
import dlib
import _dlib_pybind11
import paths_factory as paths

assert Path(dlib.__file__).is_relative_to(backend)
assert Path(_dlib_pybind11.__file__).is_relative_to(backend)
assert paths.user_model_path("test") == "/usr/share/dlib/test.dat"
models = {
    paths.shape_predictor_5_face_landmarks_path(): dlib.shape_predictor,
    paths.mmod_human_face_detector_path(): dlib.cnn_face_detection_model_v1,
    paths.dlib_face_recognition_resnet_model_v1_path(): dlib.face_recognition_model_v1,
}
assert set(root.rglob("*.dat")) == {root / path.lstrip("/") for path in models}
for model, load in models.items():
    load(str(root / model.lstrip("/")))
assert not (root / "etc/howdy/config.ini").exists()
assert not (root / "usr/share/pam-configs/howdy").exists()
assert (root / "usr/lib/security/howdy/pam_howdy.so").is_file()
subprocess.run(["/usr/bin/python3", "-EsB", backend / "cli.py", "--help"],
               check=True, stdout=subprocess.DEVNULL)
configure = runpy.run_path(str(root / "usr/lib/facial-unlock/setup-camera"))["configure"]
with tempfile.TemporaryDirectory() as temp:
    settings = Path(temp) / "howdy/config.ini"
    configure.__globals__["detect"] = lambda: "/dev/video7"
    configure(settings)
    assert "device_path = /dev/video7" in settings.read_text()
    assert "timeout = 8\n" in settings.read_text()
    settings.write_text("custom config\n")
    configure(settings)
    assert settings.read_text() == "custom config\n"
print("Howdy, dlib, três modelos, câmera e preservação de configuração verificados.")
