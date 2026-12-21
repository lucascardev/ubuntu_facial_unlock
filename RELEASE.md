## Desbloqueio facial para Ubuntu

Pacote para **Ubuntu 26.10 amd64 com GNOME 51**. A versão inclui preferências gráficas, atalho nas Configurações rápidas, desbloqueio da sessão e integrações opcionais com sudo e Polkit. O primeiro login usa senha.

### Primeira instalação

O Howdy é uma dependência externa. Para instalar as dependências, configurar a câmera e instalar esta versão, use o terminal da sua conta:

```bash
sudo apt update && sudo apt install git &&
git clone --branch v1.0.0 https://github.com/lucascardev/ubuntu_facial_unlock.git &&
bash ubuntu_facial_unlock/install.sh
```

O instalador adiciona o PPA de terceiros UbuntuHandbook para obter o Howdy. Depois, abra **Desbloqueio facial**, cadastre seu próprio rosto e escolha as integrações na aba **Acesso**. Saia e entre novamente na sessão para carregar a extensão.

### Se o Howdy 3 já está configurado

Baixe os dois arquivos abaixo, abra o terminal na pasta dos downloads e execute:

```bash
sha256sum -c SHA256SUMS && sudo apt install ./facial-unlock_amd64.deb
```

O pacote migra as integrações reconhecidas das versões anteriores. Cada computador mantém seus próprios cadastros. Para remover a ferramenta, use `sudo apt remove facial-unlock`.

**Segurança:** o pacote modifica a configuração de autenticação local. Uma webcam comum pode aceitar uma foto. Avalie esse risco antes de habilitar o reconhecimento para ações administrativas. [Informações do Howdy](https://github.com/boltgolt/howdy#-a-note-on-security)

Versão Debian `1.0+git1797889143.g43854838`. Código-fonte em [4385483](https://github.com/lucascardev/ubuntu_facial_unlock/commit/43854838a91dd88f0210782d01884d2b674c86a1).
