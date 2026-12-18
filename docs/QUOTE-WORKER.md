# Worker de cotações · servidor v7.0.44

## Execução e persistência

A aplicação continua em Flask + SQLite, servida por Gunicorn com um worker e quatro threads HTTP. O QuoteWorker roda em thread dedicada, eleito por lease SQLite com heartbeat. O polling da interface continua em 20 segundos e lê somente o endpoint `/api/cotacoes/poll`, que consulta a tabela canônica `quotes`. O backup de migração da tabela de cotações foi preservado.

A telemetria é aditiva. São mantidas as tabelas `quote_cycle_metrics` e `quote_provider_metrics`; cada rodada registra início, fim, duração total, ativos elegíveis, atualizados, falhos e métricas da fonte usada. Nenhuma tabela financeira existente é apagada ou reconstruída.

## Rodízio sequencial

Uma rodada consulta **uma única fonte** e percorre todos os ativos elegíveis para aquela fonte, um por vez. A rodada seguinte avança para a próxima fonte, em ordem circular. Não existe lote Yahoo como primeira etapa, fallback por ticker, nem concorrência entre fontes.

O intervalo é configurado por:

- `LONELY_WALLET_QUOTE_ROUND_SECONDS`: padrão 900 segundos (15 minutos), mínimo 300 segundos (5 minutos).
- Com duas ou mais fontes ativas, cada rodada ocorre no intervalo configurado.
- Com menos de duas fontes, o intervalo efetivo é o maior entre o configurado e a janela mínima da única fonte. A janela mínima padrão é 30 minutos; para BRAPI é obtida do plano verificado salvo no SQLite.
- O tempo aproximado para uma fonte ser consultada de novo é: **intervalo entre rodadas × quantidade de fontes ativas**.

Exemplo com BRAPI, HG Brasil, Yahoo Finance, Bolsai e Dados B3 ativos: uma rodada a cada 15 minutos e cada fonte revisitada aproximadamente a cada 75 minutos. Com apenas BRAPI ativa, o intervalo efetivo passa a pelo menos 30 minutos ou a janela do plano se for maior.

O worker só começa uma rodada quando a sessão B3 está aberta e verifica novamente a sessão antes de cada chamada. Isso inclui ativos em USD e criptomoedas: nenhuma fonte é consultada fora da janela aberta da B3 neste ciclo.

## Limites, cooldowns e avanço de fonte

Antes de uma rodada BRAPI, o worker lê a cota mensal verificada, desconta chamadas locais já registradas e mantém uma reserva de 30%. A BRAPI só é escolhida quando a margem segura cobre todos os ativos B3 elegíveis da carteira. Se não cobrir, a rodada BRAPI inteira é pulada, o motivo e as quantidades são gravados no snapshot/log, e o cursor avança para a próxima fonte.

Cada fonte mantém o horário da última rodada. Quando a janela mínima do provedor ainda não terminou, a fonte é pulada antes de qualquer requisição. Cooldowns persistidos ativos também causam salto. Respostas HTTP 429 respeitam `Retry-After` e gravam `cooldown_until`, código e motivo em `api_provider_state`, sobrevivendo a reinícios do container. Recusas de plano HG Brasil mantêm cooldown persistido de seis horas.

Na tela Configurações → Integrações e APIs são exibidos o intervalo, a ordem das fontes, a próxima revisita aproximada e as fontes puladas com o motivo. O worker não ultrapassa uma janela mínima de fonte para cumprir os 15 minutos.

## Fontes e ativos elegíveis

- BRAPI, HG Brasil, Bolsai e Dados B3 percorrem todos os ativos B3 elegíveis da carteira.
- Yahoo Finance percorre ativos B3 e ativos em USD elegíveis, um ticker por chamada.
- CoinGecko, quando habilitado e havendo criptomoedas na carteira, percorre todas as criptomoedas elegíveis em uma única consulta em lote.
- Uma fonte não chama outra fonte como fallback durante a mesma rodada.

As fontes podem devolver preços com timestamps diferentes. Para cada ativo, o preço canônico exibido é sempre o candidato positivo com o timestamp de mercado mais recente entre todas as fontes persistidas. Timestamp de busca não substitui timestamp de mercado. Um preço mais antigo nunca sobrescreve um mais novo; em falhas, o último preço válido permanece no cache.

## Locks de rede

O lock global `EXTERNAL_HTTP_REQUEST_LOCK` permanece ativo para toda requisição HTTP. Locks por provedor e a lease SQLite continuam protegendo o estado e evitando ciclos concorrentes. O worker não usa `ThreadPoolExecutor`, `yfinance.download(threads=True)` ou chamadas simultâneas entre APIs.

## Tabela quotes e polling

A tabela `quotes` mantém ticker, preço, moeda, fonte, timestamp de mercado, timestamp da consulta, status e variação. O endpoint `/api/cotacoes/poll` continua lendo apenas SQLite. A interface continua fazendo polling em 20 segundos; a cadência de 15 minutos governa somente o worker de atualização externa.

## Métricas SQLite

Cada rodada grava início, término, duração de parede, total de ativos, atualizados e falhos em `quote_cycle_metrics`. O detalhamento da fonte escolhida e fontes puladas fica em `quote_provider_metrics`. A telemetria não altera preços, quotas ou a política de rotação. Se a gravação das métricas falhar, a cotação válida já gravada continua disponível.

O APK Android permanece em v7.0.42. Esta entrega altera somente o servidor para v7.0.44; o APK não foi recompilado.
