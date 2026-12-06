# Lonely Wallet Connected — Android v7.0.42

Cliente Android **Connected** do Lonely Wallet, com Tailscale incorporado via `tailscale.com/tsnet`. O app abre a instalação hospedada no ZimaOS/CasaOS; não é um servidor financeiro independente.

**Cliente Android:** v7.0.42  
**Servidor compatível:** v7.0.37  

A v7.0.42 restaura a arte horizontal oficial do launcher e do splash, sem deformar os triângulos: área visível de 270 × 170 px numa tela de 512 × 512 px, com 121 px de margem nas laterais e 171 px acima e abaixo. As camadas colorida, monocromática e splash compartilham a mesma geometria. O logotipo completo da tela de conexão e o nome **Lonely Wallet** permanecem inalterados.

**Application ID:** `com.lonelywallet.mobile`  
**Android mínimo:** API 26  
**Android SDK de compilação:** API 35  
**NDK:** `27.2.12479018`  
**Porta remota:** `8085`  
**Arquiteturas incluídas no APK:** `arm64-v8a` e `x86_64`

## Como funciona

O WebView acessa um proxy HTTP local protegido em `127.0.0.1:18085`. O proxy encaminha as requisições pela conexão Tailscale até o IP informado pelo usuário na porta TCP 8085 do ZimaOS. Nenhum tráfego de outros aplicativos é encaminhado; não é necessário instalar o Tailscale separado no celular.

## 1. Preparar o ZimaOS/CasaOS

1. Mantenha o container Tailscale existente conectado à Tailnet.
2. Descubra o IP atual do host:

   ```bash
   sudo docker exec tailscale tailscale ip -4
   ```

3. Confirme que o Lonely Wallet está ativo e publicado na porta host 8085:

   ```bash
   curl -I http://127.0.0.1:8085/api/health
   ```

4. Confira as ACLs/grants. O dispositivo Android precisa alcançar o IP Tailscale do host na porta TCP 8085.

Não coloque `TS_AUTHKEY`, senha ou token administrativo no APK. O celular cria uma identidade Tailscale própria e deve ser autorizado individualmente.

## 2. Pré-requisitos no Windows

- Windows 10 ou 11, 64 bits.
- JDK 17 (Eclipse Temurin 17 ou JBR do Android Studio).
- Go 1.23 ou superior; o módulo seleciona o toolchain 1.27.4 com `GOTOOLCHAIN=auto`.
- Android Studio e Android SDK Platform 35.
- Android SDK Build-Tools e Platform-Tools.
- Android NDK `27.2.12479018`.
- Internet no primeiro build para baixar módulos Go, gomobile, Gradle 8.9 e dependências Android.

## 3. Compilar o APK no Windows

1. Obtenha o projeto-fonte Android e extraia-o para uma pasta local.
2. Abra o Android Studio > **SDK Manager** e instale os componentes acima.
3. Abra o PowerShell na pasta que contém `build-apk.ps1`.
4. Execute:

   ```powershell
   Set-ExecutionPolicy -Scope Process Bypass -Force
   .\\build-apk.ps1
   ```

O script prepara o bridge Go/Tailscale, executa `go mod tidy`, `go mod verify` e os testes, gera `app/libs/tailnetbridge.aar`, baixa Gradle 8.9 com verificação SHA-256 e executa `:app:assembleDebug`.

APK gerado:

```text
dist\\LonelyWallet-Android-v7.0.42-debug.apk
```

Também fica em `app/build/outputs/apk/debug/app-debug.apk`. O APK debug é destinado a instalação e testes. Para distribuição em produção/loja, configure uma assinatura release própria; não coloque chaves privadas no repositório.

## 4. Instalar no celular

### Por USB/ADB

1. Ative **Opções do desenvolvedor > Depuração USB** no Android.
2. Conecte o aparelho e autorize este computador.
3. No PowerShell:

   ```powershell
   $adb = "$env:LOCALAPPDATA\\Android\\Sdk\\platform-tools\\adb.exe"
   & $adb devices
   & $adb install -r ".\\dist\\LonelyWallet-Android-v7.0.42-debug.apk"
   ```

O aparelho deve aparecer como `device`, não `unauthorized`. O parâmetro `-r` atualiza a instalação existente se applicationId e assinatura forem compatíveis.

### Por transferência

Copie o APK para o celular, abra-o em **Meus Arquivos** e permita a instalação para essa origem quando o Android solicitar.

## 5. Conexão privada e entrada automática

### IP Tailscale do servidor

- Informe somente o IP IPv4 ou IPv6 obtido do seu próprio servidor.
- Não inclua `http://`, `https://` nem a porta no campo.
- O endereço é salvo no armazenamento privado do aplicativo.
- A porta TCP 8085 é aplicada automaticamente.
- Se o IP mudar, edite o campo e conecte novamente. Não é necessário recompilar o APK.

### Autenticação da conta

A autenticação do aplicativo Android é feita pela tela web do Lonely Wallet, usando nome de usuário e PIN. Esta versão não inclui configuração, solicitação ou fluxo de biometria.

### Entrar automaticamente

- Opção independente e opcional na tela de conexão.
- Quando desativada, o usuário informa username e PIN na tela web do Lonely Wallet em cada autenticação necessária.
- Quando ativada, o primeiro login continua sendo feito com username e PIN. Após o servidor aceitar a autenticação, o Android guarda as credenciais cifradas com AES-GCM no armazenamento privado do app. A chave é mantida pelo Android Keystore.
- Quando a sessão web expira e o formulário de login reaparece, o app tenta recuperar as credenciais locais e reenviar a autenticação.
- Desativar a entrada automática remove o cache cifrado e a chave local.
- As credenciais não são gravadas em texto puro nem enviadas para serviços externos pelo aplicativo.

A recuperação automática depende de as credenciais ainda serem válidas no servidor. Uma alteração de PIN, revogação de conta ou rejeição definitiva de autenticação exige novo login manual.

### Primeira autorização Tailscale

1. Toque em **Conectar ao servidor** ou habilite a entrada automática.
2. Na primeira conexão, abra no navegador o link de autenticação Tailscale exibido pelo app.
3. Entre na conta da Tailnet em que o ZimaOS está conectado e autorize o novo dispositivo.
4. Se necessário, aprove a máquina em <https://login.tailscale.com/admin/machines>.
5. Retorne ao app; ele aguarda o estado Running, testa o servidor na porta 8085 e abre o WebView.

## 6. Multijanela

A Activity declara suporte a redimensionamento e multijanela. Em dispositivos compatíveis, abra os aplicativos recentes, toque no ícone do Lonely Wallet e selecione **Abrir em janela pop-up** ou **Abrir em tela dividida**. A disponibilidade dos modos flutuantes depende do fabricante e da versão Android.

## 7. Atualizar sem perder a identidade

- Instale novas versões com `adb install -r` ou por cima no instalador Android.
- Não desinstale nem use **Limpar dados** se quiser manter a identidade Tailscale e as preferências locais.
- A identidade fica em `noBackupFilesDir/tailscale-state/tsnet`; os logs ficam em `noBackupFilesDir/tailscale-state/logs`.
- IP e preferências locais ficam em `SharedPreferences`.
- O cache de entrada automática é armazenado cifrado em área privada e separado da identidade Tailscale.
- O WebView usa origem loopback fixa `127.0.0.1:18085`, preservando `localStorage` e os estados de cards expandidos/recolhidos.
- Desinstalar ou limpar dados remove a identidade local e exige nova autorização na Tailnet.

## 8. Segurança e privacidade

- O Tailscale é incorporado em modo userspace; não é criada VPN global e não é solicitada `VpnService`.
- Nenhuma auth key, senha ou credencial compartilhada da Tailnet é embutida no código.
- O estado do dispositivo fica no armazenamento privado Android, com backup desativado.
- O proxy local escuta somente em loopback e exige token aleatório de bootstrap e cookie `HttpOnly`.
- O cache opcional de entrada automática é cifrado com AES-GCM; a chave é protegida pelo Android Keystore.
- A comunicação entre app e ZimaOS passa pela Tailnet/WireGuard.
- Não exponha a porta HTTP 8085 diretamente à internet nem crie encaminhamento no roteador.

## 9. Solução de problemas

**O app não encontra o servidor**
- Confirme o IP com `sudo docker exec tailscale tailscale ip -4`.
- Verifique se o campo contém somente o IP e se a porta 8085 está publicada.
- Revise ACLs/grants.

**O primeiro login não termina**
- Abra novamente o link, use a conta correta e aprove a máquina no painel Tailscale.

**A entrada automática não recupera a conta**
- Confirme que a opção permanece ativada.
- Verifique se o PIN não foi alterado e se a conta continua ativa.
- Faça um login manual válido para renovar o cache local.

**`netlinkrib: permission denied`**
- Recompile usando o bridge desta versão, que registra o enumerador Android baseado em `getifaddrs(3)`.

**`panic: no safe place found to store log state`**
- Confirme que o AAR foi gerado pelo script atual, que define `TS_LOGS_DIR` no diretório privado Android.

**`missing go.sum entry`**
- O script executa `go mod tidy` antes dos testes. Verifique a internet e repita o build.

**`SDK location not found` ao chamar Gradle diretamente**
- Prefira `build-apk.ps1`, que detecta o SDK. Para Gradle direto, crie `local.properties` com `sdk.dir=C:/Users/SEU_USUARIO/AppData/Local/Android/Sdk`. Não versione esse arquivo.

## Licenças de terceiros

O cliente usa `tailscale.com/tsnet` v1.106.4 e componentes Go Mobile. Preserve os avisos nos arquivos `LICENSE-TAILSCALE.md` e `LICENSE-GO-MOBILE.md`. Essas licenças não concedem, por si só, uma licença geral para o restante do Lonely Wallet.
