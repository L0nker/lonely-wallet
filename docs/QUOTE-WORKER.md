# Worker de cotações · servidor v7.0.43

## Execução e persistência

A aplicação continua em Flask + SQLite, servida por Gunicorn com um worker e quatro threads HTTP. O QuoteWorker roda em thread dedicada, eleito por lease SQLite com heartbeat. A tabela canônica quotes, o endpoint /api/cotacoes/poll, o polling do frontend e o backup da migração permanecem preservados.

A telemetria é aditiva. Na primeira execução, são criadas somente as tabelas quote_cycle_metrics e quote_provider_metrics no banco da carteira. Nenhuma tabela existente é apagada ou reconstruída.

## Ciclo de atualização

1. O worker coleta as posições atuais pelo caminho de leitura SQLite.
2. Os tickers B3 e USD elegíveis entram em uma única invocação yfinance.download.
3. YFINANCE_DOWNLOAD_THREADS controla a concorrência interna (padrão 5; mínimo 4, máximo 6).
4. Apenas tickers B3 sem preço positivo e timestamp de mercado válido avançam para BRAPI → HG Brasil → Bolsai → Dados B3.
5. Cada ticker executa sua sequência de fallback individual. Até QUOTE_FALLBACK_MAX_WORKERS tickers são processados em paralelo; locks por provedor impedem duas requisições simultâneas para a mesma API.
6. Cripto usa uma chamada CoinGecko em lote, no seu próprio intervalo.
7. A cotação canônica só é substituída por preço positivo com timestamp válido mais novo. Falhas mantêm a última cotação.

Ações em USD usam Yahoo/yfinance. Os provedores brasileiros não são chamados como fallback para ações USD.

## Cota BRAPI e recusas HG

Antes de cada preço BRAPI, o worker consulta o snapshot de consumo persistido, desconta as chamadas locais desde a última leitura e preserva 30% da cota como reserva. Se o token estiver ausente, o snapshot for presumido/não verificável ou a margem segura for zero, BRAPI não é chamada e o ticker avança para HG Brasil. Cada chamada de preço BRAPI recebe apenas um ticker.

Recusas HG relacionadas ao plano (HTTP 402/403 ou mensagens explícitas de plano no corpo JSON) geram cooldown persistido de seis horas em api_provider_state. O cooldown impede repetir a tentativa a cada ciclo. Respostas 429 de qualquer provedor respeitam Retry-After e cooldown.

## Cooldown Yahoo

O yfinance é chamado com threads=N, usando o limite configurado. O cooldown de 429 usa a tabela SQLite api_provider_state e sobrevive ao reinício do container. Erros YFRateLimitError/HTTP 429 ou mensagens de rate-limit no logger yfinance ativam a pausa. O padrão é 900 segundos, ajustável por YAHOO_RATE_LIMIT_COOLDOWN_SECONDS.

## Janelas de mercado

- B3: padrão 600 segundos; não consulta provedores brasileiros quando a sessão BVMF estiver fechada.
- Ações em USD: padrão 300 segundos, somente durante a sessão NYSE.
- Cripto: padrão 300 segundos, mercado 24/7.

As três janelas são persistidas separadamente no SQLite e configuráveis por B3_QUOTE_REFRESH_INTERVAL_SECONDS, USD_QUOTE_REFRESH_INTERVAL_SECONDS e CRYPTO_QUOTE_REFRESH_INTERVAL_SECONDS.

## Locks de rede

Os provedores de cotação BRAPI, HG Brasil, Bolsai, Dados B3, Yahoo e CoinGecko usam locks próprios. O lote Yahoo mantém somente o lock Yahoo durante o download. As requisições de provedores diferentes podem ocorrer em paralelo, mas nunca duas chamadas concorrentes para o mesmo provedor.

EXTERNAL_HTTP_REQUEST_LOCK continua protegendo:
- _provider_get para provedores que não são cotações (BCB, IBGE, FRED e outras fontes macro/indicadores);
- autenticação Pluggy, no POST para /auth;
- chamadas da API Pluggy via requests.request durante sincronização de itens e investimentos.

O paralelismo novo é limitado ao subsistema de cotações. Pluggy e indicadores não ganham concorrência adicional.

## Métricas SQLite

Cada ciclo executado grava início, término, duração de parede, quantidade de ativos, atualizados e falhos em quote_cycle_metrics. Os tempos acumulados, tentativas, sucessos, falhas e saltos por fonte ficam em quote_provider_metrics. Como os provedores podem rodar paralelamente, a soma dos tempos dos provedores pode ser maior que a duração total do ciclo.

A telemetria não é usada para alterar preços, quotas ou a política de atualização. Se a gravação das métricas falhar, a cotação válida já gravada continua disponível.

## Benchmark e medição real

scripts/benchmark_quote_worker.py executa uma simulação determinística sem rede, comparando 25 esperas sequenciais com um pool limitado a cinco tarefas simultâneas. O resultado é medição da simulação, não do Yahoo ou do ZimaOS.

O worker anterior não persistia duração de ciclos; por isso não há medição real histórica antes para comparar. A partir da v7.0.43, a duração real após implantação e os tempos por provedor ficam gravados no SQLite.

## Tabela quotes e polling

A tabela quotes mantém preço, moeda, fonte, timestamp de mercado, timestamp de busca e payload compatível com o frontend. O endpoint /api/cotacoes/poll continua lendo apenas SQLite. Não foi adicionada chamada externa no caminho normal de leitura.

O APK Android permanece em v7.0.42. Esta entrega altera somente o servidor para v7.0.43; o APK não foi recompilado.
