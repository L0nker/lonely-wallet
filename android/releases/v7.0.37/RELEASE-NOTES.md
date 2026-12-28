# Lonely Wallet Android v7.0.37

## APK compilado

Asset a ser anexado à Release: LonelyWallet-Android-v7.0.37-debug.apk

- Tipo: APK de depuração (debug)
- Tamanho: 18.072.826 bytes (17,24 MiB)
- Application ID documentado: com.lonelywallet.mobile
- Arquiteturas presentes no pacote: arm64-v8a e x86_64
- Verificação estrutural ZIP: aprovada
- SHA-256: f0eb47c9a278d33c6955964e88813a15d729724d4468a8461d528bfdb6294607

## Destaques

- Cliente Tailscale incorporado via tsnet, sem VPN global Android.
- IP do servidor privado configurável na tela de conexão.
- Biometria removida.
- Entrada automática opcional com cache persistente de usuário/PIN cifrado por AES-GCM e chave protegida pelo Android Keystore.
- Compatibilidade com multijanela e redimensionamento em aparelhos compatíveis.

## Instalação e distribuição

O APK será publicado como asset da GitHub Release v7.0.37. Por ser um build debug, ele é indicado para instalação e testes. Para distribuição em produção/loja, gere uma build release assinada com uma chave de assinatura própria.

O script publish-release.ps1 nesta pasta confere tamanho e SHA-256 antes de criar a Release e anexar o APK e o arquivo de checksum.
