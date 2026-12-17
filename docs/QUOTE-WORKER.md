# Worker de cotações da carteira

## Execução

O worker é iniciado no container Docker por `LONELY_WALLET_ENABLE_QUOTE_WORKER=1`. Fora do container, permanece desativado por padrão, evitando consultas externas durante testes e execução local.

A aplicação continua em Flask + SQLite. O Gunicorn permanece com um worker e quatro threads HTTP. O worker de cotações roda em uma thread dedicada, fora do pool de requisições. Cada processo que o inicia tenta adquirir a lease `quote_worker_lease` no banco compartilhado de usuários. Apenas o proprietário da lease executa ciclos; um heartbeat renova a lease enquanto o ciclo está trabalhando. Isso mantém a exclusão mútua mesmo se Gunicorn passar a usar vários processos ou se o reloader importar a aplicação mais de uma vez.

## Ciclo e fontes

- O ciclo verifica a sessão B3 pelo calendário BVMF. Quando a bolsa está fechada, não consulta provedores e mantém o último preço persistido.
- As posições atuais são lidas pela lógica existente da carteira, sem HTTP.
- O worker seleciona **uma única fonte por rodada** e processa seus ativos em sequência. Não consulta Yahoo, CoinGecko, BRAPI, HG Brasil, Bolsai e Dados B3 simultaneamente, nem dispara outra fonte como fallback no mesmo intervalo.
- A lista de fontes de renda variável considera BRAPI, Yahoo e as APIs adicionais que estiverem habilitadas por token (HG Brasil, Bolsai e Dados B3). CoinGecko entra no rodízio apenas quando há criptomoedas na carteira e a credencial já cadastrada está habilitada.
- A fonte selecionada consulta seus ativos elegíveis: Yahoo e CoinGecko usam uma consulta em lote; as demais fontes são chamadas sequencialmente, ticker por ticker.
- O intervalo entre rodadas é calculado por `maior janela de revisita das fontes ativas / quantidade de fontes ativas`. A janela das APIs secundárias é de 30 minutos; para BRAPI é respeitada a espera efetiva estimada pelo plano, pela cota mensal restante e pelo tamanho da carteira. Essa estimativa usa somente o snapshot de consumo já persistido no SQLite e não faz uma chamada extra à API de uso. O valor calculado é persistido junto ao estado do rodízio.
- Bolsai e Dados B3 usam cache de 30 minutos, alinhado à janela de revisita. Uma falha não apaga a cotação anterior nem aciona outra fonte imediatamente. A próxima fonte será consultada na próxima rodada agendada.
- Uma resposta só substitui a cotação canônica quando traz preço positivo e timestamp de mercado válido mais recente. Falhas mantêm o último preço válido em SQLite, que pode ser marcado como desatualizado sem ser apagado.

### Por que as consultas continuam sequenciais

O código atual protege todas as chamadas HTTP externas com `EXTERNAL_HTTP_REQUEST_LOCK`, além dos locks e intervalos por provedor. Criar um `ThreadPoolExecutor` faria tarefas aguardarem o mesmo lock global, sem paralelismo real. Remover essa proteção mudaria a política de tráfego para Pluggy, indicadores e provedores de mercado. Por isso, cada rodada mantém uma única fonte selecionada e não cria concorrência artificial.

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
