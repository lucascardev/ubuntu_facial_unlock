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

APP = Path("/usr/bin/facial-unlock")
GUARD = Path("/usr/lib/facial-unlock/pam_facial_unlock.so")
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
    rf"(?P<user>[-\w.]+) (?P<uid>[0-9]+)(?P<lock> lock)?(?P<auto> auto)?\n"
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
         "confiar-wifi", "esquecer-wifi", "sistema-automatico", "sistema-confirmar", *TOGGLES)


def managed_block(content):
    block = BLOCK.search(content)
    count = content.count(BEGIN) + content.count(END)
    if count != (2 if block else 0):
        raise ValueError("O bloco PAM do facial-unlock está incompleto ou foi editado.")
    if block:
        timed = bool(block["lock"])
        stopped = bool(block["stop"])
        expected = "3" if timed else "2" if stopped else "1"
        if ((block["auto"] and (timed or not stopped)) or block["skip"] != expected or bool(block["include"]) != timed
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


def system_mode_content(content, account, automatic):
    block = managed_block(content)
    if not block or block["skip"] != "2" or (block["user"], block["uid"]) != (
            account.pw_name, str(account.pw_uid)):
        raise ValueError("Ative as ferramentas do sistema para sua conta primeiro.")
    end = block.end("uid")
    suffix = block.end("auto") if block["auto"] else end
    return content[:end] + (" auto" if automatic else "") + content[suffix:]


def set_system_mode(account, automatic):
    directory = os.open(PAM.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        if POLKIT.is_symlink() or not POLKIT.is_file():
            raise ValueError("Ative as ferramentas do sistema para sua conta primeiro.")
        content = trusted_file(POLKIT).read_bytes().decode()
        updated = system_mode_content(content, account, automatic)
        if updated != content:
            atomic_write(POLKIT, updated)
            os.fsync(directory)
    finally:
        os.close(directory)
    print("Polkit · Leitura automática" if automatic else "Polkit · Confirmação com ROSTO")


def package_content(content, service, remove):
    """Migrate only the recognized PAM block, preserving local rules around it."""
    start = content.find(BEGIN)
    end = content.find(END, start) + len(END)
    if start < 0 or end <= start:
        managed_block(content)
        return content
    normalized = (content[:start] + content[start:end].replace(
        "/usr/local/lib/facial-unlock/pam_facial_unlock.so", str(GUARD)) + content[end:])
    block = managed_block(normalized)
    if remove:
        return remove_block(normalized)
    if service == "gdm-password" and not block["lock"]:
        account = pwd.getpwuid(int(block["uid"]))
        if account.pw_name != block["user"]:
            raise ValueError("A conta configurada no GDM mudou.")
        return add_block(normalized, COMMON_AUTH.read_text(), account, howdy_module())
    return normalized


def package_integrations(remove):
    directory = os.open(PAM.parent, os.O_RDONLY | os.O_DIRECTORY)
    applied = []
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        changes = []
        for path in (PAM, *SUDO_PAM, POLKIT):
            if not path.is_file():
                continue
            original = path.read_bytes().decode()
            updated = package_content(original, path.name, remove)
            if original != updated:
                if path.is_symlink():
                    raise ValueError(f"Link inesperado em {path}")
                trusted_file(path)
                changes.append((path, original, updated))
        for path, original, updated in changes:
            atomic_write(path, updated)
            applied.append((path, original))
        os.fsync(directory)
        if remove and POLKIT_DROPIN.exists():
            polkit_dropin(None)
    except Exception:
        for path, original in reversed(applied):
            atomic_write(path, original)
        raise
    finally:
        os.close(directory)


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
        if paths == (POLKIT,) and users != {None}:
            state += " · Leitura automática" if managed_block(POLKIT.read_text())["auto"] else " · Confirmação com ROSTO"
        integrations.append(f"{label} · {state}")
    backend = "Instalado" if any(Path(path).is_file() for path in ("/usr/bin/howdy", "/usr/local/bin/howdy")) else "Instalação pendente"
    cameras = ", ".join(path.name for path in sorted(Path("/dev").glob("video[0-9]*"))) or "Nenhuma acessível"
    return "\n".join([*integrations, f"Howdy · {backend}", f"Câmeras V4L2 · {cameras}"])


def admin_action(command):
    account = invoking_account()
    if os.geteuid() != 0:
        if not APP.is_file():
            raise ValueError("Instale o aplicativo com bash install.sh.")
        trusted_file(APP)
        return subprocess.run(["/usr/bin/sudo", "--", APP, command], check=False).returncode
    if command in {"sistema-automatico", "sistema-confirmar"}:
        set_system_mode(account, command == "sistema-automatico")
        return 0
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
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, GLib, Gtk
    from threading import Thread

    if Gdk.Display.get_default() is None:
        raise ValueError("Abra o aplicativo em uma sessão gráfica.")

    app = Adw.Application(application_id="local.facialunlock.Manager")

    def activate(application):
        if application.get_active_window():
            application.get_active_window().present()
            return
        window = Adw.ApplicationWindow(application=application, title="Desbloqueio facial")
        window.set_icon_name("facial-unlock")
        window.set_default_size(630, 690)

        toasts = Adw.ToastOverlay()
        window.set_content(toasts)
        layout = Adw.ToolbarView()
        toasts.set_child(layout)
        stack = Adw.ViewStack()
        layout.set_content(stack)
        header = Adw.HeaderBar()
        logo = Gtk.Image.new_from_icon_name("facial-unlock")
        logo.set_pixel_size(30)
        logo.set_tooltip_text("Desbloqueio facial")
        header.pack_start(logo)
        header.set_title_widget(Adw.ViewSwitcher(stack=stack))
        layout.add_top_bar(header)

        def page(title, icon):
            item = Adw.PreferencesPage(title=title, icon_name=icon)
            stack.add_titled_with_icon(item, title, title, icon)
            return item

        def group(parent, title, description=None):
            item = Adw.PreferencesGroup(title=title, description=description)
            parent.add(item)
            return item

        def run_action(_button, command):
            try:
                subprocess.Popen(["/usr/bin/x-terminal-emulator", "-e", APP, "--terminal", command])
            except OSError as error:
                toasts.add_toast(Adw.Toast(title=str(error)))

        def row(parent, title, icon, label, command=None, subtitle=""):
            item = Adw.ActionRow(title=title, subtitle=subtitle, use_markup=False)
            item.add_prefix(Gtk.Image.new_from_icon_name(icon))
            button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            if command:
                button.connect("clicked", run_action, command)
            item.add_suffix(button)
            item.set_activatable_widget(button)
            parent.add(item)
            return item, button

        access = page("Acesso", "system-lock-screen-symbolic")
        personal = page("Rosto e Wi-Fi", "camera-web-symbolic")
        updates = page("Atualizações", "software-update-available-symbolic")
        services = group(access, "Onde usar o rosto",
                         "O primeiro login exige senha. Se a leitura falhar, use sua senha.")
        rows = []
        for title, icon, paths, suffix in (
            ("Tela de bloqueio", "system-lock-screen-symbolic", (PAM,), ""),
            ("Terminal (sudo)", "utilities-terminal-symbolic", SUDO_PAM, "-terminal"),
            ("Ferramentas do sistema", "preferences-system-symbolic", (POLKIT,), "-sistema"),
        ):
            item, button = row(services, title, icon, "Ativar")
            button.connect("clicked", lambda b, s=suffix: run_action(
                b, ("desativar" if b.get_label() == "Desativar" else "ativar") + s))
            rows.append((item, button, paths))

        mode, mode_button = row(services, "Leitura automática no Polkit", "camera-web-symbolic",
                                "Ativar", subtitle="Seu rosto poderá autorizar uma solicitação inesperada sem um clique.")
        mode_button.connect("clicked", lambda b: run_action(
            b, "sistema-confirmar" if b.get_label() == "Desativar" else "sistema-automatico"))

        appearance = group(access, "Integração com o GNOME")
        shell, toggle = row(appearance, "Atalho e animações", "preferences-desktop-symbolic", "Ativar",
                            subtitle="Configurações rápidas, bloqueio e prompts gráficos")
        extension = "facial-unlock@lucascardev"

        def toggle_shell(button):
            action = "disable" if button.get_label() == "Desativar" else "enable"
            try:
                subprocess.run(["/usr/bin/gnome-extensions", action, extension],
                               capture_output=True, check=True, timeout=4)
                refresh()
            except (OSError, subprocess.SubprocessError):
                toasts.add_toast(Adw.Toast(title="Saia da sessão e entre novamente para carregar a extensão."))

        toggle.connect("clicked", toggle_shell)
        group(access, "Segurança", "Uma webcam comum pode aceitar uma foto. "
              "Confira a ação antes de autorizar o acesso administrativo.")

        faces = group(personal, "Reconhecimento facial")
        camera, _ = row(faces, "Webcam", "camera-web-symbolic", "Testar", "testar")
        row(faces, "Novo rosto", "list-add-symbolic", "Cadastrar", "cadastrar")
        row(faces, "Rostos cadastrados", "avatar-default-symbolic", "Ver lista", "listar")
        _, clear = row(faces, "Todos os cadastros", "user-trash-symbolic", "Apagar", "apagar")
        clear.add_css_class("destructive-action")
        wifi = group(personal, "Wi-Fi confiável",
                     "Após seis horas, o desbloqueio exige senha fora das redes confiáveis. "
                     "Para confiar neste ponto de acesso, use a senha do GNOME nele e confirme antes de completar seis horas.")
        row(wifi, "Rede atual", "network-wireless-symbolic", "Confiar", "confiar-wifi")
        row(wifi, "Redes confiáveis", "edit-clear-symbolic", "Esquecer todas", "esquecer-wifi")

        def refresh(*_):
            mode.set_visible(False)
            for item, button, paths in rows:
                try:
                    users = {enrollment_for(path) for path in paths}
                    if paths == (POLKIT,) and users == {pwd.getpwuid(os.getuid()).pw_name}:
                        polkit = managed_block(POLKIT.read_text())
                        automatic = polkit and polkit["auto"]
                        mode_button.set_label("Desativar" if automatic else "Ativar")
                        mode.set_visible(True)
                    active = users != {None}
                    state = "Desativado"
                    if active:
                        state = "Configuração parcial" if len(users) > 1 else f"Ativado para {users.pop()}"
                    item.set_subtitle(state)
                    button.set_label("Desativar" if active else "Ativar")
                    button.set_sensitive(True)
                except (ValueError, OSError) as error:
                    button.set_sensitive(False)
                    item.set_subtitle(str(error))
            try:
                camera.set_subtitle(str(check_camera_config()))
            except (OSError, ValueError, configparser.Error) as error:
                camera.set_subtitle(str(error))
            settings = Gio.Settings.new("org.gnome.shell")
            enabled = extension in settings.get_strv("enabled-extensions")
            toggle.set_label("Desativar" if enabled else "Ativar")
            shell.set_subtitle("Extensões desativadas pelo GNOME" if settings.get_boolean("disable-user-extensions")
                               else "Configurações rápidas e animações na sessão")

        releases = group(updates, "Versão do aplicativo",
                         "O GitHub é consultado ao abrir. A instalação pede sua confirmação.")
        versions, verify = row(releases, "Facial Unlock", "software-update-available-symbolic", "Verificar")
        available_row, update = row(releases, "Nova versão", "folder-download-symbolic",
                                    "Instalar", "atualizar-app")
        update.add_css_class("suggested-action")

        def show_version(message, available):
            versions.set_subtitle(message)
            available_row.set_visible(available)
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
            available_row.set_visible(False)
            versions.set_subtitle("Consultando atualizações no GitHub…")
            Thread(target=query, daemon=True).start()

        verify.connect("clicked", check)
        check()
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
