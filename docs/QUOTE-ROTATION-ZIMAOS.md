# Validação de cotações Yahoo-first no ZimaOS

O worker de cotações usa Yahoo Finance como fonte primária para ativos de renda variável e exterior. A consulta em lote não depende do horário da B3, da bolsa americana, de feriados ou de fim de semana.

## Cadência

- Ativos da B3: 10 minutos entre tentativas por padrão.
- Ativos em USD: 5 minutos entre tentativas por padrão.
- Cripto: 5 minutos entre tentativas por padrão, via CoinGecko.
- O supervisor consulta as filas a cada 15 segundos e cada carteira persiste seu último ciclo no SQLite.

Os intervalos podem ser configurados pelas variáveis `B3_QUOTE_REFRESH_INTERVAL_SECONDS`, `USD_QUOTE_REFRESH_INTERVAL_SECONDS` e `CRYPTO_QUOTE_REFRESH_INTERVAL_SECONDS`.

## Ordem de consulta

Yahoo é sempre a primeira fonte para ações, FIIs, ETFs, BDRs e ativos do exterior. BRAPI, HG Brasil, Bolsai e Dados B3 só são tentados para um ticker quando o Yahoo não devolve um preço válido. Isso é fallback por ativo, não rodízio entre fontes. Respostas anteriores continuam preservadas quando nenhuma fonte retorna um valor melhor.

## Validação e implantação

Na pasta do checkout:

```bash
docker compose config
docker compose build --no-cache lonely-wallet
docker compose run --rm --no-deps lonely-wallet python -m compileall -q /srv/app /srv/scripts
```

Antes de recriar o serviço no ZimaOS, faça backup do volume persistente:

```bash
sudo tar -czf /DATA/AppData/lonely-wallet-backup-before-yahoo-primary.tar.gz -C /DATA/AppData/lonely-wallet data
docker compose up -d --build --force-recreate lonely-wallet
docker compose ps
docker logs --tail=200 lonely-wallet
```

Não apague nem recrie `ativos.db`, `tokens.db`, `users.db` ou o volume `/data`. Não use `docker compose down -v`.
