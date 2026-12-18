# Teste e rollback no ZimaOS · Lonely Wallet v7.0.44

## Teste sem substituir a instalação atual

Extraia `lonely-wallet-v7.0.44-source.zip` e execute:

```bash
cd /caminho/para/lonely-wallet-v7.0.44
docker compose config
docker compose build --no-cache lonely-wallet
docker compose run --rm --no-deps lonely-wallet python -m compileall -q /srv/app /srv/scripts
```

Para testar em paralelo, use outro projeto Compose, outra porta e volume isolado. Não conecte duas instâncias de escrita ao mesmo volume SQLite.

## Atualização no ZimaOS

Antes de atualizar, faça um backup do diretório persistente no host:

```bash
sudo tar -czf /DATA/AppData/lonely-wallet-backup-v7.0.43-before-7.0.44.tar.gz -C /DATA/AppData/lonely-wallet data
```

Depois, na pasta de implantação:

```bash
docker compose build lonely-wallet
docker compose up -d --no-deps --force-recreate lonely-wallet
docker compose ps
docker logs --tail=200 lonely-wallet
```

Mantenha o volume `/DATA/AppData/lonely-wallet/data:/data`. Não apague `ativos.db`, `tokens.db`, `users.db`, `carteira.db` ou backups.

## Conferência

- Em Configurações → Integrações e APIs, confira a ordem das fontes, o intervalo, a quantidade de fontes ativas e o tempo estimado de revisita.
- Durante a sessão B3:

```bash
docker logs --since=2h lonely-wallet 2>&1 | grep -Ei "rodada sequencial|fonte .*pulada|cota mensal|cooldown|tempo total da rodada"
```

- Confirme as tabelas `quotes`, `quote_cycle_metrics` e `quote_provider_metrics`.
- Verifique que preço com timestamp de mercado mais antigo não sobrescreve cotação mais recente.
- `/api/cotacoes/poll` continua lendo SQLite em polling de 20 segundos.

## Rollback

Para voltar somente o código, pare o container, restaure no Compose a tag anterior e suba novamente:

```bash
docker compose down
# Edite docker-compose.yml e informe a tag da imagem anterior que você usava.
docker compose up -d --no-build
docker logs --tail=200 lonely-wallet
```

Se precisar restaurar os dados:

```bash
docker compose down
sudo mv /DATA/AppData/lonely-wallet/data /DATA/AppData/lonely-wallet/data-after-rollback
sudo mkdir -p /DATA/AppData/lonely-wallet/data
sudo tar -xzf /DATA/AppData/lonely-wallet-backup-v7.0.43-before-7.0.44.tar.gz -C /DATA/AppData/lonely-wallet
docker compose up -d
```

Restaure o backup somente se os dados persistidos tiverem sido danificados. Em rollback normal de código, mantenha o volume atual e volte apenas a imagem anterior.
