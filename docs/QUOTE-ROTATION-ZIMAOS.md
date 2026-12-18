# Teste e rollback no ZimaOS · Lonely Wallet v7.0.44

Os comandos abaixo pressupõem um checkout Git do projeto no ZimaOS. Se a implantação atual usa somente uma pasta exportada por ZIP, preserve essa pasta e o Compose atual antes de testar.

## 1. Preparar o teste

Na pasta do repositório:

```bash
git fetch origin
git checkout feat/quote-rotation-15m
git pull --ff-only origin feat/quote-rotation-15m
docker compose config
```

Confirme no Compose `LONELY_WALLET_QUOTE_ROUND_SECONDS: "900"` e o volume persistente `/DATA/AppData/lonely-wallet/data:/data`.

## 2. Validar sem substituir o container em execução

```bash
docker compose build --no-cache lonely-wallet
docker compose run --rm --no-deps lonely-wallet python -m compileall -q /srv/app /srv/scripts
```

Para teste funcional em paralelo, use outro projeto Compose, porta diferente e volume isolado. Não rode duas instâncias de escrita contra o mesmo volume SQLite.

## 3. Fazer backup antes da implantação

No host ZimaOS:

```bash
sudo tar -czf /DATA/AppData/lonely-wallet-backup-before-7.0.44.tar.gz -C /DATA/AppData/lonely-wallet data
```

Depois, na pasta do checkout:

```bash
docker compose up -d --build --force-recreate lonely-wallet
docker compose ps
docker logs --tail=200 lonely-wallet
```

Não apague `ativos.db`, `tokens.db`, `users.db`, `carteira.db` ou os backups existentes.

## 4. Conferir o rodízio

Em Configurações → Integrações e APIs, confira ordem, intervalo, quantidade de fontes ativas, tempo estimado para revisita e motivos das fontes puladas.

Durante o pregão da B3:

```bash
docker logs --since=2h lonely-wallet 2>&1 | grep -Ei "rodada sequencial|fonte .*pulada|cota mensal|cooldown|janela mínima|tempo total da rodada"
```

A cada rodada, uma fonte consulta todos os ativos elegíveis para ela. A cadência padrão é 900 segundos, e a revisita estimada de cada fonte é o intervalo multiplicado pela quantidade de fontes ativas, respeitando sempre cooldown e janela mínima. Com menos de duas fontes, a fonte única espera ao menos 30 minutos ou a janela mínima do provedor, se maior.

Confirme as tabelas `quotes`, `quote_cycle_metrics` e `quote_provider_metrics`. O endpoint `/api/cotacoes/poll` deve continuar lendo somente SQLite com polling de 20 segundos.

## 5. Voltar para a main

Para reverter o código para a versão oficial da branch `main`, sem apagar o volume de dados:

```bash
git fetch origin
git checkout main
git pull --ff-only origin main
docker compose up -d --build --force-recreate lonely-wallet
docker compose ps
docker logs --tail=200 lonely-wallet
```

Se a pasta de implantação não for um checkout Git, volte para a cópia do código/ZIP da versão anterior, restaure seu Compose e recrie o container. Em rollback normal de código, mantenha o volume atual.

Só restaure o backup de dados se os bancos persistidos tiverem sido danificados. Se precisar restaurá-lo, preserve primeiro o diretório atual:

```bash
docker compose down
sudo mv /DATA/AppData/lonely-wallet/data /DATA/AppData/lonely-wallet/data-after-rollback
sudo mkdir -p /DATA/AppData/lonely-wallet/data
sudo tar -xzf /DATA/AppData/lonely-wallet-backup-before-7.0.44.tar.gz -C /DATA/AppData/lonely-wallet
docker compose up -d
```
