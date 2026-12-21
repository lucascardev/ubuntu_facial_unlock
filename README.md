# Facial Unlock para Ubuntu

Aplicativo em português para usar a webcam no desbloqueio de uma sessão GNOME já aberta e nas solicitações de senha do `sudo` no terminal gráfico local. Se o Howdy reconhecer o rosto, o fluxo de autenticação pode prosseguir sem senha. Se o reconhecimento falhar, o serviço segue para a senha. Os dois recursos são ativados separadamente.

A configuração é vinculada à conta local que fez o cadastro. Ela abrange `gdm-password` para a tela de bloqueio e `sudo` e `sudo-i` para o terminal gráfico. O primeiro login, o console virtual e o SSH seguem o fluxo normal do sistema. O `sudo` continua aplicando as regras do `sudoers` e o cache de autenticação. Para a tela de bloqueio, o app exige GDM com suporte a `GDM_AUTH_SESSION_ID`, presente no GDM 51 do Ubuntu 26.10. [GDM](https://gitlab.gnome.org/GNOME/gdm/-/blob/main/daemon/gdm-session-worker.c) · [sudoers](https://www.sudo.ws/docs/man/sudoers.man/)

O Howdy guarda os modelos biométricos localmente. Uma webcam comum é suficiente para usar o app, mas o Howdy documenta que uma foto pode ser aceita. Ativar essa opção para o `sudo` permite que um reconhecimento bem-sucedido autorize comandos já concedidos à sua conta. [Segurança do Howdy](https://github.com/boltgolt/howdy#-a-note-on-security)

## Instalação

Instale o Howdy com o módulo PAM nativo `pam_howdy.so`. Mantenha o perfil global do Howdy desativado para que a autenticação facial seja usada apenas nos serviços configurados pelo app. Se estiver compilando o Howdy, use `-Dinstall_pam_config=false`. [Opções de compilação do Howdy](https://github.com/boltgolt/howdy/blob/master/meson.options)

No Ubuntu 26.10, o [PPA de terceiros UbuntuHandbook](https://ppa.launchpadcontent.net/ubuntuhandbook1/howdy/ubuntu/dists/) oferece o pacote Howdy 3 para `stonking`. Para instalar por essa opção:

```bash
sudo sh -c 'add-apt-repository -y ppa:ubuntuhandbook1/howdy && apt-get install -y howdy libinireader0 build-essential libpam0g-dev libsystemd-dev python3-gi gir1.2-gtk-4.0 && pam-auth-update --disable howdy'
```

No Howdy, configure `[video]` com o `device_path` da webcam. Use o link persistente de `/dev/v4l/by-path/`, se disponível, ou o dispositivo de captura, por exemplo `/dev/video0`. Em `[core]`, mantenha `workaround = off` para que a leitura do rosto termine antes do pedido de senha.

```bash
sudo howdy config
make
sudo make install
facial-unlock estado
```

A instalação copia o app, o lançador e o módulo. A ativação do PAM acontece depois do cadastro.

## Cadastro e ativação

Abra **Desbloqueio facial** no menu do GNOME. Cadastre o rosto, confirme que a webcam funciona em **Testar câmera** e escolha onde quer ativar o reconhecimento. Você também pode usar o terminal:

```bash
facial-unlock cadastrar
facial-unlock testar
facial-unlock ativar            # Tela de bloqueio
facial-unlock ativar-terminal   # sudo e sudo -i no terminal gráfico
```

Bloqueie a sessão com `Super+L` para testar o desbloqueio. Em um terminal do GNOME, rode `sudo -k` e depois `sudo -v` para testar a autenticação sem reutilizar o cache. Se o rosto não for reconhecido, aguarde a solicitação de senha.

## Desativação

Rode `facial-unlock desativar` para a tela de bloqueio ou `facial-unlock desativar-terminal` para o `sudo`. Os comandos removem os blocos inseridos pelo app. Use `facial-unlock apagar` para excluir os modelos faciais da sua conta do Howdy.

## Verificação do projeto

```bash
make check
```

Os testes cobrem a geração e a reversão dos blocos PAM. A leitura biométrica e o desbloqueio real exigem a sessão gráfica e a webcam do computador de destino.
