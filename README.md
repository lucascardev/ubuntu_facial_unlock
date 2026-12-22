# Facial Unlock para Ubuntu

[Guia de instalação e uso](https://lucascardev.github.io/ubuntu_facial_unlock/)

Aplicativo em português para usar a webcam no desbloqueio de uma sessão GNOME já aberta, nas solicitações do `sudo` e nos prompts gráficos de administração do Polkit. Se o Howdy reconhecer o rosto, a autenticação pode prosseguir sem senha. Se o reconhecimento falhar, o serviço pede a senha. Cada integração pode ser ativada separadamente.

A configuração é vinculada à conta local que fez o cadastro. O primeiro login, o console virtual e o SSH seguem o fluxo normal do sistema. O `sudo` continua aplicando as regras do `sudoers` e o cache de autenticação. As animações gráficas foram feitas para o GNOME Shell 51, e o desbloqueio exige um GDM que informe a sessão de origem. O Polkit usa o agente gráfico local do GNOME e mantém suas regras de autorização. [GDM](https://gitlab.gnome.org/GNOME/gdm/-/blob/main/daemon/gdm-session-worker.c) · [sudoers](https://www.sudo.ws/docs/man/sudoers.man/) · [Extensões do GNOME Shell](https://gjs.guide/extensions/topics/session-modes.html)

O Howdy guarda os modelos biométricos localmente. Uma webcam comum é suficiente para usar o app, mas o Howdy documenta que uma foto pode ser aceita. Ativar essa opção para o `sudo` permite que um reconhecimento bem-sucedido autorize comandos já concedidos à sua conta. [Segurança do Howdy](https://github.com/boltgolt/howdy#-a-note-on-security)

## Instalação no Ubuntu 26.10 amd64

[Baixe o pacote completo com Howdy](https://github.com/lucascardev/ubuntu_facial_unlock/releases/latest/download/facial-unlock_amd64.deb) e o [arquivo SHA256SUMS](https://github.com/lucascardev/ubuntu_facial_unlock/releases/latest/download/SHA256SUMS). Na pasta onde salvou os dois, execute:

```bash
sha256sum -c SHA256SUMS && sudo apt install ./facial-unlock_amd64.deb
```

O arquivo inclui o Howdy 3, o módulo PAM nativo, a biblioteca Python do dlib e os três modelos genéricos de reconhecimento. O APT instala as bibliotecas restantes dos repositórios do Ubuntu. A instalação do pacote pronto dispensa o PPA do Howdy. O pacote foi preparado para Python 3.14 e GNOME Shell 51 em computadores x86-64.

Se o Howdy separado já estiver instalado, o APT propõe removê-lo ao instalar o Facial Unlock, que passa a fornecer o motor. Revise a proposta do APT. O instalador mantém a configuração existente em `/etc/howdy/config.ini` e os cadastros locais em `/usr/share/dlib`. Se você usa uma integração PAM personalizada com o Howdy fora deste aplicativo, revise-a antes da migração. O aplicativo não habilita o perfil global do Howdy.

Na primeira instalação, a câmera é configurada quando há um único dispositivo de captura. Se houver várias câmeras, consulte `v4l2-ctl --list-devices` e rode `sudo howdy set device_path /dev/video0` com o dispositivo escolhido.

## Ferramenta de configurações do Ubuntu

O mesmo pacote serve para instalações novas e atualizações. Os lançadores antigos reconhecidos em `/usr/local` recebem o sufixo `.pre-deb`. Abra um novo terminal após a migração.

Pressione **Super** e procure **Desbloqueio facial**. A janela de preferências tem três abas.

- **Acesso** controla a tela de bloqueio, o terminal, os prompts do sistema e a extensão do GNOME.
- **Rosto e Wi-Fi** reúne o teste da webcam, os cadastros e as redes confiáveis.
- **Atualizações** verifica e instala versões publicadas no GitHub.

As operações administrativas abrem um terminal para confirmação. Com a extensão ativa, o menu de **Configurações rápidas** do GNOME 51 também abre a janela durante a sessão desbloqueada. Saia e entre novamente na sessão para carregar a extensão instalada ou atualizada. Se necessário, ative **Atalho e animações** na aba **Acesso**. A ferramenta tem uma janela própria, separada da barra lateral das Configurações do GNOME.

### Restringir a instalação a uma conta local

Em um computador compartilhado, a pessoa que administra o aplicativo pode executar o comando abaixo na pasta do projeto, pela própria conta, depois de instalar o pacote completo. A conta precisa ter um grupo primário privado com o mesmo nome.

```bash
sudo /usr/bin/python3 -I restringir-acesso.py
```

O script restringe o aplicativo, o lançador e a extensão do GNOME ao grupo privado dessa conta e ao root. Os auxiliares do Howdy e o cadastro facial existente da conta ficam acessíveis apenas ao root. O script registra as permissões dos caminhos do pacote com `dpkg-statoverride`. Mantenha o grupo privado e reaplique a restrição após reinstalar o Ubuntu. Administradores com acesso root podem modificar essas regras. Em sessões já abertas de outras contas, o ícone pode ficar visível até o próximo login.

### Compilar a partir do código-fonte

Com Git instalado, execute:

```bash
git clone https://github.com/lucascardev/ubuntu_facial_unlock.git &&
    bash ubuntu_facial_unlock/install.sh
```

Para gerar apenas `build/facial-unlock_amd64.deb` em uma cópia Git com as dependências de compilação instaladas, rode `make deb`. O processo extrai versões fixas dos arquivos originais do [UbuntuHandbook](https://ppa.launchpadcontent.net/ubuntuhandbook1/howdy/ubuntu/pool/main/), verificando o SHA-256 antes da extração. As licenças dos componentes integrados ficam em `/usr/share/doc/facial-unlock`. A compilação testa o carregamento dos três modelos públicos e rejeita arquivos de cadastro no pacote.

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

Por padrão, nos prompts gráficos do sistema, confira a ação exibida e digite `ROSTO` para iniciar a leitura facial. Digite `SENHA` para seguir diretamente para a senha administrativa.

Para iniciar a câmera sem digitar nada em cada solicitação, ative **Leitura automática no Polkit** na aba **Acesso** após habilitar as ferramentas do sistema. Pelo terminal, use `facial-unlock sistema-automatico`. Nesse modo, uma solicitação inesperada pode ser autorizada apenas porque a câmera reconheceu seu rosto. A leitura continua limitada à sua conta na sessão gráfica local desbloqueada. Em caso de falha, o sistema pede a senha.

Teste com `pkexec /usr/bin/true`. O comando termina sem saída quando autorizado. Para voltar à confirmação manual, use `facial-unlock sistema-confirmar`.

### Senha periódica e Wi-Fi confiável

Depois de seis horas desde a última senha aceita pelo GNOME, o próximo desbloqueio pede a senha. O prazo inclui o tempo em suspensão e só é renovado pela senha. O primeiro login após reiniciar continua no fluxo normal.

Para cadastrar uma rede WPA2/WPA3 pessoal, use o mesmo ponto de acesso em que digitou a senha do GNOME há menos de seis horas. Se precisar renovar a confirmação, bloqueie a tela, cubra a webcam e desbloqueie com a senha. O cadastro da rede não reinicia o prazo. Para confirmar, execute o comando abaixo.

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

Para desinstalar o pacote, rode `sudo apt remove facial-unlock`. A remoção também desinstala o Howdy integrado e retira os blocos PAM gerenciados pelo aplicativo e a configuração específica do Polkit. Os modelos do Howdy e as redes confiáveis ficam preservados.

## Verificação do projeto

```bash
make check
```

Os testes cobrem a geração, migração e remoção dos blocos PAM, a política de senha e as atualizações. A leitura biométrica e o desbloqueio real exigem a sessão gráfica e a webcam do computador de destino.
