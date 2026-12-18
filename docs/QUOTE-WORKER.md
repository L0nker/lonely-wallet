# Worker de cotações · servidor v7.0.44

## Execução e persistência

A aplicação continua em Flask + SQLite, servida por Gunicorn com um worker e quatro threads HTTP. O QuoteWorker roda em thread dedicada, eleito por lease SQLite com heartbeat. O polling da interface continua em 20 segundos e lê somente o endpoint `/api/cotacoes/poll`, que consulta a tabela canônica `quotes`. O backup de migração da tabela de cotações foi preservado.

A telemetria é aditiva. São mantidas as tabelas `quote_cycle_metrics` e `quote_provider_metrics`; cada rodada registra início, fim, duração total, ativos elegíveis, atualizados, falhos e métricas da fonte usada. Nenhuma tabela financeira existente é apagada ou reconstruída.

## Rodízio intradiário e fallback de fechamento

O rodízio durante a sessão B3 usa exclusivamente fontes capazes de fornecer cotação intradiária:

1. Yahoo Finance, primeira escolha quando não estiver em cooldown 429.
2. BRAPI, somente quando houver token ativo e margem mensal segura para os ativos ainda sem preço válido.
3. HG Brasil, somente quando houver credencial ativa e sem restrição de plano/cooldown.

Bolsai e Dados B3 ficam fora da lista de fontes intradiárias, independentemente de suas chaves estarem configuradas. Permanecem disponíveis em Configurações → Integrações e APIs, mas são fontes de fechamento diário e só podem ser usadas como fallback por ativo quando a B3 estiver fechada. Se todas as fontes intradiárias falharem durante o pregão, o worker preserva o preço anterior e registra o motivo; não chama Bolsai nem Dados B3 enquanto a B3 estiver aberta.

O intervalo entre rodadas continua configurado por `LONELY_WALLET_QUOTE_ROUND_SECONDS`: padrão 900 segundos (15 minutos), mínimo 300 segundos. A revisão individual de cada fonte continua respeitando sua janela mínima e seu cooldown persistido. A revisita estimada depende da quantidade de fontes intradiárias ativas: com Yahoo, BRAPI e HG Brasil ativos, cada rodada começa a cada 15 minutos e cada fonte volta em aproximadamente 45 minutos, salvo cooldown, janela mínima ou cota.

Cada ciclo começa novamente pelo Yahoo quando não estiver em cooldown. As fontes intradiárias seguintes cobrem somente os ativos que ainda não tiveram preço válido nesse ciclo. Se uma fonte consultada numa rodada retornar **zero preços válidos**, o worker registra o motivo e tenta imediatamente a próxima fonte ainda não tentada. Esse avanço imediato ocorre no máximo uma vez por ciclo; as demais fontes seguem no ritmo normal de 15 minutos. Se houver 429 do Yahoo, o cooldown permanece salvo em SQLite e a próxima fonte elegível é tentada sem aguardar a próxima rodada quando o Yahoo não produzir nenhum preço válido.

Antes de BRAPI, o worker lê a cota mensal verificada, desconta chamadas locais já registradas e mantém a reserva de 30%. A BRAPI só é escolhida quando a margem segura cobre todos os ativos ainda sem preço intradiário válido. Se não cobrir, a fonte é pulada, o motivo e as quantidades são gravados no snapshot/log, e o cursor avança.

Cada fonte mantém o horário da última rodada. Quando a janela mínima do provedor ainda não terminou, a fonte é pulada antes de qualquer requisição. Cooldowns persistidos também causam salto. Respostas HTTP 429 respeitam `Retry-After` e gravam `cooldown_until`, código e motivo em `api_provider_state`, sobrevivendo a reinícios do container. Recusas de plano HG Brasil mantêm cooldown persistido de seis horas.

Com a B3 fechada, Bolsai e Dados B3 podem ser consultadas sequencialmente **por ativo** para tentar obter o último fechamento disponível. O fallback não faz uma rodada global dessas fontes e nunca roda enquanto o pregão está aberto. Ativos em USD continuam no fluxo Yahoo; CoinGecko segue independente para criptomoedas.

A tela Configurações → Integrações e APIs continua exibindo as conexões de todas as APIs, o intervalo do rodízio intradiário, a ordem intradiária e o estado/cooldown das fontes. Bolsai e Dados B3 permanecem identificadas como fallback diário.

## Tabela quotes e polling

A tabela `quotes` mantém ticker, preço, moeda, fonte, timestamp de mercado, timestamp da consulta, status e variação. O endpoint `/api/cotacoes/poll` continua lendo apenas SQLite. A interface continua fazendo polling em 20 segundos; a cadência de 15 minutos governa somente o worker de atualização externa.

## Métricas SQLite

Cada rodada grava início, término, duração de parede, total de ativos consultados, preços novos, ativos preservados e falhas em `quote_cycle_metrics`. O detalhamento de cada fonte usada ou pulada fica em `quote_provider_metrics`. O log também informa fontes usadas, quantidade atualizada, quantidade preservada e se houve avanço imediato. A telemetria não altera preços, quotas ou a política de rotação. Se a gravação das métricas falhar, a cotação válida já gravada continua disponível.

O APK Android permanece em v7.0.42. Esta entrega altera somente o servidor para v7.0.44; o APK não foi recompilado.
