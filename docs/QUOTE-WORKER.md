# Worker de cotações da carteira

## Execução

O worker é iniciado no container Docker por `LONELY_WALLET_ENABLE_QUOTE_WORKER=1`. Fora do container, permanece desativado por padrão, evitando consultas externas durante testes e execução local.

A aplicação continua em Flask + SQLite e o comando Gunicorn permanece com um worker e quatro threads HTTP. O worker de cotações roda em uma thread dedicada, fora do pool de requisições. Cada processo que o inicia tenta adquirir a lease `quote_worker_lease` no banco compartilhado de usuários. Apenas o proprietário da lease executa ciclos; um heartbeat renova a lease enquanto o ciclo está trabalhando. Isso mantém a exclusão mútua mesmo se Gunicorn passar a usar vários processos ou se o reloader importar a aplicação mais de uma vez.

## Ciclo e fontes

- O ciclo verifica a sessão B3 pelo calendário BVMF. Quando a bolsa está fechada, não consulta os provedores e mantém o último preço persistido.
- As posições atuais são lidas pela lógica existente da carteira, sem HTTP.
- Ações, FIIs, ETFs, BDRs e ativos internacionais são consultados em lote pelo `yfinance`, com a versão fixada em `requirements.txt`.
- Criptomoedas conhecidas usam o endpoint em lote do CoinGecko somente quando a credencial já cadastrada está habilitada.
- Quando o lote principal não fornece um preço utilizável, o worker usa um provedor secundário por rodada, seguindo o rodízio, os tokens e as janelas já existentes no projeto.
- Uma resposta só substitui a cotação canônica quando traz preço positivo e timestamp de mercado válido mais recente. Falhas não apagam preços anteriores.

### Por que os fallbacks continuam sequenciais

O código atual protege todas as chamadas HTTP externas com `EXTERNAL_HTTP_REQUEST_LOCK`, além dos locks e intervalos por provedor. Criar um `ThreadPoolExecutor` para esses fallbacks faria as tarefas aguardarem o mesmo lock global, sem paralelismo real. Remover essa proteção seria uma mudança de política de tráfego para Pluggy, indicadores e provedores de mercado. Por isso, esta implementação preserva a serialização atual e não cria concorrência artificial.

## Persistência e migração

A tabela `quotes` é a leitura canônica do preço atual e conserva o payload compatível com os campos consumidos pelo frontend, como `regularMarketPrice`, `quoteProvider`, `quoteLastUpdated` e `quoteFetchedAt`.

Os snapshots existentes em `wallet_snapshot_cache` e os caches de resposta das APIs não são removidos. Na primeira criação da tabela `quotes` em um banco de carteira já existente:

1. É criado um backup online pelo mecanismo nativo do SQLite.
2. O backup é validado com `PRAGMA integrity_check`.
3. Só depois o schema novo é criado e os snapshots de cotação válidos são copiados para `quotes`.
4. Os registros antigos permanecem disponíveis como fallback e trilha de migração.

Os backups ficam em `$DATA_DIR/backups/quotes-schema-migration/<carteira>/`, com permissões restritas. Bancos novos e vazios não geram um backup vazio.

Todas as conexões novas do worker são próprias da thread, usam `busy_timeout=15000` e fecham após operações curtas. O banco financeiro continua em WAL.

## Atualização da interface

O endpoint `/api/cotacoes/poll` consulta somente SQLite. A interface verifica esse endpoint a cada 20 segundos e atualiza o dashboard apenas quando a revisão persistida muda. A reconstrução completa do snapshot pelo navegador usa `/api/dashboard?full=1&refresh_quotes=0`, sem disputar as consultas externas do worker. SSE não foi adotado: o servidor de requisições usa threads limitadas e uma conexão SSE longa consumiria uma delas.

A rota `/api/ativo/<ticker>` permanece como consulta explícita acionada ao selecionar um ativo novo; ela pode consultar um provedor. As leituras normais da carteira e o polling não fazem chamadas externas.
