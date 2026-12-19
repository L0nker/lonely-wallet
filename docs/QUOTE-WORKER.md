# Worker de cotações · servidor

## Execução e persistência

A aplicação usa Flask + SQLite. O worker atualiza as cotações da carteira sem depender da abertura da página Resumo ou de um navegador aberto. O Yahoo é consultado em lote para renda variável e ativos do exterior; CoinGecko segue separado para criptomoedas.

**Não há trava de horário, pregão, feriados, dias úteis ou fim de semana.** O worker respeita apenas a cadência desde a última tentativa gravada no SQLite: B3, 10 minutos por padrão; ativos em USD, 5 minutos; cripto, 5 minutos. O supervisor verifica a fila a cada 15 segundos. Os intervalos são configuráveis por B3_QUOTE_REFRESH_INTERVAL_SECONDS, USD_QUOTE_REFRESH_INTERVAL_SECONDS e CRYPTO_QUOTE_REFRESH_INTERVAL_SECONDS.

## Ordem de consulta

Yahoo Finance é sempre a fonte principal para ações, FIIs, ETFs, BDRs e ativos do exterior. BRAPI, HG Brasil, Bolsai e Dados B3 são apenas fallback por ativo, consultados somente quando o Yahoo não entrega preço válido. Não há rodízio entre fontes como mecanismo primário. O fallback tenta BRAPI, HG Brasil, Bolsai e Dados B3 nessa ordem, ignorando credenciais ausentes, limites de quota e cooldowns ativos.

Antes de consultar BRAPI, a margem mensal segura precisa cobrir a chamada. Limites HTTP 429 e recusas de plano continuam protegidos por cooldown persistido no SQLite. Essas proteções não bloqueiam o Yahoo como fonte padrão, exceto durante o cooldown específico do Yahoo.

## Cache, timestamps e falhas

A tabela quotes mantém ticker, preço, moeda, fonte, timestamp de mercado, horário da consulta, status e variação. Uma cotação só substitui a anterior quando seu timestamp de mercado é mais recente. Se todas as fontes falharem, o último preço válido permanece no cache.

Dados de fechamento diário ou timestamps antigos podem ser mantidos como referência, mas são sinalizados como desatualizados. O tooltip deve continuar vinculado à origem e ao horário da cotação efetivamente exibida.

Cada ciclo registra ativos elegíveis, preços novos, falhas e tempos por provedor em quote_cycle_metrics e quote_provider_metrics. A telemetria não altera os valores da carteira.

## Validação e implantação no ZimaOS

Antes de recriar o container, valide o Compose, compile os fontes Python e faça backup do volume persistente. Mantenha ativos.db, tokens.db, users.db e o volume /data. Não use docker compose down -v.