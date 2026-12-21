#!/usr/bin/env bash
set -euo pipefail

usage() {
    printf 'Uso: bash install.sh [--camera /dev/videoN | --update]\n'
    printf 'Instala o Howdy, o aplicativo GNOME e o módulo PAM.\n'
}

error() {
    printf 'Instalação: %s\n' "$*" >&2
    exit 1
}

camera=''
update=false
case ${1:-} in
    -h|--help) usage; exit 0 ;;
    --update) [[ $# -eq 1 ]] || error "Use apenas --update."; update=true ;;
    --camera)
        [[ $# -eq 2 && -n $2 ]] || error 'Informe um dispositivo depois de --camera.'
        camera=$2
        ;;
    '') [[ $# -eq 0 ]] || error 'Argumento vazio.' ;;
    *) usage >&2; exit 1 ;;
esac

[[ $EUID -ne 0 ]] || error 'Execute o script pela sua conta. Ele chama sudo quando necessário.'
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ -f "$project_dir/Makefile" && -f "$project_dir/pam/session.c" ]] ||
    error 'Execute o script a partir de uma cópia completa do repositório.'

# shellcheck source=/etc/os-release
source /etc/os-release
[[ ${ID:-} == ubuntu ]] || error 'Este instalador usa os pacotes do Ubuntu.'
[[ $(dpkg --print-architecture) == amd64 ]] ||
    error 'O pacote nativo do Howdy usado pelo instalador exige Ubuntu amd64.'

if [[ -n $camera ]]; then
    [[ -c $camera && $(realpath -- "$camera") =~ ^/dev/video[0-9]+$ ]] ||
        error "Dispositivo V4L2 inválido: $camera"
fi

revision=$(git -C "$project_dir" rev-parse --verify HEAD 2>/dev/null || printf unknown)
if $update; then
    [[ -x /usr/local/bin/facial-unlock && -f /etc/howdy/config.ini ]] ||
        error 'Para a primeira instalação, rode bash install.sh.'
    [[ $revision =~ ^[0-9a-f]{40}$ ]] || error 'Atualize usando uma cópia Git do projeto.'
    make -C "$project_dir" check
    sudo -v
else
    printf 'Preparando os repositórios do Ubuntu e do Howdy…\n'
    sudo -v
    sudo apt-get update
    if ! command -v add-apt-repository >/dev/null; then
        sudo apt-get install -y software-properties-common
    fi
    sudo add-apt-repository --yes --no-update ppa:ubuntuhandbook1/howdy
    sudo apt-get update

    printf 'Instalando o Howdy e as dependências do aplicativo…\n'
    apt_status=0
    sudo apt-get install -y howdy libinireader0 build-essential libpam0g-dev libsystemd-dev \
        git python3-gi gir1.2-gtk-4.0 v4l-utils || apt_status=$?
    if [[ -f /usr/share/pam-configs/howdy ]]; then
        sudo pam-auth-update --disable howdy
    fi
    if grep -Eiq '^[[:space:]]*auth[[:space:]]+[^#]*howdy' /etc/pam.d/common-auth; then
        error 'O perfil global do Howdy ainda está ativo. Revise common-auth antes de continuar.'
    fi
    (( apt_status == 0 )) || exit "$apt_status"

fi

printf 'Compilando e instalando o Facial Unlock…\n'
make -C "$project_dir" -B install INSTALL='sudo install'
sudo systemd-tmpfiles --create /usr/lib/tmpfiles.d/facial-unlock.conf
sudo /usr/local/bin/facial-unlock atualizar

record_version() {
    local stamp
    stamp=$(mktemp)
    printf '%s\n' "$revision" > "$stamp"
    sudo install -m 0644 "$stamp" /usr/local/lib/facial-unlock/revision
    unlink "$stamp"
}

if $update; then
    record_version
    printf 'Aplicativo atualizado. Seus cadastros e configurações foram mantidos.\n'
    /usr/local/bin/facial-unlock estado
    exit 0
fi

config=/etc/howdy/config.ini
[[ -r $config ]] || error "O pacote Howdy não disponibilizou $config."
current_camera=$(awk -F= '/^[[:space:]]*device_path[[:space:]]*=/ {
    sub(/^[[:space:]]+/, "", $2)
    sub(/[[:space:]]+$/, "", $2)
    print $2
    exit
}' "$config")

if [[ -z $camera && ( -z $current_camera || $current_camera == none ) ]]; then
    capture_devices=()
    for device in /dev/video[0-9]*; do
        [[ -c $device ]] || continue
        if udevadm info --query=property --name="$device" |
            grep -E '^ID_V4L_CAPABILITIES=.*:capture:' >/dev/null; then
            capture_devices+=("$device")
        fi
    done
    if (( ${#capture_devices[@]} == 1 )); then
        camera=${capture_devices[0]}
        for link in /dev/v4l/by-id/* /dev/v4l/by-path/*; do
            [[ -L $link && $(realpath -- "$link") == "$camera" ]] || continue
            camera=$link
            break
        done
    fi
fi

if [[ -n $camera ]]; then
    sudo /usr/bin/howdy set device_path "$camera"
    printf 'Webcam configurada: %s\n' "$camera"
elif [[ ! -c $current_camera ]]; then
    printf 'Escolha a webcam com v4l2-ctl --list-devices e configure device_path em sudo howdy config.\n'
fi
sudo /usr/bin/howdy set workaround off
if grep -Eq '^timeout[[:space:]]*=[[:space:]]*4[[:space:]]*$' "$config"; then
    sudo /usr/bin/howdy set timeout 8
fi

record_version
printf '\nInstalação concluída. Cadastros existentes foram mantidos. Abra Desbloqueio facial para gerenciar o acesso.\n'
/usr/local/bin/facial-unlock estado
if command -v gnome-extensions >/dev/null; then
    if ! gnome-extensions enable facial-unlock@lucascardev 2>/dev/null; then
        printf 'Para ativar as animações, entre novamente na sessão e rode gnome-extensions enable facial-unlock@lucascardev.\n'
    fi
fi
