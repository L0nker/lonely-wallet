# Teste e rollback no ZimaOS · Lonely Wallet v7.0.37

Os comandos abaixo pressupõem um checkout Git do projeto no ZimaOS. Se a implantação atual usa somente uma pasta exportada por ZIP, preserve essa pasta e o Compose atual antes de testar.

## 1. Preparar o teste

Na pasta do repositório:

```bash
git fetch origin
git checkout feat/page-triggered-quote-refresh-10m
git pull --ff-only origin feat/page-triggered-quote-refresh-10m
docker compose config
```

Confirme no Compose `LONELY_WALLET_QUOTE_ROUND_SECONDS: "900"` e o volume persistente `:/data`. O rodízio deve mostrar apenas Yahoo, BRAPI e HG Brasil; Bolsai/Dados B3 aparecem como fallback diário, sem entrar no ciclo aberto. A atualização da carteira é acionada ao abrir a página Resumo somente quando o último refresh bem-sucedido tem pelo menos 10 minutos. Não há atualização de cotações em segundo plano.

## 2. Validar sem substituir o container em execução

```bash
docker compose build --no-cache lonely-wallet
docker compose run --rm --no-deps lonely-wallet python -m compileall -q /srv/app /srv/scripts
```

Para teste funcional em paralelo, use outro projeto Compose, porta diferente e volume isolado. Não rode duas instâncias de escrita contra o mesmo volume SQLite.

## 3. Fazer backup antes da implantação

No host ZimaOS:

```bash
sudo tar -czf /DATA/AppData/lonely-wallet-backup-before-7.0.37.tar.gz -C /DATA/AppData/lonely-wallet data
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

Durante o pregão, a lista de fontes é Yahoo, BRAPI e HG Brasil (somente BRAPI/HG com credencial ativa). Cada abertura da página com cache vencido tenta a próxima fonte elegível. Se a fonte selecionada não produzir nenhum preço válido, o sucesso anterior continua sendo a referência de cache e a próxima abertura tenta a fonte seguinte, sem aguardar um agendador. Bolsai e Dados B3 nunca são chamados com a B3 aberta; ficam apenas no fallback individual com a B3 fechada. O log de cada rodada deve mostrar fonte(s), preços novos, ativos preservados e indicação de avanço imediato.

Confirme as tabelas `quotes`, `quote_cycle_metrics` e `quote_provider_metrics`. A abertura da página Resumo deve consultar o endpoint `/api/dashboard`; com cache inferior a 600 segundos, ele retorna o snapshot sem chamadas externas. Com cache vencido, executa uma consulta síncrona e grava o resultado no SQLite. Duas abas simultâneas não podem disparar duas consultas. O endpoint `/api/cotacoes/poll`, quando usado, continua lendo somente SQLite.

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

## 6. Comando direto de rebuild no ZimaOS

Depois de atualizar o checkout (ou extrair o ZIP completo sobre a pasta do projeto, preservando o `docker-compose.yml` local quando houver ajustes próprios), faça backup do volume e recrie somente o serviço Lonely Wallet:

```bash
sudo tar -czf /DATA/AppData/lonely-wallet-backup-before-quote-rotation.tar.gz -C /DATA/AppData/lonely-wallet data
cd /DATA/AppData/lonely-wallet

docker compose config
docker compose up -d --build --force-recreate lonely-wallet
docker compose ps
docker logs --tail=200 lonely-wallet
```

O Compose mantém o volume `/DATA/AppData/lonely-wallet/data:/data`; não apague nem recrie os bancos SQLite. Não use `docker compose down -v`.

Só restaure o backup de dados se os bancos persistidos tiverem sido danificados. Se precisar restaurá-lo, preserve primeiro o diretório atual:

```bash
docker compose down
sudo mv /DATA/AppData/lonely-wallet/data /DATA/AppData/lonely-wallet/data-after-rollback
sudo mkdir -p /DATA/AppData/lonely-wallet/data
sudo tar -xzf /DATA/AppData/lonely-wallet-backup-before-7.0.37.tar.gz -C /DATA/AppData/lonely-wallet
docker compose up -d
```
