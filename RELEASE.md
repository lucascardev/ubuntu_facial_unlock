## Pacote completo com Howdy · Ubuntu 26.10 amd64

Na aba **Acesso**, você pode ativar a leitura automática do Polkit após habilitar as ferramentas do sistema. O padrão continua pedindo confirmação. No modo automático, uma solicitação inesperada pode ser autorizada quando a câmera reconhecer você. [Guia de instalação e uso](https://lucascardev.github.io/ubuntu_facial_unlock/)

Um único instalador com o Howdy 3, o módulo PAM, a biblioteca Python do dlib e os três modelos genéricos de reconhecimento. Compatível com Python 3.14 e GNOME Shell 51. O APT resolve as demais dependências do Ubuntu. Dispensa instalar o PPA do Howdy.

**[Baixar o instalador .deb](https://github.com/lucascardev/ubuntu_facial_unlock/releases/download/v1.2.0/facial-unlock_amd64.deb)** · [SHA256SUMS](https://github.com/lucascardev/ubuntu_facial_unlock/releases/download/v1.2.0/SHA256SUMS)

Na pasta dos dois arquivos, execute:

```bash
sha256sum -c SHA256SUMS && sudo apt install ./facial-unlock_amd64.deb
```

Se o Howdy separado já estiver instalado, o APT propõe removê-lo para usar a versão integrada. Revise as alterações antes de confirmar. A instalação mantém a configuração existente da câmera e os cadastros locais. Nenhum rosto pessoal acompanha este pacote.

Abra **Desbloqueio facial**. Para o primeiro uso, cadastre seu rosto e escolha as integrações na aba **Acesso**. Para o atalho nas Configurações rápidas, saia e entre novamente na sessão e ative **Atalho e animações**.

**Segurança** — Uma webcam comum pode aceitar uma foto. Considere esse risco antes de habilitar o reconhecimento para ações administrativas. O primeiro login usa senha.

[Guia de instalação, atualização e remoção](https://github.com/lucascardev/ubuntu_facial_unlock/blob/v1.2.0/README.md)
