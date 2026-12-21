#!/usr/bin/python3 -I
"""Restrinja esta instalação à conta local que iniciou o sudo ou pkexec."""
import grp
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys

# Only the administrator's private group can run the manager and see its
# launcher. PAM, Howdy and legacy helper files are used by root.
PRIVATE = {
    "/usr/bin/facial-unlock": 0o750,
    "/usr/share/applications/facial-unlock.desktop": 0o640,
    "/usr/share/gnome-shell/extensions/facial-unlock@lucascardev": 0o750,
    "/usr/lib/facial-unlock": 0o750,
}
ROOT_ONLY = {
    "/usr/bin/howdy": 0o700,
    "/usr/lib/howdy": 0o700,
    "/usr/lib/security/howdy": 0o700,
}
LEGACY = ("/usr/local/bin/facial-unlock.pre-deb", "/usr/local/lib/facial-unlock")
DPKG = "/usr/bin/dpkg-statoverride"


def owner():
    raw = os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID", "")
    if os.geteuid() or not raw.isdigit() or int(raw) < 1000:
        sys.exit("Execute com sudo a partir da conta que deve ter acesso.")
    user = pwd.getpwuid(int(raw))
    group = grp.getgrgid(user.pw_gid)
    if (not re.fullmatch(r"[a-z_][a-z0-9_-]*", user.pw_name)
            or group.gr_name != user.pw_name or set(group.gr_mem) - {user.pw_name}
            or any(p.pw_gid == user.pw_gid and p.pw_uid != user.pw_uid for p in pwd.getpwall())):
        sys.exit("É necessário um grupo primário privado com o mesmo nome da conta.")
    for service in ("sudo", "sudo-i", "gdm-password", "polkit-1"):
        path = Path("/etc/pam.d") / service
        if path.is_file():
            for line in path.read_text().splitlines():
                if "pam_facial_unlock.so " in line and not line.lstrip().startswith("#"):
                    fields = line.split("pam_facial_unlock.so ", 1)[1].split()
                    if fields[:2] != [user.pw_name, raw]:
                        sys.exit("Já existe uma integração para outra conta.")
    return user


def check(path):
    info = path.lstat()
    if (not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))
            or info.st_uid != 0 or path.resolve(strict=True) != path
            or info.st_mode & 0o022):
        sys.exit(f"Caminho inesperado ou permissões inseguras em {path}")


def main():
    user = owner()
    model = Path("/usr/share/dlib") / (user.pw_name + ".dat")
    if model.exists():
        check(model)
        model.chmod(0o600)
    pending = []
    for name, mode in {**PRIVATE, **ROOT_ONLY}.items():
        path = Path(name)
        check(path)
        group = user.pw_name if name in PRIVATE else "root"
        current = subprocess.run([DPKG, "--list", name], capture_output=True, text=True)
        if current.returncode == 0:
            if current.stdout.split() != ["root", group, f"{mode:o}", name]:
                sys.exit(f"Regra preexistente em {path}. Verifique antes de prosseguir.")
        elif current.returncode != 1:
            sys.exit(current.stderr)
        pending.append((path, group, mode, current.returncode == 1))
    for path, group, mode, add in pending:
        if add:
            subprocess.run([DPKG, "--update", "--add", "root", group, f"{mode:o}", path],
                           check=True)
        else:
            os.chown(path, 0, grp.getgrnam(group).gr_gid)
            path.chmod(mode)
    for name in LEGACY:
        path = Path(name)
        if path.exists():
            check(path)
            path.chmod(0o700)
    print(f"Acesso restrito a {user.pw_name} e root.")


if __name__ == "__main__":
    main()
