# Facial Unlock para Ubuntu

Aplicativo em português para usar a webcam no desbloqueio de uma sessão GNOME já aberta, nas solicitações do `sudo` e nos prompts gráficos de administração do Polkit. Se o Howdy reconhecer o rosto, a autenticação pode prosseguir sem senha. Se o reconhecimento falhar, o serviço pede a senha. Cada integração pode ser ativada separadamente.

A configuração é vinculada à conta local que fez o cadastro. O primeiro login, o console virtual e o SSH seguem o fluxo normal do sistema. O `sudo` continua aplicando as regras do `sudoers` e o cache de autenticação. As animações gráficas foram feitas para o GNOME Shell 51, e o desbloqueio exige um GDM que informe a sessão de origem. O Polkit usa o agente gráfico local do GNOME e mantém suas regras de autorização. [GDM](https://gitlab.gnome.org/GNOME/gdm/-/blob/main/daemon/gdm-session-worker.c) · [sudoers](https://www.sudo.ws/docs/man/sudoers.man/) · [Extensões do GNOME Shell](https://gjs.guide/extensions/topics/session-modes.html)

O Howdy guarda os modelos biométricos localmente. Uma webcam comum é suficiente para usar o app, mas o Howdy documenta que uma foto pode ser aceita. Ativar essa opção para o `sudo` permite que um reconhecimento bem-sucedido autorize comandos já concedidos à sua conta. [Segurança do Howdy](https://github.com/boltgolt/howdy#-a-note-on-security)

## Instalação

No Ubuntu amd64 com GNOME, cole o bloco abaixo no terminal da sua conta. Ele baixa o projeto e roda o instalador. O script usa `sudo` para instalar o Howdy do PPA de terceiros UbuntuHandbook, as dependências, o aplicativo, o lançador e o módulo PAM. [Versões do Ubuntu no PPA](https://ppa.launchpadcontent.net/ubuntuhandbook1/howdy/ubuntu/dists/)

```bash
if ! command -v git >/dev/null; then
    sudo apt-get update && sudo apt-get install -y git
fi
git clone https://github.com/lucascardev/ubuntu_facial_unlock.git &&
    bash ubuntu_facial_unlock/install.sh
```

Se você já baixou o projeto, rode `bash install.sh` dentro da pasta do repositório.

O instalador configura a webcam quando encontra um único dispositivo de captura e ainda não há uma câmera configurada. Se houver várias, consulte `v4l2-ctl --list-devices` e rode `bash install.sh --camera /dev/video0` com o dispositivo escolhido. O perfil PAM global do Howdy é desativado. O cadastro e a ativação ficam disponíveis no aplicativo após a instalação.

## Ferramenta de configurações do Ubuntu

O instalador cria o pacote `build/facial-unlock_amd64.deb` e o instala pelo APT. Para migrar uma instalação anterior já configurada, rode `bash install.sh --update` na cópia Git atualizada. Os lançadores antigos reconhecidos em `/usr/local` recebem o sufixo `.pre-deb`. Abra um novo terminal após a migração.

Pressione **Super** e procure **Desbloqueio facial**. A janela de preferências tem três abas.

- **Acesso** controla a tela de bloqueio, o terminal, os prompts do sistema e a extensão do GNOME.
- **Rosto e Wi-Fi** reúne o teste da webcam, os cadastros e as redes confiáveis.
- **Atualizações** verifica e instala versões publicadas no GitHub.

As operações administrativas abrem um terminal para confirmação. Com a extensão ativa, o menu de **Configurações rápidas** do GNOME 51 também abre a janela durante a sessão desbloqueada. Saia e entre novamente na sessão para carregar a extensão instalada ou atualizada. Se necessário, ative **Atalho e animações** na aba **Acesso**. A ferramenta tem uma janela própria, separada da barra lateral das Configurações do GNOME.

Para gerar apenas o pacote em uma cópia Git com as dependências de compilação instaladas, rode `make deb`. Em um computador com o Howdy já configurado, instale com `sudo apt install ./build/facial-unlock_amd64.deb`. Em uma instalação nova use o instalador completo para configurar o PPA e a câmera.

## Cadastro e ativação

Na aba **Rosto e Wi-Fi**, cadastre o rosto e confirme que a webcam funciona em **Testar**. Escolha onde ativar o reconhecimento na aba **Acesso**. Você também pode usar o terminal:

```bash
facial-unlock cadastrar
facial-unlock testar
facial-unlock ativar            # Tela de bloqueio
facial-unlock ativar-terminal   # sudo e sudo -i no terminal gráfico
facial-unlock ativar-sistema    # Prompts gráficos do Polkit
```

Bloqueie a sessão com `Super+L` para testar o desbloqueio. Em um terminal do GNOME, rode `sudo -k` e depois `sudo -v` para testar a autenticação sem reutilizar o cache. Se o rosto não for reconhecido, aguarde a solicitação de senha.

Nos prompts gráficos do sistema, confira a ação exibida e digite `ROSTO` para iniciar a leitura facial. Digite `SENHA` para seguir diretamente para a senha administrativa.

### Senha periódica e Wi-Fi confiável

Depois de seis horas desde a última senha aceita pelo GNOME, o próximo desbloqueio pede a senha. O prazo inclui o tempo em suspensão e só é renovado pela senha. O primeiro login após reiniciar continua no fluxo normal.

Para liberar o desbloqueio facial após o prazo em casa, conecte-se a uma rede WPA2/WPA3 pessoal e bloqueie a tela. Mantenha a webcam coberta durante a tentativa e desbloqueie com a senha. Em até dois minutos, rode:

```bash
facial-unlock confiar-wifi
```

A exceção vale para o perfil salvo e o ponto de acesso em que você confirmou a senha. Se você usa repetidores ou uma rede mesh, cadastre cada ponto que deseja aceitar. Use `facial-unlock esquecer-wifi` para remover essas exceções.

### Atualizar uma instalação existente

Ao abrir **Desbloqueio facial**, o app consulta a branch `main` do GitHub via HTTPS. Você também pode clicar em **Verificar** na aba **Atualizações**. A versão corresponde ao identificador do commit. Se aparecer **Instalar**, clique para ver as mudanças no terminal. Confirme com `s` e autorize o `sudo` quando solicitado. Depois, reabra o app.

Pelo terminal, use `facial-unlock verificar` para consultar a versão e `facial-unlock atualizar-app` para instalar. A atualização usa uma pasta temporária, exige que a versão instalada faça parte do histórico da nova versão e executa os testes antes de instalar. O app confia no código publicado na branch e não verifica assinaturas de commits. Confira as mudanças antes de autorizar.

O atualizador preserva os rostos, a configuração do Howdy, as redes confiáveis e as integrações escolhidas. Não é preciso manter a pasta do projeto. O comando antigo `facial-unlock atualizar` apenas migra a configuração da tela de bloqueio.

**Se a sua versão ainda não tem o atualizador**, rode uma vez dentro da pasta Git do projeto com o app já instalado:

```bash
git pull --ff-only https://github.com/lucascardev/ubuntu_facial_unlock.git main &&
    bash install.sh --update
```

Para ativar os prompts gráficos pela primeira vez, rode `facial-unlock ativar-sistema` e confirme com `ROSTO`. Se as animações ainda estiverem desativadas, saia e entre novamente na sessão, depois rode `gnome-extensions enable facial-unlock@lucascardev`.

## Desativação

Rode `facial-unlock desativar` para a tela de bloqueio, `facial-unlock desativar-terminal` para o `sudo` ou `facial-unlock desativar-sistema` para os prompts gráficos. Use `facial-unlock apagar` para excluir os modelos faciais da sua conta do Howdy.

Para desinstalar o pacote, rode `sudo apt remove facial-unlock`. A remoção retira os blocos PAM gerenciados pelo aplicativo e a configuração específica do Polkit. Os modelos do Howdy e as redes confiáveis ficam preservados.

## Verificação do projeto

```bash
make check
```

Os testes cobrem a geração, migração e remoção dos blocos PAM, a política de senha e as atualizações. A leitura biométrica e o desbloqueio real exigem a sessão gráfica e a webcam do computador de destino.
