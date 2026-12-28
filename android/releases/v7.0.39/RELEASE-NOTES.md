# Lonely Wallet Android v7.0.39

## Identidade visual

- Atualizado o ícone adaptativo para a marca oficial enviada: símbolo branco e dourado sobre fundo preto.
- Incluída camada monocromática para ícones temáticos no Android 13+.
- Atualizado o ícone da abertura nativa do Android 12+, usando o símbolo correto e fundo escuro `#151820`.
- Atualizado o logotipo completo da tela de conexão com símbolo e nome Lonely Wallet em branco e dourado.
- Mantida a etiqueta "Lonely Wallet" no launcher.

## Compatibilidade e versão

- Application ID preservado: `com.lonelywallet.mobile`.
- Cliente Android: `7.0.39` (`versionCode 7039`).
- Servidor compatível: `7.0.37`; nenhuma alteração no servidor ou nos bancos de dados.
- A atualização deve ser instalada sobre a versão anterior com `adb install -r`, mantendo os dados locais quando assinatura e Application ID forem compatíveis.

## Compilação

O APK não foi compilado/publicado nesta atualização. Gere-o no Windows a partir do projeto-fonte usando:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
.\build-apk.ps1
```

O artefato esperado é `dist\LonelyWallet-Android-v7.0.39-debug.apk`.
