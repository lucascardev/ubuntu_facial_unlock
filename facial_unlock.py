#!/usr/bin/python3 -I
"""Gerenciamento do desbloqueio facial local no Ubuntu com GNOME."""

import argparse
import configparser
import fcntl
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile

APP = Path("/usr/local/bin/facial-unlock")
GUARD = Path("/usr/local/lib/facial-unlock/pam_facial_unlock.so")
POLICY = GUARD.with_name("policy.py")
PAM = Path("/etc/pam.d/gdm-password")
SUDO_PAM = (PAM.with_name("sudo"), PAM.with_name("sudo-i"))
POLKIT = PAM.with_name("polkit-1")
POLKIT_VENDOR = Path("/usr/lib/pam.d/polkit-1")
POLKIT_DROPIN = Path("/etc/systemd/system/polkit-agent-helper@.service.d/60-facial-unlock.conf")
POLKIT_UNIT = Path("/usr/lib/systemd/system/polkit-agent-helper@.service")
COMMON_AUTH = PAM.with_name("common-auth")
WORKER = Path("/usr/libexec/gdm-session-worker")
BEGIN = "# BEGIN facial-unlock"
END = "# END facial-unlock"
BLOCK = re.compile(
    rf"^{BEGIN}\n"
    rf"auth \[success=ignore default=(?P<skip>[123])\] {re.escape(str(GUARD))} "
    rf"(?P<user>[-\w.]+) (?P<uid>[0-9]+)(?P<lock> lock)?\n"
    rf"auth (?P<compare>sufficient|\[success=1 default=ignore\]) /[\w./+-]+/pam_howdy\.so\n"
    rf"(?P<stop>auth (?:optional|\[default=1\]) {re.escape(str(GUARD))} (?P=user) (?P=uid) stop\n)?"
    rf"(?P<confirm>auth sufficient {re.escape(str(GUARD))} (?P=user) (?P=uid) confirm\n)?"
    rf"(?:(?P<include>[^\S\n]*@include[^\S\n]+common-auth[^\S\n]*\n)"
    rf"auth optional {re.escape(str(GUARD))} (?P=user) (?P=uid) password\n)?"
    rf"{END}\n",
    re.MULTILINE | re.ASCII,
)
INCLUDE = re.compile(r"^\s*@include\s+common-auth\s*$")
STOCK_AUTH = {"pam_unix.so", "pam_sss.so", "pam_deny.so", "pam_permit.so", "pam_cap.so"}
TOGGLES = {
    "ativar": ((PAM,), True),
    "desativar": ((PAM,), False),
    "ativar-terminal": (SUDO_PAM, True),
    "desativar-terminal": (SUDO_PAM, False),
    "ativar-sistema": ((POLKIT,), True),
    "desativar-sistema": ((POLKIT,), False),
}
ADMIN = ("cadastrar", "listar", "testar", "apagar", "atualizar",
         "confiar-wifi", "esquecer-wifi", *TOGGLES)


def managed_block(content):
    block = BLOCK.search(content)
    count = content.count(BEGIN) + content.count(END)
    if count != (2 if block else 0):
        raise ValueError("O bloco PAM do facial-unlock está incompleto ou foi editado.")
    if block:
        timed = bool(block["lock"])
        stopped = bool(block["stop"])
        expected = "3" if timed else "2" if stopped else "1"
        if (block["skip"] != expected or bool(block["include"]) != timed
            or bool(block["confirm"]) != timed or (timed and not stopped)
            or ((block["compare"] == "sufficient") == timed)
            or (stopped and ("[default=1]" in block["stop"]) != timed)):
            raise ValueError("O fluxo do bloco PAM do facial-unlock foi editado.")
    return block


def active_lines(content):
    for line in content.splitlines():
        rule = line.split("#", 1)[0].strip()
        if rule:
            yield rule


def add_block(content, common_auth, account, module, service="gdm-password"):
    block = managed_block(content)
    rules = list(active_lines(common_auth))
    for rule in rules:
        match = re.fullmatch(r"-?auth\s+(?:\[[^\]]+\]|\S+)\s+(\S+)(?:\s+.*)?", rule)
        if not match or match[1] not in STOCK_AUTH:
            raise ValueError("common-auth contém uma política personalizada. A integração exige a pilha padrão compatível.")

    if block:
        content = remove_block(content)

    if any("howdy" in line.lower() or "facial-unlock" in line for line in active_lines(content)):
        raise ValueError(f"{service} já contém outra integração de reconhecimento facial.")

    lines = content.splitlines(keepends=True)
    anchors = [index for index, line in enumerate(lines) if INCLUDE.fullmatch(line.strip())]
    if len(anchors) != 1:
        raise ValueError(f"Não foi encontrada uma única inclusão de common-auth em {service}.")
    anchor = anchors[0]
    preceding = [line.split() for line in active_lines("".join(lines[:anchor]))]
    nologin = ["auth", "requisite", "pam_nologin.so"]
    nonroot = ["auth", "required", "pam_succeed_if.so", "user", "!=", "root", "quiet_success"]
    if service == "gdm-password":
        expected = preceding in ([nologin], [nologin, nonroot])
    else:
        expected = all(rule[0].lstrip("-") == "session" for rule in preceding)
    if not expected:
        raise ValueError(f"A pilha inicial de {service} difere da configuração compatível do Ubuntu.")
    for rule in active_lines("".join(lines[anchor + 1:])):
        fields = rule.split()
        includes = ("common-account", "common-session", "common-session-noninteractive", "common-password")
        if fields[0] == "@include" and (len(fields) != 2 or fields[1] not in includes):
            raise ValueError(f"{service} contém uma inclusão PAM desconhecida.")
        if fields[0].lstrip("-") == "auth" and (
            service != "gdm-password" or fields != ["auth", "optional", "pam_gnome_keyring.so"]
        ):
            raise ValueError(f"{service} contém regras adicionais de autenticação após common-auth.")

    identity = f"{GUARD} {account.pw_name} {account.pw_uid}"
    if service == "gdm-password":
        managed = (
            f"{BEGIN}\nauth [success=ignore default=3] {identity} lock\n"
            f"auth [success=1 default=ignore] {module}\n"
            f"auth [default=1] {identity} stop\n"
            f"auth sufficient {identity} confirm\n"
            f"{lines.pop(anchor)}auth optional {identity} password\n"
        )
    else:
        skip = 2 if service == "polkit-1" else 1
        managed = f"{BEGIN}\nauth [success=ignore default={skip}] {identity}\nauth sufficient {module}\n"
    if service == "polkit-1":
        managed += f"auth optional {identity} stop\n"
    lines.insert(anchor, managed + f"{END}\n")
    return "".join(lines)


def remove_block(content):
    block = managed_block(content)
    if not block:
        return content
    return content[:block.start()] + (block["include"] or "") + content[block.end():]


def trusted_file(path):
    resolved = path.resolve(strict=True)
    info = resolved.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Arquivo inválido: {path}")
    for item in (resolved, *resolved.parents):
        attributes = item.stat()
        if attributes.st_uid != 0 or attributes.st_mode & 0o022:
            raise ValueError(f"O caminho precisa ser controlado por root: {item}")
    return resolved


def howdy_binary():
    for path in (Path("/usr/bin/howdy"), Path("/usr/local/bin/howdy")):
        if path.is_file():
            trusted_file(path)
            return path
    raise ValueError("Instale o Howdy com o módulo PAM nativo antes de continuar.")


def howdy_module():
    modules = set()
    for directory in map(Path, ("/usr/lib", "/usr/local/lib", "/usr/lib64", "/usr/local/lib64")):
        for pattern in (
            "security/pam_howdy.so", "*/security/pam_howdy.so",
            "security/howdy/pam_howdy.so", "*/security/howdy/pam_howdy.so",
            "howdy/pam_howdy.so",
        ):
            modules.update(trusted_file(path) for path in directory.glob(pattern))
    if len(modules) != 1:
        raise ValueError("É preciso ter uma única instalação do módulo nativo pam_howdy.so.")
    module = modules.pop()
    if not re.fullmatch(r"/[\w./+-]+/pam_howdy\.so", str(module), re.ASCII):
        raise ValueError("O caminho do módulo Howdy não é compatível com a configuração PAM.")
    return module


def check_camera_config():
    candidates = {path.resolve() for path in (
        Path("/etc/howdy/config.ini"), Path("/usr/local/etc/howdy/config.ini"),
        Path("/usr/lib/security/howdy/config.ini"), Path("/usr/lib/howdy/config.ini"),
    ) if path.is_file()}
    if len(candidates) != 1:
        raise ValueError("É preciso ter uma única configuração do Howdy em um caminho compatível.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(trusted_file(candidates.pop()), encoding="utf-8")
    if config.get("core", "workaround", fallback="").strip().lower() != "off":
        raise ValueError("Defina workaround = off na seção [core] da configuração do Howdy.")
    if config.getboolean("core", "disabled", fallback=False):
        raise ValueError("Ative o backend Howdy com disabled = false na seção [core].")
    device = Path(config.get("video", "device_path", fallback=""))
    if not device.is_absolute() or not re.fullmatch(r"/dev/video[0-9]+", str(device.resolve())):
        raise ValueError("Defina device_path para o dispositivo V4L2 da webcam.")
    if not device.exists() or not stat.S_ISCHR(device.stat().st_mode):
        raise ValueError(f"A câmera configurada não está acessível: {device}")
    return device


def invoking_account():
    uid = int(os.environ["SUDO_UID"]) if os.geteuid() == 0 and "SUDO_UID" in os.environ else os.getuid()
    if uid < 1000:
        raise ValueError("Execute pela conta local que usará o desbloqueio facial.")
    account = pwd.getpwuid(uid)
    if not re.fullmatch(r"[-\w.]+", account.pw_name, re.ASCII):
        raise ValueError("O nome da conta é incompatível com PAM.")
    with Path("/etc/passwd").open() as passwd:
        local = any(line.split(":")[:3:2] == [account.pw_name, str(uid)] for line in passwd)
    if not local:
        raise ValueError("O desbloqueio facial exige uma conta local.")
    return account


def atomic_write(path, content, template=None):
    source = template or path
    info = source.stat() if source.exists() else None
    descriptor, temporary = tempfile.mkstemp(prefix=".facial-unlock-", dir=path.parent)
    temp = Path(temporary)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
            stream.flush()
            if info:
                os.fchown(stream.fileno(), info.st_uid, info.st_gid)
                shutil.copystat(source, temp)
            else:
                os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def polkit_dropin(device=None):
    if POLKIT_DROPIN.is_symlink():
        raise ValueError("A configuração do Facial Unlock no Polkit é um link simbólico.")
    original = None
    if POLKIT_DROPIN.is_file():
        original = trusted_file(POLKIT_DROPIN).read_text(encoding="utf-8")
        if not original.startswith(f"{BEGIN}\n"):
            raise ValueError("Já existe uma configuração personalizada no caminho do Facial Unlock para o Polkit.")
    if device is None:
        POLKIT_DROPIN.unlink(missing_ok=True)
    else:
        if not re.fullmatch(r"/dev/[a-zA-Z0-9_.:/+-]+", str(device)):
            raise ValueError("Escolha um caminho V4L2 compatível para o Polkit.")
        POLKIT_DROPIN.parent.mkdir(mode=0o755, exist_ok=True)
        atomic_write(POLKIT_DROPIN, f"{BEGIN}\n[Service]\nPrivateDevices=no\n"
                     f"DevicePolicy=strict\nDeviceAllow={device} rw\n"
                     f"ReadWritePaths=-/run/facial-unlock\n")
    try:
        subprocess.run(["/usr/bin/systemctl", "daemon-reload"], check=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        if original is None:
            POLKIT_DROPIN.unlink(missing_ok=True)
        else:
            atomic_write(POLKIT_DROPIN, original)
        raise


def set_integration(account, paths, enable, upgrading=False):
    module = None
    device = None
    if enable:
        if PAM in paths and b"GDM_AUTH_SESSION_ID\0" not in WORKER.read_bytes():
            raise ValueError("Esta versão do GDM não identifica a sessão de origem no PAM.")
        trusted_file(GUARD)
        module = howdy_module()
        if POLKIT in paths:
            trusted_file(POLKIT_UNIT)
            trusted_file(POLKIT_VENDOR)
        if not upgrading:
            device = check_camera_config()
    if enable and not upgrading:
        models = subprocess.run(
            [howdy_binary(), f"--user={account.pw_name}", "--plain", "list"],
            capture_output=True, text=True, check=False, timeout=15,
        )
        if models.returncode or not any(re.match(r"^[0-9]+,", line) for line in models.stdout.splitlines()):
            raise ValueError("Cadastre um rosto antes de ativar o desbloqueio.")
        print(f"Câmera configurada: {device}")
        print("Com uma webcam comum, o Howdy pode aceitar uma foto do rosto cadastrado.")
        if paths != (PAM,):
            print("O reconhecimento poderá autorizar ações administrativas já concedidas à sua conta.")
        if input("Digite ROSTO para confirmar e ativar: ").strip() != "ROSTO":
            raise ValueError("Ativação cancelada.")

    directory_fd = os.open(PAM.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory_fd, fcntl.LOCK_EX)
        changes = []
        common = COMMON_AUTH.read_text(encoding="utf-8") if enable else ""
        for path in paths:
            if path.is_symlink():
                raise ValueError(f"{path.name} é um link simbólico. Use a configuração normal do Ubuntu.")
            if not path.exists() and (path != POLKIT or not enable):
                continue
            source = path if path.exists() else POLKIT_VENDOR
            trusted_file(source)
            content = source.read_bytes().decode("utf-8")
            block = managed_block(content)
            if enable:
                if upgrading and not block:
                    continue
                if block and (block["user"], block["uid"]) != (account.pw_name, str(account.pw_uid)):
                    raise ValueError("Desative a configuração da outra conta antes de ativar para esta conta.")
                updated = add_block(content, common, account, module, path.name)
            else:
                updated = remove_block(content)
            if updated != content:
                changes.append((path, source, content, updated))

        applied = []
        try:
            for path, source, content, updated in changes:
                atomic_write(path, updated, source)
                applied.append((path, source, content))
            if POLKIT in paths:
                polkit_dropin(device if enable else None)
        except (OSError, ValueError, subprocess.SubprocessError):
            for path, source, content in reversed(applied):
                if path == source:
                    atomic_write(path, content)
                else:
                    path.unlink(missing_ok=True)
            raise
        if changes:
            os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    label = {(PAM,): "Tela de bloqueio", SUDO_PAM: "Terminal local (sudo)",
             (POLKIT,): "Ferramentas do sistema"}[paths]
    print(f"{label} · {'Ativado' if enable else 'Desativado'}")


def enrollment_for(path):
    block = managed_block(path.read_text(encoding="utf-8")) if path.is_file() else None
    if block:
        return block["user"]
    return None


def status():
    services = {"Tela de bloqueio": (PAM,), "Terminal local": SUDO_PAM,
                "Ferramentas do sistema": (POLKIT,)}
    integrations = []
    for label, paths in services.items():
        users = {enrollment_for(path) for path in paths}
        if users == {None}:
            state = "Desativado"
        elif len(users) == 1:
            state = f"Ativado para {next(iter(users))}"
        else:
            state = "Configuração parcial"
        if paths == (PAM,) and users != {None}:
            block = managed_block(PAM.read_text(encoding="utf-8"))
            if not block["include"]:
                state += " · Rode facial-unlock atualizar para aplicar o prazo de seis horas"
        integrations.append(f"{label} · {state}")
    backend = "Instalado" if any(Path(path).is_file() for path in ("/usr/bin/howdy", "/usr/local/bin/howdy")) else "Instalação pendente"
    cameras = ", ".join(path.name for path in sorted(Path("/dev").glob("video[0-9]*"))) or "Nenhuma acessível"
    return "\n".join([*integrations, f"Howdy · {backend}", f"Câmeras V4L2 · {cameras}"])


def admin_action(command):
    account = invoking_account()
    if os.geteuid() != 0:
        if not APP.is_file():
            raise ValueError("Instale o aplicativo com make e sudo make install.")
        trusted_file(APP)
        return subprocess.run(["/usr/bin/sudo", "--", APP, command], check=False).returncode
    if command in TOGGLES:
        paths, enable = TOGGLES[command]
        set_integration(account, paths, enable)
        return 0
    if command == "atualizar":
        if enrollment_for(PAM) == account.pw_name:
            set_integration(account, (PAM,), True, upgrading=True)
        return 0
    if command in {"confiar-wifi", "esquecer-wifi"}:
        trusted_file(POLICY)
        action = "trust" if command == "confiar-wifi" else "forget"
        return subprocess.run(
            ["/usr/bin/timeout", "8s", "/usr/bin/python3", "-I", POLICY, action, str(account.pw_uid)],
            check=False,
        ).returncode
    backend = howdy_binary()
    action = {"cadastrar": "add", "listar": "list", "testar": "test", "apagar": "clear"}[command]
    return subprocess.run([backend, f"--user={account.pw_name}", action], check=False).returncode


VERSION = GUARD.with_name("revision")
REPOSITORY = "https://github.com/lucascardev/ubuntu_facial_unlock.git"
REVISION = re.compile("[0-9a-f]{40}")


def installed_revision():
    if VERSION.is_file():
        revision = VERSION.read_text().strip()
        if REVISION.fullmatch(revision):
            return revision
    raise ValueError("Versão desconhecida. Rode bash install.sh --update na cópia Git do projeto.")


def check_update(install=False):
    if os.geteuid() == 0:
        raise ValueError("Execute a atualização pela sua conta, sem sudo.")
    current = installed_revision()
    # Ignore local Git URL rewrites, hooks and credentials when fetching public code.
    env = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}
    with tempfile.TemporaryDirectory(prefix="facial-unlock-") as directory:
        def git(*args):
            return subprocess.run(
                ["/usr/bin/git", "-c", "http.followRedirects=false", *args],
                env=env, cwd=directory, capture_output=True, text=True,
                check=True, timeout=30,
            ).stdout.strip()

        try:
            remote = git("ls-remote", "--exit-code", REPOSITORY, "refs/heads/main")
        except subprocess.SubprocessError as error:
            raise ValueError(f"Versão {current[:8]} · GitHub indisponível. Tente novamente.") from error
        latest, separator, ref = remote.partition("\t")
        if not separator or not REVISION.fullmatch(latest) or ref != "refs/heads/main":
            raise ValueError("Resposta de versão inválida do GitHub.")
        if current == latest:
            return f"Versão {current[:8]} atualizada.", False
        if not install:
            return f"Versão {current[:8]} · Disponível {latest[:8]}", True

        git("clone", "--no-checkout", "--single-branch", "--branch", "main",
            "--no-tags", REPOSITORY, ".")
        if git("rev-parse", "HEAD") != latest:
            raise ValueError("A versão mudou durante o download. Consulte novamente.")
        try:
            git("merge-base", "--is-ancestor", current, latest)
        except subprocess.CalledProcessError as error:
            raise ValueError("Histórico divergente. Atualização cancelada.") from error
        print(f"{REPOSITORY}\nVersão instalada {current}\nNova versão {latest}")
        print(git("log", "--oneline", "--max-count=10", f"{current}..{latest}"))
        if input("Instalar esta versão? [s/N] ").strip().lower() not in {"s", "sim"}:
            return "Atualização cancelada.", True
        git("checkout", "--detach", latest)
        subprocess.run(["/bin/bash", "install.sh", "--update"], cwd=directory, check=True)
        if installed_revision() != latest:
            raise ValueError("Não foi possível confirmar a versão instalada.")
        return f"Versão {latest[:8]} instalada. Reabra o aplicativo.", False


def graphical_app():
    if os.geteuid() == 0:
        raise ValueError("Abra a interface gráfica pela sua conta, sem sudo.")
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise ValueError("Abra em uma sessão gráfica ou rode facial-unlock --help.")
    import gi
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk
    from threading import Thread

    if Gdk.Display.get_default() is None:
        raise ValueError("Não foi possível conectar à sessão gráfica. Use facial-unlock --help para ver os comandos.")

    app = Gtk.Application(application_id="local.facialunlock.Manager")

    def activate(application):
        window = Gtk.ApplicationWindow(application=application, title="Desbloqueio facial")
        window.set_default_size(510, 505)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{edge}")(24)
        window.set_child(content)

        title = Gtk.Label(label="Desbloqueio facial", xalign=0)
        title.add_css_class("title-1")
        content.append(title)
        summary = Gtk.Label(xalign=0, wrap=True)
        summary.set_selectable(True)
        content.append(summary)
        feedback = Gtk.Label(xalign=0, wrap=True)
        feedback.add_css_class("error")

        def refresh(*_):
            try:
                summary.set_text(status())
            except (OSError, ValueError) as error:
                summary.set_text(str(error))

        def run_action(_button, command):
            try:
                subprocess.Popen(["/usr/bin/x-terminal-emulator", "-e", APP, "--terminal", command])
                feedback.set_text("")
            except OSError as error:
                feedback.set_text(f"Não foi possível abrir o terminal. {error}")

        for group in (
            (("Cadastrar rosto", "cadastrar"), ("Testar câmera", "testar")),
            (("Ver cadastros", "listar"), ("Apagar cadastros", "apagar")),
            (("Ativar tela de bloqueio", "ativar"), ("Desativar tela de bloqueio", "desativar")),
            (("Ativar sudo no terminal", "ativar-terminal"), ("Desativar sudo no terminal", "desativar-terminal")),
            (("Ativar ferramentas do sistema", "ativar-sistema"), ("Desativar ferramentas do sistema", "desativar-sistema")),
            (("Confiar neste Wi-Fi", "confiar-wifi"), ("Esquecer Wi-Fi confiáveis", "esquecer-wifi")),
        ):
            row = Gtk.Box(spacing=8, homogeneous=True)
            for label, command in group:
                button = Gtk.Button(label=label)
                button.connect("clicked", run_action, command)
                row.append(button)
            content.append(row)
        refresh_button = Gtk.Button(label="Atualizar estado", halign=Gtk.Align.START)
        refresh_button.connect("clicked", refresh)
        versions = Gtk.Label(xalign=0, wrap=True)
        content.append(versions)
        controls = Gtk.Box(spacing=8)
        controls.append(refresh_button)
        verify = Gtk.Button(label="Verificar atualizações")
        update = Gtk.Button(label="Instalar atualização")
        update.add_css_class("suggested-action")
        update.connect("clicked", run_action, "atualizar-app")
        controls.append(verify)
        controls.append(update)
        content.append(controls)

        def show_version(message, available):
            versions.set_text(message)
            update.set_visible(available)
            verify.set_sensitive(True)
            return GLib.SOURCE_REMOVE

        def query():
            try:
                result = check_update()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                result = str(error), False
            GLib.idle_add(show_version, *result)

        def check(*_):
            verify.set_sensitive(False)
            update.set_visible(False)
            versions.set_text("Consultando atualizações no GitHub…")
            Thread(target=query, daemon=True).start()

        verify.connect("clicked", check)
        check()
        content.append(feedback)
        window.connect("notify::is-active", refresh)
        refresh()
        window.present()

    app.connect("activate", activate)
    return app.run([])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comando", nargs="?", choices=("interface", "estado", "verificar", "atualizar-app", *ADMIN), default="interface")
    parser.add_argument("--terminal", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.comando == "interface":
            return graphical_app()
        if args.comando == "estado":
            print(status())
            return 0
        if args.comando in {"verificar", "atualizar-app"}:
            print(check_update(args.comando == "atualizar-app")[0])
            return 0
        return admin_action(args.comando)
    except (OSError, ValueError, KeyError, ImportError, configparser.Error, subprocess.SubprocessError) as error:
        print(f"Facial Unlock: {error}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nOperação cancelada.", file=sys.stderr)
        return 1
    finally:
        if args.terminal:
            try:
                input("\nPressione Enter para fechar…")
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == "__main__":
    raise SystemExit(main())
