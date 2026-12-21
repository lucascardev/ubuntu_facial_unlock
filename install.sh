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
[[ ${ID:-} == ubuntu && ${VERSION_ID:-} == 26.10 ]] || error 'O Howdy integrado requer Ubuntu 26.10.'
[[ $(dpkg --print-architecture) == amd64 ]] ||
    error 'O pacote nativo do Howdy usado pelo instalador exige Ubuntu amd64.'

if [[ -n $camera ]]; then
    [[ -c $camera && $(realpath -- "$camera") =~ ^/dev/video[0-9]+$ ]] ||
        error "Dispositivo V4L2 inválido: $camera"
fi

revision=$(git -C "$project_dir" rev-parse --verify HEAD 2>/dev/null || printf unknown)
if $update; then
    [[ ( -x /usr/local/bin/facial-unlock || -x /usr/bin/facial-unlock ) && -f /etc/howdy/config.ini ]] ||
        error 'Para a primeira instalação, rode bash install.sh.'
    [[ $revision =~ ^[0-9a-f]{40}$ ]] || error 'Atualize usando uma cópia Git do projeto.'
else
    sudo apt-get update
    sudo apt-get install -y git ca-certificates build-essential libpam0g-dev libsystemd-dev python3
fi

printf 'Compilando e instalando o Facial Unlock…\n'
make -C "$project_dir" -B deb
sudo apt-get install --reinstall "$project_dir/build/facial-unlock_amd64.deb"

if $update; then
    printf 'Aplicativo atualizado. Seus cadastros e configurações foram mantidos.\n'
    /usr/bin/facial-unlock estado
    exit 0
fi

if [[ -n $camera ]]; then
    sudo /usr/bin/howdy set device_path "$camera"
fi

printf '\nInstalação concluída. Cadastros existentes foram mantidos. Abra Desbloqueio facial para gerenciar o acesso.\n'
/usr/bin/facial-unlock estado
if command -v gnome-extensions >/dev/null; then
    if ! gnome-extensions enable facial-unlock@lucascardev 2>/dev/null; then
        printf 'Para ativar as animações, entre novamente na sessão e rode gnome-extensions enable facial-unlock@lucascardev.\n'
    fi
fi
