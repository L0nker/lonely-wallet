# Aplicativo Android Lonely Wallet

**[⬇️ Baixar APK (última versão publicada)](https://github.com/L0nker/lonely-wallet/releases/latest/download/LonelyWallet.apk)** · [Abrir a Release no GitHub](https://github.com/L0nker/lonely-wallet/releases/latest)

## Versão publicada

- **Cliente Android:** v7.0.42
- **Servidor compatível:** v7.0.45  
- **Release do servidor que contém o APK:** v7.0.45
- **Application ID:** com.lonelywallet.mobile
- **Android mínimo:** API 26
- **Arquiteturas:** arm64-v8a e x86_64
- **Porta do servidor:** 8085
- **Tipo de pacote:** APK debug, para instalação e testes

O nome correto do asset publicado é **LonelyWallet.apk**. O link acima usa o atalho de download da última Release do GitHub para acompanhar futuras versões que publiquem esse mesmo nome de arquivo.

**SHA-256 do APK distribuído na Release do servidor v7.0.45 (cliente Android v7.0.42):**

9d099cc853b89f4380c8fe3de6dd17ac6e2c16adff7a3bcb61fa9214d0a93225

## Como funciona

O aplicativo Android abre a instalação do Lonely Wallet hospedada no ZimaOS/CasaOS. O cliente Tailscale (tsnet) vem incorporado ao APK: não é necessário instalar o aplicativo Tailscale separadamente no celular. O servidor ZimaOS, entretanto, precisa estar conectado à Tailnet.

O WebView acessa um proxy HTTP local protegido em 127.0.0.1:18085. O proxy encaminha as requisições pela conexão Tailscale até o IP informado pelo usuário na porta TCP 8085 do ZimaOS. O aplicativo não cria uma carteira nem um banco financeiro separado.

## 1. Preparar o ZimaOS/CasaOS

1. Mantenha o container Tailscale existente conectado à Tailnet.
2. Descubra o IP atual do host:

   \`\`\`bash
   sudo docker exec tailscale tailscale ip -4
   \`\`\`

3. Confirme que o Lonely Wallet está ativo e publicado na porta host 8085:

   \`\`\`bash
   curl -I http://127.0.0.1:8085/api/health
   \`\`\`

4. Confira as ACLs/grants. O dispositivo Android precisa alcançar o IP Tailscale do host na porta TCP 8085.

Não coloque TS_AUTHKEY, senha ou token administrativo no APK. O celular cria uma identidade Tailscale própria e deve ser autorizado individualmente.

## 2. Baixar e instalar

1. Abra o link **[Baixar APK](https://github.com/L0nker/lonely-wallet/releases/latest/download/LonelyWallet.apk)** no Android.
2. Baixe o arquivo LonelyWallet.apk.
3. Abra o arquivo em **Downloads** ou **Meus Arquivos**.
4. Quando solicitado, permita a instalação de aplicativos para o navegador ou gerenciador de arquivos utilizado.
5. Confirme a instalação e abra o Lonely Wallet.

### Instalar por USB/ADB

Com Android Platform-Tools instalado e a depuração USB autorizada:

\`\`\`powershell
adb devices
adb install -r ".\LonelyWallet.apk"
\`\`\`

O aparelho deve aparecer como device, não unauthorized. O parâmetro -r atualiza a instalação existente quando o applicationId e a assinatura são compatíveis.

## 3. Conectar ao servidor

1. Abra o aplicativo e informe o IP Tailscale do seu servidor.
2. Digite somente o endereço IP. Não inclua http://, https:// nem a porta.
3. Toque em **Conectar ao servidor**.
4. Na primeira conexão, abra no navegador o link de autenticação Tailscale exibido pelo app.
5. Entre na conta da Tailnet em que o ZimaOS está conectado e autorize o novo dispositivo.
6. Se necessário, aprove a máquina em <https://login.tailscale.com/admin/machines>.
7. Retorne ao aplicativo. Quando a conexão estiver ativa, a tela web do Lonely Wallet será aberta.

Se o IP Tailscale mudar, edite o endereço salvo no aplicativo. Não é necessário recompilar ou reinstalar o APK.

## 4. Entrar no Lonely Wallet

A autenticação da conta é feita pela própria tela do Lonely Wallet, com **nome de usuário e PIN**. O cliente Android v7.0.42 não inclui configuração nem fluxo de biometria.

### Entrar automaticamente

- É uma opção independente e opcional na tela de conexão.
- Quando desativada, informe usuário e PIN quando uma autenticação for necessária.
- Quando ativada, o primeiro login continua sendo feito manualmente.
- Depois de o servidor aceitar a autenticação, o Android guarda as credenciais cifradas com AES-GCM no armazenamento privado do aplicativo. A chave é protegida pelo Android Keystore.
- Quando a sessão web expira e o formulário de login reaparece, o aplicativo tenta recuperar as credenciais locais e reenviar a autenticação.
- Desativar a entrada automática remove o cache cifrado e a chave local.
- As credenciais não são gravadas em texto puro.

A recuperação automática depende de as credenciais continuarem válidas no servidor. Uma alteração de PIN, revogação de conta ou rejeição definitiva exige novo login manual.

## 5. Atualizar sem perder as preferências

- Baixe o APK mais recente pelo link no início desta página e instale-o sobre a versão atual.
- Não desinstale nem use **Limpar dados** se quiser manter a identidade Tailscale e as preferências locais.
- IP e preferências locais ficam no armazenamento privado do aplicativo.
- A identidade Tailscale fica em noBackupFilesDir/tailscale-state/tsnet; os logs ficam em noBackupFilesDir/tailscale-state/logs.
- O cache opcional de entrada automática é cifrado e separado da identidade Tailscale.
- O WebView usa a origem loopback 127.0.0.1:18085, preservando os dados locais do site.
- Desinstalar ou limpar os dados remove a identidade local e exige nova autorização na Tailnet.

## 6. Multijanela

A Activity declara suporte a redimensionamento e multijanela. Em dispositivos compatíveis, abra os aplicativos recentes, toque no ícone do Lonely Wallet e selecione **Abrir em janela pop-up** ou **Abrir em tela dividida**. A disponibilidade depende do fabricante e da versão do Android.

## 7. Solução de problemas

**O app não encontra o servidor**
- Confirme o IP com o comando sudo docker exec tailscale tailscale ip -4.
- Verifique se o campo contém somente o IP e se a porta 8085 está publicada.
- Revise as ACLs/grants da Tailnet.

**O primeiro login Tailscale não termina**
- Abra novamente o link de autorização.
- Use a conta correta da Tailnet e aprove o dispositivo no painel administrativo.

**A entrada automática não recupera a conta**
- Confirme que a opção continua ativada.
- Verifique se o PIN não foi alterado e se a conta continua ativa.
- Faça um login manual válido para renovar o cache local.

**O servidor responde na rede local, mas não pela Tailnet**
- Confirme se o container Tailscale está conectado.
- Verifique se a ACL permite o acesso do dispositivo Android ao IP do servidor na porta TCP 8085.
- Não exponha a porta diretamente na internet como alternativa.

## 8. Segurança e privacidade

- O Tailscale é incorporado em modo userspace; não é criada VPN global e não é solicitada VpnService.
- Nenhuma auth key, senha ou credencial compartilhada da Tailnet é embutida no código.
- O estado do dispositivo fica no armazenamento privado Android, com backup desativado.
- O proxy local escuta somente em loopback e exige token aleatório de bootstrap e cookie HttpOnly.
- O cache opcional de entrada automática é cifrado com AES-GCM; a chave é protegida pelo Android Keystore.
- A comunicação entre app e ZimaOS passa pela Tailnet/WireGuard.
- Não exponha a porta HTTP 8085 diretamente à internet nem crie encaminhamento no roteador.

## Projeto-fonte Android

Este repositório publica o APK compilado como asset das Releases, mas não contém o projeto-fonte Android nem os scripts de compilação descritos em versões antigas deste guia. Para instalar e atualizar, use o APK anexado à Release do GitHub.

## Licenças de terceiros

O cliente usa tailscale.com/tsnet e componentes Go Mobile. Os avisos de licenças de terceiros aplicáveis devem acompanhar a distribuição do cliente. Essas licenças não concedem, por si só, uma licença geral para o restante do Lonely Wallet.
