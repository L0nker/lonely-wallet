# Lonely Wallet Android — v7.0.37

Cliente Android nativo do Lonely Wallet com Tailscale incorporado via `tailscale.com/tsnet`. O app abre a mesma instalação no ZimaOS/CasaOS; não é um servidor financeiro independente.

**Application ID:** `com.lonelywallet.mobile`  
**Android mínimo:** API 26  
**Android SDK de compilação:** API 35  
**NDK:** `27.2.12479018`  
**Porta remota:** `8085`  
**Arquiteturas:** `arm64-v8a` e `x86_64`

## Como funciona

O WebView acessa um proxy HTTP local protegido em `127.0.0.1:18085`. O proxy encaminha as requisições pelo cliente Tailscale integrado até o IP informado pelo usuário na porta TCP 8085 do ZimaOS. Nenhum tráfego de outros aplicativos é encaminhado; não é necessário instalar o Tailscale separado no celular.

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
   .\build-apk.ps1
   ```

O script prepara o bridge Go/Tailscale, executa `go mod tidy`, `go mod verify` e os testes, gera `app/libs/tailnetbridge.aar`, baixa Gradle 8.9 com verificação SHA-256 e executa `:app:assembleDebug`.

APK gerado:

```text
dist\LonelyWallet-Android-v7.0.37-debug.apk
```

Também fica em `app/build/outputs/apk/debug/app-debug.apk`. O APK debug usa a chave de depuração do Android Gradle Plugin. Para distribuir em produção/loja, configure uma assinatura release própria; não coloque chaves privadas no repositório.

## 4. Instalar no celular

### Por USB/ADB

1. Ative **Opções do desenvolvedor > Depuração USB** no Android.
2. Conecte o aparelho e autorize este computador.
3. No PowerShell:

   ```powershell
   $adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
   & $adb devices
   & $adb install -r ".\dist\LonelyWallet-Android-v7.0.37-debug.apk"
   ```

O aparelho deve aparecer como `device`, não `unauthorized`. O parâmetro `-r` atualiza a instalação existente se applicationId e assinatura forem compatíveis.

### Por transferência

Copie o APK para o celular, abra-o em **Meus Arquivos** e permita a instalação para essa origem quando o Android solicitar.

## 5. Configurar IP, biometria e entrada automática

Na primeira abertura, a tela **Conexão privada** apresenta três controles.

### IP Tailscale do servidor

- Informe somente o IP IPv4 ou IPv6 obtido do seu próprio servidor.
- Não inclua `http://`, `https://` nem a porta no campo.
- O campo começa vazio e salva o endereço enquanto você digita.
- A porta TCP 8085 é aplicada automaticamente.
- Se o IP mudar, edite o campo e conecte novamente. Não é necessário recompilar o APK.

### Solicitar biometria ao conectar

- Ativada por padrão.
- Quando ativada, o Android solicita digital/biometria forte antes de iniciar a conexão. A credencial de bloqueio (PIN, padrão ou senha) pode estar disponível como alternativa conforme a versão do Android e as configurações do dispositivo.
- Quando desativada, o app inicia a conexão sem mostrar o BiometricPrompt.
- A preferência fica salva no armazenamento privado. O aplicativo não lê nem armazena dados biométricos.

### Entrar automaticamente

- Desligada por padrão.
- Quando ativada, ao abrir o Lonely Wallet o app inicia a conexão automaticamente, sem exigir toque em **Conectar ao servidor**.
- Com **Solicitar biometria ao conectar** também ativada, a tela de digital aparece imediatamente na abertura. Após autenticar, o Tailscale inicia e a carteira é carregada.
- Com biometria desativada, a conexão começa diretamente ao abrir.
- Se o IP salvo estiver vazio ou inválido, o app permanece na tela de configuração e solicita o endereço.
- As preferências são independentes e podem ser alteradas a qualquer momento.

### Primeira autorização Tailscale

1. Toque em **Conectar ao servidor** ou habilite a entrada automática.
2. Na primeira conexão, abra no navegador o link de autenticação Tailscale exibido pelo app.
3. Entre na conta da Tailnet em que o ZimaOS está conectado e autorize o novo dispositivo.
4. Se necessário, aprove a máquina em <https://login.tailscale.com/admin/machines>.
5. Retorne ao app; ele aguarda o estado Running, testa o servidor na porta 8085 e abre o WebView.

## 6. Atualizar sem perder a identidade

- Instale novas versões com `adb install -r` ou por cima no instalador Android.
- Não desinstale nem use **Limpar dados** se quiser manter a identidade Tailscale e as preferências locais.
- A identidade fica em `noBackupFilesDir/tailscale-state/tsnet`; os logs ficam em `noBackupFilesDir/tailscale-state/logs`.
- IP, biometria e entrada automática ficam em `SharedPreferences`.
- O WebView usa origem loopback fixa `127.0.0.1:18085`, preservando `localStorage` e os estados de cards expandidos/recolhidos.
- Desinstalar ou limpar dados remove a identidade local e exige nova autorização na Tailnet.

## 7. Segurança e privacidade

- O Tailscale é incorporado em modo userspace; não é criada VPN global e não é solicitada `VpnService`.
- Nenhuma auth key, senha ou credencial compartilhada da Tailnet é embutida no código.
- O estado do dispositivo fica no armazenamento privado Android, com backup desativado.
- O proxy local escuta somente em loopback e exige token aleatório de bootstrap e cookie `HttpOnly`.
- A comunicação entre app e ZimaOS passa pela Tailnet/WireGuard.
- Não exponha a porta HTTP 8085 diretamente à internet nem crie encaminhamento no roteador.

## 8. Solução de problemas

**O app não encontra o servidor**
- Confirme o IP com `sudo docker exec tailscale tailscale ip -4`.
- Verifique se o campo contém somente o IP e se a porta 8085 está publicada.
- Revise ACLs/grants.

**O primeiro login não termina**
- Abra novamente o link, use a conta correta e aprove a máquina no painel Tailscale.

**`netlinkrib: permission denied`**
- Recompile usando o bridge desta versão, que registra o enumerador Android baseado em `getifaddrs(3)`.

**`panic: no safe place found to store log state`**
- Confirme que o AAR foi gerado pelo script atual, que define `TS_LOGS_DIR` no diretório privado Android.

**`missing go.sum entry`**
- O script executa `go mod tidy` antes dos testes. Verifique a internet e repita o build.

**`SDK location not found` ao chamar Gradle diretamente**
- Prefira `build-apk.ps1`, que detecta o SDK. Para Gradle direto, crie `local.properties` com `sdk.dir=C:/Users/SEU_USUARIO/AppData/Local/Android/Sdk`. Não versione esse arquivo.

**Erro de construtor do BiometricPrompt**
- `MainActivity` deve herdar de `androidx.fragment.app.FragmentActivity`.

## Licenças de terceiros

O cliente usa `tailscale.com/tsnet` v1.106.4 e componentes Go Mobile. Preserve os avisos nos arquivos `LICENSE-TAILSCALE.md` e `LICENSE-GO-MOBILE.md`. Essas licenças não concedem, por si só, uma licença geral para o restante do Lonely Wallet.
