# Implantação e validação do worker de cotações · ZimaOS

A rotina de cotações é executada pelo worker interno do Lonely Wallet, não pelo navegador. O Compose deve manter:

- `LONELY_WALLET_ENABLE_QUOTE_WORKER: "1"`
- `LONELY_WALLET_QUOTE_ROUND_SECONDS: "900"`
- Volume persistente `/DATA/AppData/lonely-wallet/data:/data`
- Fuso `TZ: America/Sao_Paulo`

O agendamento começa às 10:00 e reserva um único slot a cada 15 minutos até 17:45. Com Yahoo, BRAPI e HG Brasil configuradas, a ordem é Yahoo às 10:00, BRAPI às 10:15, HG Brasil às 10:30, repetindo. Cada slot chama apenas uma API; cooldown, cota insuficiente ou resposta inválida não provocam chamada de outra fonte no mesmo slot.

## Verificação após a atualização

```bash
docker compose config
docker compose ps
docker logs --since=4h lonely-wallet 2>&1 | grep -Ei "worker de cotações|janela reservada|rodada de cotações|cooldown|cota mensal|preço válido"
```

Confirme que o worker aparece ativo mesmo sem navegador aberto, que o estado do slot e os preços permanecem no SQLite e que F5 não gera chamadas externas.

## Backup e implantação

Antes de recriar o container, faça backup dos bancos persistentes:

```bash
sudo tar -czf /DATA/AppData/lonely-wallet-backup-before-quote-worker.tar.gz -C /DATA/AppData/lonely-wallet data
```

Depois de atualizar o código validado:

```bash
docker compose config
docker compose up -d --build --force-recreate lonely-wallet
docker compose ps
docker logs --tail=200 lonely-wallet
```

Não use `docker compose down -v` e não apague os bancos SQLite. A validação do GitHub deve concluir a suíte completa e o build Docker antes da implantação no ZimaOS.
