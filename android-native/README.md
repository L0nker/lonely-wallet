# Lonely Wallet Native

Aplicativo Android nativo e independente da edição Lonely Wallet Connected.

- **Application ID:** `com.lonelywallet.nativeapp`
- **Tecnologia:** Kotlin, Jetpack Compose, Room/SQLite
- **Android mínimo:** API 26
- **Dados:** armazenamento interno privado do aplicativo
- **Servidor/Tailscale:** não utiliza nem exige
- **Versão inicial:** 1.0.0-alpha.1

## Estado desta entrega

Esta é a fundação funcional da edição Native. Ela já possui:

- Navegação Android nativa com Compose.
- Banco Room local com tabelas próprias para ativos, operações e proventos.
- Inclusão de compras e vendas, com cálculo local de quantidade e preço médio.
- Bloqueio de venda que deixaria a posição negativa.
- Operações futuras separadas das operações executadas.
- Registro local de proventos recebidos e a receber.
- Cotação manual local por ativo.
- Testes unitários do cálculo de posição.

Nenhuma conta, servidor Docker, endereço IP, VPN ou Tailscale é necessário para abrir e usar a carteira.

## Compilar

Requisitos: JDK 17, Android SDK Platform 35 e Gradle 8.11.1.

No diretório `android-native`:

```powershell
gradle :app:testDebugUnitTest :app:assembleDebug
```

APK:

```
app/build/outputs/apk/debug/app-debug.apk
```

## Próximas etapas antes de substituir a edição Connected

1. Backup e restauração criptografados.
2. Importação offline da planilha XLSX da B3.
3. PIN local e bloqueio automático.
4. Cotações e indicadores externos opcionais, com cache local e sem backend próprio.
5. Proventos automáticos e suporte a eventos futuros.
6. Gráficos de patrimônio, evolução, distribuição e histórico.
7. Calculadoras, rankings, favoritos, moedas e commodities.
8. Migração/importação de dados da edição Connected.
9. Testes de interface e validação em aparelhos físicos.

A edição Connected permanece em `../android` e não é alterada pelo aplicativo Native.
