<div align="center">
  <img src="app/static/lonely-wallet-logotype.png" alt="Lonely Wallet" width="360">
  <h1>Lonely Wallet</h1>
  <p><strong>Gerenciador pessoal de carteira de investimentos, auto-hospedado em Docker.</strong></p>
  <p>
    Interface em português (Brasil) · Python/Flask · SQLite · Docker
  </p>
</div>

---

## Índice

- [Sobre o projeto](#sobre-o-projeto)
- [Principais recursos](#principais-recursos)
- [Uso em celulares e tablets](#uso-em-celulares-e-tablets)
- [Aplicativo Android com Tailscale integrado](#aplicativo-android-com-tailscale-integrado)
- [Como os dados são obtidos](#como-os-dados-são-obtidos)
- [Arquitetura](#arquitetura)
- [Requisitos](#requisitos)
- [Instalação no ZimaOS/CasaOS](#instalação-no-zimaoscasaos)
- [Instalação com Docker Compose](#instalação-com-docker-compose)
- [Primeiro acesso, usuários e carteiras](#primeiro-acesso-usuários-e-carteiras)
- [Isolamento de dados por usuário e carteira](#isolamento-de-dados-por-usuário-e-carteira)
- [Guia de uso](#guia-de-uso)
  - [Resumo](#1-resumo)
  - [Proventos](#2-proventos)
  - [Patrimônio](#3-patrimônio)
  - [Lançamentos](#4-lançamentos)
  - [Importação da B3](#5-importação-da-b3)
  - [Distribuição da carteira](#6-distribuição-da-carteira)
  - [Rankings e mercado](#7-rankings-e-mercado)
  - [Configurações e APIs](#8-configurações-e-apis)
  - [Segurança](#9-segurança)
- [Configuração da Pluggy](#configuração-da-pluggy)
- [Provedores de dados](#provedores-de-dados)
- [Configurações do container](#configurações-do-container)
- [Arquivos e persistência](#arquivos-e-persistência)
- [Backup e restauração](#backup-e-restauração)
- [Atualização de versão](#atualização-de-versão)
- [Diagnóstico e solução de problemas](#diagnóstico-e-solução-de-problemas)
- [API HTTP interna](#api-http-interna)
- [Desenvolvimento e testes](#desenvolvimento-e-testes)
  - [Preparar dependências offline](#preparar-dependências-offline)
- [Limitações conhecidas e avisos](#limitações-conhecidas-e-avisos)
- [Privacidade e segurança operacional](#privacidade-e-segurança-operacional)
- [Licença](#licença)

---

## Uso em celulares e tablets

A interface web é responsiva e pode ser aberta pelo navegador do celular ou tablet usando o mesmo endereço do servidor. Não é necessário criar outra carteira nem sincronizar bancos separados.

### Navegação

- Em telas estreitas, a navegação principal fica em uma faixa horizontal. Deslize para os lados para acessar Resumo, Proventos, Patrimônio, Lançamentos, Distribuição e Rankings. Commodities, Moedas e Índices ficam em abas dentro de Rankings; Configurações é acessada pela engrenagem no cabeçalho. O cabeçalho mantém o seletor de carteira e os controles essenciais, sem um atalho externo separado para o Investidor10.
- As trocas de páginas deslizam lateralmente conforme a direção da navegação. Modais, menus, sugestões, seletor de carteiras e painéis internos usam entradas curtas e leves; a animação não espera o carregamento dos dados e respeita a preferência do sistema por movimento reduzido.
- Em telas mobile, o cabeçalho mostra somente o ícone da carteira. O botão de menu agrupa privacidade, tema claro/escuro, Favoritos, Configurações, novo lançamento e saída; a mesma interação funciona em retrato e em paisagem em celulares com tela sensível ao toque.
- Na página Lançamentos, a ação **Importar tabela da B3** fica ao lado de **Editar importações da B3**, mantendo a importação no contexto de operações. A importação não aparece no menu global mobile.
- Os painéis e indicadores passam para uma ou duas colunas conforme a largura disponível.

### Tabelas

Algumas tabelas possuem mais colunas do que cabem em um celular. Para manter os números e títulos legíveis, a tabela conserva sua largura mínima e o contêiner permite deslizar horizontalmente. Isso não amplia a página inteira; somente a área da tabela se move.

### Rankings e mercado

A página Rankings reúne quatro abas, nesta ordem: Rankings, Commodities, Moedas e Índices. Use as abas internas para alternar entre rankings de ativos e consultas de mercado. As abas preservam a área superior de hover e foco, usam o mesmo ícone de troféu da navegação principal e não cortam o realce. Nas abas Commodities, Moedas e Índices, o seletor de ordenação fica no canto superior direito, imediatamente acima dos cards, sem a legenda redundante “Ordenar por”, inclusive em telas estreitas.

### Configurações e APIs

O botão de engrenagem no cabeçalho abre Configurações. A seção Integrações e APIs aparece primeiro; abaixo ficam os controles da conta, PIN e gerenciamento de usuários conforme as permissões.

### Gráficos e filtros

Gráficos, seletores de período, filtros de classe e ativo ocupam a largura disponível. Os filtros e os controles **Ordenar por** seguem o tema visual do projeto, tanto no modo escuro quanto no claro, incluindo o botão do seletor, a lista de opções e o destaque da opção selecionada. Quando há vários controles, eles são reorganizados em linhas para evitar campos estreitos. Para gráficos com muitos períodos, mantenha o celular na orientação que ofereça melhor leitura.

### Formulários e diálogos

Formulários passam a uma coluna. Diálogos abrem próximos à parte inferior da tela e podem ser rolados independentemente, permitindo alcançar os botões mesmo quando o teclado virtual está aberto.

### Recomendações de uso

- Use um navegador atualizado (Chrome, Firefox, Edge ou Safari).
- Para acesso dentro de casa, abra o endereço local do ZimaOS pela mesma rede Wi-Fi.
- Para acesso externo, use uma VPN privada ou um proxy reverso com HTTPS válido. Não exponha diretamente a porta HTTP 8085 à internet.
- Em telas de 280 px ou mais, o layout reorganiza os principais componentes. A experiência final ainda depende do navegador, escala de fonte e tamanho real do dispositivo.

> A revisão responsiva foi verificada em larguras de referência de 280 px a 1.920 px, incluindo orientação retrato e paisagem. A validação automatizada não substitui o teste em aparelhos físicos e navegadores diferentes.

A revisão responsiva não substitui um aplicativo Android/iOS nativo. A interface mobile é a mesma aplicação web, ligada ao mesmo servidor e aos mesmos dados.

## Aplicativo Android com Tailscale integrado

O **Lonely Wallet Android v7.0.42** é um cliente nativo complementar que abre a mesma instalação do servidor em execução no ZimaOS/CasaOS. Ele não cria um banco financeiro separado.

- **Guia de instalação e configuração:** [android/README.md](android/README.md)
- Cliente Tailscale `tsnet` integrado ao APK. Não é necessário instalar o app Tailscale separadamente no celular.
- Campo editável para o IP IPv4 ou IPv6 atual do servidor na Tailnet. O campo começa vazio e salva o endereço no aparelho. A porta remota é `8085`.
- **Autenticação por usuário e PIN:** a conta é autenticada na tela web do Lonely Wallet. Esta versão Android não possui opção nem fluxo de biometria.
- **Entrar automaticamente:** desligado por padrão e opcional. Quando ativado, a primeira autenticação continua sendo feita com usuário e PIN; após um login aceito pelo servidor, o app armazena as credenciais cifradas no armazenamento privado do Android e tenta reutilizá-las quando a sessão web expira.
- **Proteção do cache:** as credenciais de entrada automática são cifradas com AES-GCM, e a chave é protegida pelo Android Keystore. Desativar a entrada automática remove o cache e a chave locais.
- Interface nativa no tema escuro do Lonely Wallet, com área segura para relógio, câmera/notch e navegação por gestos.
- Identidade visual nativa atualizada na v7.0.42: arte horizontal oficial no launcher e splash, proporção original preservada, margens superiores e inferiores maiores e logotipo completo preservado na tela de conexão.
- Preferências de IP e entrada automática, além dos estados de cards do WebView, são preservadas no aparelho.

### Configuração resumida

1. Mantenha o servidor Lonely Wallet ativo no Docker e o Tailscale do ZimaOS conectado à Tailnet.
2. Descubra o IP atual do host com `sudo docker exec tailscale tailscale ip -4`.
3. Confirme que o serviço responde pela porta host `8085` e que as ACLs/grants permitem o acesso do celular.
4. Siga [o tutorial Android](android/README.md) para preparar o Windows, compilar e instalar o APK.
5. No primeiro uso, informe o IP do seu próprio servidor, escolha se deseja ativar a entrada automática e autorize o novo dispositivo no navegador quando solicitado.

O repositório não deve conter IP privado, auth key, senha ou credencial administrativa da Tailnet. Não exponha a porta HTTP 8085 diretamente à internet; use as ACLs/grants da Tailnet para limitar o acesso.

## Sobre o projeto

O **Lonely Wallet** é uma aplicação pessoal para registrar e acompanhar uma carteira de investimentos. Ela é executada no próprio servidor do usuário, normalmente em um equipamento com ZimaOS/CasaOS e Docker, e é acessada pelo navegador de um computador, tablet ou celular.

A aplicação reúne em uma única interface:

- posições e patrimônio por classe de ativo;
- compras, vendas e operações agendadas;
- proventos recebidos e eventos de pagamento anunciados;
- importação de movimentações por planilha Excel da B3;
- integração Open Finance com a Pluggy;
- fontes externas de cotações, histórico e indicadores econômicos;
- distribuição atual da carteira e percentuais-alvo;
- proteção de acesso por PIN.

O servidor local é a fonte central dos dados. Cada usuário entra com username + PIN; dentro da conta pode alternar entre até três carteiras. Os dados financeiros e as conexões bancárias Pluggy são isolados por carteira. As credenciais de APIs de mercado são compartilhadas entre as carteiras do mesmo usuário, mas não entre usuários. O mesmo usuário pode acessar suas carteiras em diferentes dispositivos, sem duplicar os dados.

## Principais recursos

| Área | O que oferece |
|---|---|
| **Resumo** | Indicadores consolidados, evolução do patrimônio, alocação e grupos de ativos. |
| **Proventos** | Recebimentos confirmados, eventos anunciados, filtros por período, classe e ativo, histórico e distribuição. |
| **Patrimônio** | Evolução histórica e composição da carteira por classe. |
| **Lançamentos** | Cadastro, edição, exclusão e exportação de compras e vendas. |
| **Importação B3** | Prévia, importação e gerenciamento de lotes de planilhas `.xlsx` exportadas pela B3. |
| **Distribuição** | Definição de percentuais-alvo e comparação com a composição atual. |
| **Favoritos** | Consulta de ativos favoritos e calculadoras automáticas Bazin e Graham, sem formulários de cálculo manual. |
| **Rankings** | Classificação de ativos e abas de consulta de Commodities, Moedas e Índices. |
| **Configurações** | Integrações e APIs, credenciais, conexões Pluggy, usuários, PIN e controles da conta. |
| **Segurança** | Usuários com username + PIN, cadastro controlado de contas, alteração de usuário/PIN e bloqueio da sessão. |
| **Carteiras personalizadas** | Até três carteiras por usuário, com dados financeiros e conexões bancárias Pluggy independentes; credenciais de API compartilhadas entre carteiras do mesmo usuário. |

### Classes de ativos

O cadastro de operações reconhece as seguintes classes: Ações, FIIs, ETFs, BDRs, ETFs Internacionais, Stocks, REITs, Criptomoedas, Renda Fixa, Tesouro Direto, Fundos de Investimentos e Outros.

A disponibilidade de cotação, histórico, indicadores e cálculo de saldo varia conforme a classe e os dados disponibilizados pelas fontes configuradas. A página **Proventos** é destinada a ativos com eventos de proventos elegíveis; títulos de renda fixa e Tesouro não são apresentados nessa página.

## Como os dados são obtidos

O aplicativo combina dados informados pelo usuário com informações fornecidas por serviços externos:

1. **Lançamentos manuais:** compras e vendas registradas pelo usuário.
2. **Planilha B3:** operações e proventos identificados em uma planilha de movimentações exportada pelo investidor.
3. **Pluggy:** posições e movimentações de investimento retornadas pelas conexões autorizadas.
4. **Provedores de mercado:** cotações, séries históricas, eventos anunciados e indicadores, conforme a cobertura de cada serviço.
5. **Fontes públicas:** séries econômicas oficiais e dados abertos utilizados pelos cálculos que possuem integração implementada.

O aplicativo mantém cache de respostas e dados históricos para reduzir chamadas repetidas e melhorar o tempo de carregamento. Cache não transforma uma cotação antiga em cotação atual; confira a data de referência apresentada pela interface.

### Recebimentos e previsões de proventos

- Um evento anunciado por uma fonte de mercado é uma **previsão**, não um comprovante de crédito.
- A classificação de recebimento efetivo depende de uma movimentação de investimento Pluggy importada e conciliada com o evento correspondente.
- Uma data de pagamento passada, por si só, não confirma que o dinheiro foi recebido.
- Eventos não confirmados depois da data prevista deixam de participar da projeção exibida, mas os registros históricos permanecem armazenados para auditoria e conciliação.
- Valores futuros são estimativas calculadas com os dados do evento e a posição elegível na data-com. Podem divergir do valor efetivamente creditado.

## Arquitetura

```mermaid
flowchart TD
    U[ navegador do usuário ] -->|HTTP na rede local ou HTTPS via proxy/VPN| W[Gunicorn + Flask]
    W --> U[(users.db · contas e carteiras)]
    W --> A[(ativos.db por carteira)]
    W --> T[(tokens.db compartilhado por usuário)]
    W --> C[Cache separado por carteira]
    W --> P[Pluggy Open Finance]
    W --> M[Provedores de mercado]
    W --> E[Fontes econômicas públicas]
```

- **Backend:** Python 3.12, Flask e Gunicorn com worker `gthread`.
- **Interface:** HTML, CSS e JavaScript servidos pelo próprio Flask.
- **Dados:** SQLite; registro central de usuários, um `ativos.db` por carteira e um cofre `tokens.db` por usuário. Os registros de conexão bancária Pluggy permanecem no `ativos.db` da carteira.
- **Execução:** container Docker com usuário de aplicação sem privilégios após a preparação inicial do volume.
- **Fuso padrão:** `America/Sao_Paulo`.
- **Gráficos:** Chart.js 4.6.1 quando o bundle local passa na verificação de integridade; caso contrário, o projeto inclui um renderer alternativo offline.

## Requisitos

### Para executar pelo pacote-fonte

- Docker Engine instalado e em execução.
- Docker Compose v2 (`docker compose`).
- Acesso ao diretório em que o projeto será instalado.
- Espaço em disco para os bancos SQLite, cache e backups.
- Conexão à internet para consultar provedores externos. A aplicação pode abrir sem que todas as APIs estejam disponíveis, mas os dados externos podem ficar incompletos ou desatualizados.

### Compatibilidade declarada pelo pacote

- O metadado de distribuição CasaOS/ZimaOS declara `amd64`.
- A imagem base do Dockerfile é `python:3.12-slim`.
- A configuração padrão reserva até 4 GB de memória e 1 CPU no bloco de recursos do Compose. A aplicação real deve ser dimensionada conforme o número de ativos, histórico, frequência de consulta e recursos do host.

## Instalação no ZimaOS/CasaOS

O pacote inclui `docker-compose.yml` com metadados `x-casaos` para a integração com interfaces compatíveis com CasaOS/ZimaOS.

### Instalação pelo projeto-fonte

1. Baixe e extraia o ZIP da versão desejada.
2. Coloque os arquivos do projeto em um diretório persistente, por exemplo `/DATA/AppData/lonely-wallet`.
3. Confirme que o `docker-compose.yml` está nesse diretório.
4. Crie o diretório persistente de dados:

   ```bash
   mkdir -p /DATA/AppData/lonely-wallet/data
   ```

5. Abra um terminal/SSH no servidor e entre na pasta do projeto:

   ```bash
   cd /DATA/AppData/lonely-wallet
   ```

6. Construa e inicie o container:

   ```bash
   docker compose up -d --build
   ```

7. Acompanhe a inicialização:

   ```bash
   docker compose logs -f --tail=100 lonely-wallet
   ```

8. No navegador de um dispositivo da mesma rede, acesse:

   ```text
   http://IP_DO_ZIMAOS:8085
   ```

   Substitua `IP_DO_ZIMAOS` pelo endereço IP do seu servidor.

### Instalação usando imagem já publicada

O Compose declara `lonker/lonely-wallet:latest` e também contém uma seção `build` para construção local. Se a intenção for usar exclusivamente uma imagem publicada, confirme primeiro que a tag desejada existe no registry e ajuste/remova a seção `build` conforme o método de implantação escolhido. Não presuma que `latest` corresponde a uma versão específica: para implantação reproduzível, prefira uma tag versionada publicada e verificada.

### Portas

| Origem no host | Porta no container | Uso |
|---:|---:|---|
| `8085` | `8080` | Interface web e API HTTP interna |

Se a porta `8085` já estiver ocupada, altere o lado esquerdo do mapeamento, por exemplo `8086:8080`, e atualize também o metadado `x-casaos.port_map`. Depois recrie o container.

## Instalação com Docker Compose

A configuração incluída no pacote utiliza, entre outros, os seguintes parâmetros:

```yaml
services:
  lonely-wallet:
    image: lonker/lonely-wallet:latest
    build:
      context: .
      dockerfile: Dockerfile
    container_name: lonely-wallet
    restart: unless-stopped
    network_mode: bridge
    ports:
      - "8085:8080"
    environment:
      BRAPI_TOKEN: ""
      BRAPI_MAX_TICKERS_PER_REQUEST: "1"
      BRAPI_REQUEST_GAP_SECONDS: "0.35"
      PLUGGY_REQUEST_GAP_SECONDS: "1.0"
      EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS: "1.0"
      BRAPI_SANDBOX_REQUEST_GAP_SECONDS: "4.0"
      COINGECKO_PUBLIC_REQUEST_GAP_SECONDS: "12.0"
      ASSETS_DB_PATH: /data/ativos.db
      TOKEN_DB_PATH: /data/tokens.db
      USER_DB_PATH: /data/users.db
      DB_PATH: /data/carteira.db
      TZ: America/Sao_Paulo
    volumes:
      - /DATA/AppData/lonely-wallet/data:/data
```

Use o arquivo completo distribuído no projeto. O trecho acima é apenas uma visualização dos parâmetros centrais, não substitui o Compose integral.

### Healthcheck

O container executa `/srv/scripts/healthcheck.py` a cada 30 segundos, com timeout de 5 segundos, três tentativas e período inicial de 40 segundos. O healthcheck consulta `http://127.0.0.1:8080/api/health` e verifica a disponibilidade da aplicação, dos bancos e do motor de gráficos.

Quando o Chart.js oficial não está disponível ou não passa na verificação, mas o renderer alternativo está operacional, a API pode informar `degraded`. Esse estado é diferente de `unhealthy`: a aplicação pode continuar utilizável, mas os gráficos estarão no modo alternativo.

## Cache persistente e atualização automática

O servidor atualiza os caches sem depender de botão ou navegador aberto. O agendador local percorre uma única tarefa por ciclo de 60 segundos e persiste seu cursor no SQLite de cada carteira para continuar de onde parou após reinício. Cotações da carteira e benchmarks são divididos por ticker/série; após até cinco cotações individuais, o Resumo é reconstruído usando os valores já persistidos, sem repetir consultas externas.

- Resumo, posições, totais, operações, proventos e histórico patrimonial usam snapshots SQLite.
- Respostas HTTP de provedores externos são guardadas em `api_response_cache`, com validade e janela de uso de cache antigo para contingência.
- Favoritos mantêm cotações e indicadores em cache SQLite por ativo.
- Benchmarks, classificações do Patrimônio e páginas de mercado têm snapshots próprios.
- A fila automática não inicia outra tarefa enquanto houver sincronização Pluggy, atualização de proventos ou reconstrução do histórico patrimonial em andamento. Quando um Item Pluggy precisa sincronizar, ele usa o ciclo do agendador e os caches externos aguardam.
- A sincronização Pluggy continua automática e local, com intervalo mínimo de uma hora por Item; apenas um Item é processado por ciclo do agendador.
- O Resumo e Proventos leem o snapshot local e verificam novas versões em segundo plano. Não há botões de atualização manual nessas páginas.

### Respeito aos limites das fontes externas

As chamadas HTTP externas são serializadas para não haver consultas concorrentes do servidor. O intervalo entre chamadas é controlado e persistido por provedor:

- brapi com token: `BRAPI_REQUEST_GAP_SECONDS` (padrão do Compose: 0,35 s), com somente uma chamada simultânea. Sem token, o sandbox usa `BRAPI_SANDBOX_REQUEST_GAP_SECONDS` (4 s por padrão) para respeitar o limite de 20/min por IP.
- Pluggy: `PLUGGY_REQUEST_GAP_SECONDS` (padrão do Compose: 1,0 s), além do máximo de um Item por ciclo e uma hora entre tentativas do mesmo Item.
- CoinGecko sem chave Demo: `COINGECKO_PUBLIC_REQUEST_GAP_SECONDS` (12 s por padrão). Com chave Demo, 1 s.
- Investidor10 e demais provedores: `EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS` (padrão: 1,0 s).

Respostas 429, 408, 425 e 5xx ativam cooldown persistido; quando a fonte envia `Retry-After`, o servidor respeita esse prazo. Durante uma pausa ou indisponibilidade, o último valor válido permanece disponível no cache, identificado como desatualizado quando aplicável. Os intervalos não substituem limites específicos do plano contratado: o provedor continua sendo a autoridade final e seu cooldown tem prioridade.

## Primeiro acesso, usuários e carteiras

### Primeiro acesso após atualizar uma instalação antiga

A primeira pessoa que configurar uma instalação atualizada torna-se o **Master da instalação** e recebe a carteira existente como **Padrão**. O banco atual `ativos.db` e o cofre legado `tokens.db` são associados a essa conta, preservando operações, proventos, posições, credenciais de API e conexões Pluggy legadas.

1. Abra o endereço do Lonely Wallet no navegador.
2. Na tela inicial, informe um username (3 a 24 caracteres) e crie um PIN de 6 a 12 números.
3. Confirme o PIN.
4. Se a instalação antiga tinha um PIN ativo, informe-o no campo **PIN antigo da instalação** para autorizar a associação dos dados existentes à primeira conta.
5. Conclua a configuração. A carteira anterior será exibida como **Padrão**.

Em uma instalação realmente nova, não há PIN antigo para informar.

### Hierarquia de permissões

| Papel | O que pode fazer | Limites |
|---|---|---|
| **Master** | Criar Usuários comuns e Admins; listar, renomear, redefinir PIN, promover/rebaixar e excluir qualquer conta não-Master; gerenciar seu próprio username e PIN; apagar a própria conta a qualquer momento. | É a primeira conta cadastrada e existe exatamente um Master. Nenhuma outra conta pode gerenciá-lo, redefinir seu PIN, alterar seu papel ou excluí-lo. Se houver outras contas quando o Master sair, a conta restante mais antiga é promovida automaticamente a Master; se for a última conta, a instalação é reiniciada. |
| **Admin** | Criar somente Usuários comuns; listar a própria conta e Usuários comuns; redefinir PIN e excluir Usuários comuns; alterar seu próprio username e PIN; apagar a própria conta. | Não pode criar Admins, visualizar outros Admins ou o Master, renomear outras contas, redefinir PIN de Admins, alterar papéis ou gerenciar outras contas Admin. |
| **Usuário comum** | Usar suas próprias carteiras e dados financeiros; redefinir o próprio PIN; apagar a própria conta. | Não pode criar, listar ou gerenciar outras contas nem alterar o próprio username. A autoexclusão remove somente seus dados; as demais contas permanecem intactas. |

O papel inicial é selecionado pelo **Master** (Usuário comum ou Admin) ou pelo **Admin** (somente Usuário comum) durante a criação. Depois que a conta existe, **somente o Master pode promover um Usuário comum a Admin ou rebaixar um Admin a Usuário comum**. O Admin pode criar, redefinir PIN e excluir exclusivamente Usuários comuns. Essas regras são aplicadas no backend, independentemente dos controles exibidos na interface.

### Exclusão da própria conta

- **Master com outras contas restantes:** pode excluir sua própria conta após confirmar o PIN e digitar `TRANSFERIR MASTER E EXCLUIR MINHA CONTA`. A conta restante mais antiga (`created_at`, com desempate pelo ID) é promovida automaticamente a Master dentro da mesma transação SQLite. O `auth_version` dessa conta é incrementado para invalidar a sessão antiga e exigir novo login. São removidos somente os dados, carteiras, tokens compartilhados entre as carteiras e caches do Master que saiu; as contas e os dados dos demais usuários permanecem preservados. Se o Master possuía a carteira legada, os bancos legados da raiz (`ativos.db`, `carteira.db`, `tokens.db` e cache legado, incluindo sidecars SQLite) também são colocados em quarentena e excluídos. As chaves globais necessárias aos usuários restantes são preservadas.
- **Master como último usuário:** pode excluir a própria conta com a confirmação `APAGAR TODA A INSTALAÇÃO`. Essa ação apaga os dados locais da instalação dentro do volume, preserva o schema vazio de `users.db` para o primeiro acesso e reinicia o cadastro do Master.
- A transferência de Master não compartilha nem transfere os dados financeiros do usuário que saiu. Backups anteriores continuam preservados; cópias da conta excluída dentro de arquivos de backup precisam ser eliminadas separadamente se essa for a intenção.
- **Admin:** pode apagar a própria conta e todos os dados vinculados a ela, sem afetar as demais contas.
- **Usuário comum:** pode apagar a própria conta e todos os dados vinculados a ela, sem afetar as demais contas.
- A exclusão exige o PIN atual e uma frase de confirmação explícita. Arquivos de backup antigos não são modificados automaticamente; se houver cópias da conta em backups, elas precisam ser tratadas separadamente conforme a política de retenção.
- A lista **Gerenciar usuários** mostra uma ação **Excluir** somente para contas que o papel atual tem autorização para excluir. O botão **Excluir minha conta** aparece na própria seção Configurações para todos os papéis autenticados.

### Transferência automática de Master na autoexclusão

A autoexclusão do Master é uma operação explícita e independente de exclusão de outros usuários:

1. O Master informa o PIN atual.
2. Quando há outras contas, deve digitar exatamente `TRANSFERIR MASTER E EXCLUIR MINHA CONTA`.
3. Dentro da transação de identidade, o sistema escolhe a conta mais antiga restante (`created_at`, depois `id`), remove a conta Master anterior e promove a escolhida.
4. A versão de autenticação do sucessor é incrementada. Ele precisa fazer login novamente para receber as permissões de Master.
5. Os bancos, tokens e caches exclusivos do Master que saiu são colocados em quarentena e excluídos; as carteiras e conexões das outras contas não são copiadas, alteradas ou removidas.
6. Chaves globais de criptografia e assinatura que os demais usuários ainda precisam são preservadas.

Se não houver outra conta, a frase de confirmação é `APAGAR TODA A INSTALAÇÃO` e o volume local é reiniciado para o primeiro acesso. A operação é recuperável: se o processo cair antes do commit da identidade, os arquivos em quarentena são restaurados; se cair após o commit, a inicialização conclui a exclusão. O marcador da conta removida permanece ativo durante o restante do processo atual para bloquear tarefas antigas em segundo plano; a rotina de recuperação o limpa na próxima inicialização. Se bancos legados do Master estiverem configurados fora de `/data`, a transferência é recusada de forma segura antes de apagar a conta; coloque esses bancos no volume de dados ou ajuste os caminhos para permitir a exclusão completa.

### Entrar e adicionar outras pessoas

Depois que o Master inicial estiver cadastrado:

- A tela de login solicita **nome de usuário + PIN**.
- Para adicionar outra pessoa, entre como Master ou Admin e abra **Configurações → Adicionar usuário**, informe username, PIN inicial, confirmação e o PIN atual do administrador.
- O Master pode escolher criar uma conta Usuário comum ou Admin. O Admin não recebe seletor de papel e cria somente contas Usuário comum.
- O usuário criado recebe uma carteira **Padrão** vazia, com banco financeiro próprio e um cofre de tokens de API próprio. Nenhuma conexão bancária Pluggy é copiada. As novas carteiras desse mesmo usuário compartilham esse cofre de credenciais, mas nunca os `itemId`, contas ou movimentações bancárias.
- Contas adicionais não recebem acesso aos dados de outras pessoas.
- Somente Master e Admin podem criar usuários. Master pode criar Usuários comuns e Admins; Admin pode criar somente Usuários comuns. O formulário não é renderizado para contas comuns. O endpoint `/api/auth/register` e a camada de persistência verificam novamente o papel do criador no servidor.
- O administrador não recebe automaticamente acesso ao conteúdo financeiro das carteiras dos demais usuários.

O Master e o Admin podem alterar seu próprio nome de usuário em **Configurações → Conta do usuário**, mediante confirmação do PIN atual. Todas as contas podem redefinir o próprio PIN na mesma página. O usuário comum não pode alterar seu username; somente o Master pode renomear outras contas. O Admin não exclui outras contas Admin nem o Master; o Master pode excluir Admins. Todos os usuários podem apagar a própria conta na seção **Configurações**. Quando o Master se autoexclui e existem outras contas, a conta mais antiga restante assume o papel Master e precisa entrar novamente; quando ele é o único usuário, a instalação é reiniciada. O PIN é obrigatório e não pode ser desativado.

### Isolamento de dados por usuário e carteira

- Cada usuário tem no máximo três carteiras. O cofre de credenciais dos provedores de API é único por usuário; dados bancários Pluggy não são compartilhados.
- A primeira é criada automaticamente com o nome **Padrão**. Seu nome pode ser alterado.
- As carteiras adicionais podem ter nome próprio, por exemplo `Aposentadoria` ou `Viagem`.
- Ao criar uma carteira, ela começa sem ativos, operações, proventos, posições, lotes B3 ou conexões bancárias Pluggy. Os tokens de API já cadastrados pelo mesmo usuário são reutilizados automaticamente; isso não compartilha os `itemId` nem os dados bancários de outra carteira.
- Cada carteira tem um banco de ativos e um cache de dashboard próprios. As credenciais de APIs de mercado ficam em um cofre compartilhado por todas as carteiras do mesmo usuário, mas isolado dos demais usuários. Os registros `pluggy_items`, contas, posições e transações ficam no banco financeiro de cada carteira.
- Na inicialização, o servidor percorre as carteiras registradas e aplica migrações de schema de forma idempotente em cada par de bancos; carteiras interrompidas durante a criação podem ser recuperadas com bancos vazios, sem copiar dados de outra conta.
- Ao alternar a carteira no seletor ao lado do logotipo, toda a interface passa a consultar a carteira selecionada. A seleção é lembrada no próximo login.
- A carteira Padrão não pode ser excluída. Carteiras adicionais podem ser removidas individualmente pelo seletor de carteiras, mediante confirmação do PIN atual. A operação remove os bancos financeiros e o cache exclusivos da carteira, mas preserva o cofre de credenciais de APIs compartilhado pelo usuário e as outras carteiras.

### Regras de autenticação

- Username: 3 a 24 caracteres; letras sem acento, números, ponto, hífen e sublinhado. A comparação não diferencia maiúsculas/minúsculas.
- PIN: 6 a 12 números.
- O hash do PIN usa PBKDF2-HMAC-SHA256 com salt aleatório.
- Após cinco tentativas incorretas recentes para a combinação de endereço IP e usuário, essa combinação fica temporariamente bloqueada por cinco minutos.
- Há também um limite global por endereço IP: vinte falhas em uma janela de quinze minutos bloqueiam novas tentativas por cinco minutos, mesmo que o visitante altere o nome de usuário entre as tentativas.
- As mesmas proteções persistentes são aplicadas às confirmações de PIN usadas para criar usuários e alterar username ou PIN.
- A criação de usuários adicionais tem limite de cinco tentativas por endereço IP a cada hora e exige sessão do administrador mais confirmação do PIN atual.
- O histórico técnico de tentativas é limpo após 24 horas; os bloqueios ainda dentro da janela permanecem ativos.
- A alteração do PIN exige PIN atual, novo PIN e confirmação do novo PIN; a confirmação é validada também no servidor.
- O acesso exige sempre **nome de usuário + PIN**.
- A sessão expira após **30 minutos sem atividade**.
- Ao reiniciar o Docker/processo da aplicação, as sessões anteriores são invalidadas e será necessário entrar novamente.
- Alterar username ou PIN incrementa a versão de autenticação e invalida outras sessões da mesma conta.
- A chave de assinatura de sessão é persistida em `/data/.lonely-wallet-session.key`.

O usuário e PIN não substituem VPN, HTTPS, controle de acesso do proxy, firewall ou proteção do próprio host. Para acesso remoto, use HTTPS válido ou VPN; não exponha a porta HTTP diretamente à internet.

## Guia de uso

### 1. Resumo

A página **Resumo** apresenta a visão consolidada da carteira:

- indicadores gerais de patrimônio e desempenho;
- gráfico de evolução do patrimônio;
- composição atual por classe de ativo;
- grupos de posições e seus detalhes;
- atalhos para adicionar um lançamento.

Os filtros de período e classe ajudam a analisar recortes diferentes da carteira. Valores dependem da qualidade e disponibilidade das cotações, do histórico e dos dados importados. Uma posição sem histórico ou sem cotação disponível pode aparecer com cobertura parcial ou sem cálculo de algum indicador.

### 2. Proventos

A página **Proventos** reúne dividendos, juros sobre capital próprio (JCP), rendimentos e outros eventos elegíveis.

Principais áreas:

- **Resumo:** médias, totais e distribuição dos proventos, conforme o período exibido.
- **Evolução de Proventos:** visualização mensal ou anual com filtros por período, tipo de ativo e ticker.
- **Histórico mensal:** consolidação dos valores por mês e ano.
- **Meus proventos:** lista de eventos com tipo, status, data-com, data de pagamento, quantidade e valores.
- **Distribuição:** detalhamento por ativo ou classe.
- **Atualização automática:** eventos de proventos são verificados e persistidos em segundo plano pelo servidor, sem botão manual. A sincronização respeita o cache, os limites e os intervalos dos provedores.

#### Como interpretar os status

- **Recebido:** exige confirmação por movimentação de investimento Pluggy importada e conciliada com o evento.
- **A receber:** evento anunciado para hoje ou uma data futura, ainda sem confirmação de recebimento.
- **Vencido sem confirmação:** não continua sendo somado como previsão de recebimento depois da data esperada. O dado bruto pode permanecer no banco para histórico e auditoria.

Eventos futuros são estimativas. A quantidade usada no cálculo considera os dados de posição disponíveis para a data-com; confirme os valores finais nos comunicados da empresa/fundo, na corretora ou na B3.

**Renda Fixa e Tesouro Direto não são classes exibidas na página Proventos.** A existência de juros ou rendimento contratual de um título não significa que ele seja um provento de renda variável nesta tela.

### 3. Patrimônio

A página **Patrimônio** mostra:

- evolução histórica do patrimônio;
- filtros por período e classe;
- distribuição atual do valor por classe;
- composição detalhada da carteira.

Renda fixa possui tratamento próprio. A **Variação** é calculada sobre o saldo bruto atualizado pelo tipo de título, indexador, taxa e período, sem IOF, IR ou outros descontos. A **Rentabilidade** usa o saldo líquido estimado após IOF, IR e os outros descontos de resgate informados no lançamento, sempre em relação ao valor investido (incluindo os custos de aquisição registrados). Quando os dados tributários não permitem uma estimativa confiável, a rentabilidade aparece como indisponível; o percentual bruto não é reaproveitado. Penalidades, deságios ou taxas de resgate que não tenham sido informados não são presumidos nem inventados.

### 4. Lançamentos

A página **Lançamentos** concentra as operações registradas:

- compras e vendas;
- quantidade, preço unitário e custos;
- data da operação;
- operações executadas e operações agendadas;
- consolidação de aportes por período e classe;
- exportação dos lançamentos;
- gerenciamento e edição de operações.

Para criar uma operação, use **Adicionar lançamento**, selecione compra ou venda, classe, ativo, data, quantidade, preço e custos opcionais. Para renda fixa, o formulário apresenta informações específicas, como emissor, título, indexador, taxa, forma de remuneração, vencimento e liquidez. Também permite informar outros descontos conhecidos no resgate; esse campo deve ser preenchido somente quando houver um valor contratual ou estimado confiável.

#### Datas e execução

- Operações históricas são mantidas na data informada.
- Operações de renda fixa não dependem do calendário de pregão da B3.
- Operações de renda variável podem ser ajustadas ao próximo pregão conforme data, horário e calendário de feriados; operações futuras podem ficar agendadas.
- Uma venda que deixaria a posição negativa é rejeitada pela validação da aplicação.

Confira quantidade, preço, custos e data antes de salvar. Uma operação incorreta pode alterar posição, custo de aquisição, rentabilidade e projeções.

### 5. Importação da B3

A importação usa uma planilha de movimentações `.xlsx` exportada pelo próprio investidor na B3. Não é uma conexão autenticada automática à conta B3.

#### Procedimento

1. Acesse **Lançamentos**.
2. Clique em **Importar tabela da B3**.
3. Selecione a planilha Excel `.xlsx` exportada pela B3.
4. Clique em **Analisar planilha**.
5. Confira a prévia, a quantidade de novos registros e as duplicidades identificadas.
6. Confirme a importação somente depois de revisar os dados.
7. Consulte o resultado em Lançamentos e no histórico de proventos.

#### Estrutura esperada

A planilha deve conter cabeçalhos equivalentes a:

- `Entrada/Saída`
- `Data`
- `Movimentação`
- `Produto`
- `Quantidade`
- `Preço unitário`
- `Valor da operação`

A importação reconhece movimentações de compra/venda e eventos de rendimento, dividendos e JCP suportados pelo parser atual. Renda fixa não é importada por esse fluxo; cadastre títulos de renda fixa manualmente.

#### Limites e proteção

- Extensão aceita: `.xlsx`.
- Tamanho máximo do upload: 16 MB.
- Limite do parser: 200.000 linhas de dados e 64 colunas.
- Arquivos com macros não são aceitos.
- O conteúdo do XLSX é validado antes de ser processado.
- Duplicidades são verificadas por identificadores do arquivo e critérios semânticos.

O botão **Editar importações da B3** permite consultar lotes e excluir lotes recentes quando há vínculo seguro com os registros criados por eles. Importações legadas sem vínculo individual suficiente podem aparecer sem opção de exclusão. Isso evita apagar lançamentos manuais ou registros de outras importações por engano.

### 6. Distribuição da carteira

Na página **Distribuição**, defina o percentual ideal para cada classe. O aplicativo compara a composição atual com os percentuais-alvo e apresenta diferenças de alocação.

- Os percentuais-alvo são preferências de organização, não recomendações automáticas.
- A soma dos percentuais-alvo é tratada pela própria interface.
- Salve as alterações para persistir a alocação planejada.
- Alterar percentuais-alvo não compra, vende ou movimenta ativos.

### 7. Rankings e mercado

A página **Rankings** reúne quatro abas, nesta ordem: **Rankings**, **Commodities**, **Moedas** e **Índices**. As três últimas mantêm seus painéis de consulta de mercado e seus controles de ordenação dentro da mesma página.

Os filtros e seletores **Ordenar por** utilizam o mesmo padrão visual do projeto nos temas claro e escuro. As opções disponíveis continuam vinculadas aos dados e à fonte de cada painel.

### 8. Configurações e APIs

O botão de engrenagem no cabeçalho abre a página **Configurações**. A primeira seção é **Integrações e APIs**, que contém a Pluggy e os provedores de mercado/indicadores. Os controles da conta, PIN e gerenciamento de usuários aparecem abaixo, conforme as permissões do usuário.

O painel visual de **Consumo das APIs** permanece removido para simplificar a interface. O backend continua mantendo cache, intervalos, pausas e mecanismos de controle de requisições. A remoção do painel não desativa os provedores.

Para provedores que exigem credencial:

1. Crie/acessar a conta diretamente no serviço.
2. Obtenha a chave/token de API correspondente.
3. Cole a credencial no cartão do provedor.
4. Salve e, quando disponível, use **Testar conexão**.
5. Consulte a mensagem do próprio cartão para saber se a credencial foi aceita.

Não informe senha da corretora, senha bancária, código de autenticação ou código temporário nesta página. A Pluggy utiliza Client ID e Client Secret de API, não a senha do banco.

### 9. Segurança

Na página **Configurações**, abaixo da seção Integrações e APIs, ficam os controles de segurança e conta. Nessa área é possível:

- consultar o username da conta atual;
- Master pode criar Usuários comuns e Admins; Admin pode criar somente Usuários comuns;
- Master pode listar, renomear, redefinir PIN, promover/rebaixar e excluir contas não-Master;
- Admin pode listar, redefinir PIN e excluir somente Usuários comuns; não pode renomear outras contas nem gerenciar Admins ou o Master;
- alterar o próprio username (Master e Admin) e o próprio PIN;
- excluir a própria conta, respeitando o fluxo especial de transferência do Master;
- verificar que o PIN é obrigatório.

O botão de engrenagem para **Configurações** fica imediatamente à esquerda de **Sair** no cabeçalho desktop. No menu de ações mobile, Configurações aparece ao lado de Favoritos. O botão **Sair** permanece disponível no próprio menu para permitir o bloqueio imediato da sessão.

O bloqueio automático é aplicado após 30 minutos sem atividade. O PIN é sempre obrigatório.

## Configuração da Pluggy

A Pluggy é a integração Open Finance principal do Lonely Wallet. O fluxo atual utiliza credenciais de aplicação e o `itemId` de cada conexão MeuPluggy.

### Etapas de configuração

1. Crie/acesse sua conta no [Dashboard da Pluggy](https://dashboard.pluggy.ai/).
2. Obtenha o **Client ID** e o **Client Secret** da aplicação Pluggy.
3. Em **Configurações → Integrações e APIs**, abra o cartão Pluggy.
4. Informe Client ID e Client Secret e clique em **Salvar credenciais**.
5. Abra o [MeuPluggy](https://meu.pluggy.ai/) e conecte a instituição financeira seguindo o fluxo disponibilizado pela Pluggy.
6. No Dashboard/área de conexões, copie o `itemId` correspondente à conexão criada.
7. Volte ao Lonely Wallet, informe um nome para a conexão e cole o `itemId`. O cadastro apenas salva o identificador, sem consultar ou importar dados.
8. Em **Gerenciar API**, clique em **Ativar** para começar a primeira importação. Enquanto a conexão estiver desativada, o servidor guarda somente o `itemId` e não consulta a Pluggy.
9. Abra **Gerenciar API** para consultar as conexões cadastradas, seu status, a quantidade de investimentos e movimentações e a data da última sincronização.

A disponibilidade de contas, posições, movimentações e histórico depende da instituição, do conector, das permissões concedidas, do produto Open Finance e do conteúdo efetivamente retornado pela Pluggy.

### Verificação automática local

O Lonely Wallet executa a verificação da Pluggy dentro do próprio container Docker no ZimaOS. Não utiliza webhook, URL pública, domínio, Cloudflare Tunnel ou conexão de entrada.

- O primeiro ciclo é iniciado quando o servidor sobe.
- Cada Item ativo é consultado novamente quando sua última sincronização bem-sucedida completa uma hora.
- A verificação continua no servidor mesmo com o navegador fechado ou o usuário desconectado.
- Uma conexão só começa a importar depois de ser ativada em **Gerenciar API**. Conexões desativadas não recebem novas consultas e, antes da primeira ativação, mantêm apenas o `itemId`.
- As conexões Pluggy são verificadas automaticamente a cada 1 hora, mesmo com o navegador fechado, mas somente as que estiverem ativadas recebem consultas e importações.
- O worker percorre todas as carteiras cadastradas e suas conexões Pluggy ativas, respeitando a separação de dados por usuário/carteira.
- As chamadas externas são iniciadas pelo ZimaOS via HTTPS e respeitam o controle de intervalo, cooldown e cabeçalho `Retry-After` da Pluggy.

### Importação e proteção contra duplicidades

A cada verificação, o servidor consulta os investimentos e as movimentações de investimento disponibilizados pela Pluggy. Compras, vendas e proventos elegíveis passam pelo importador já existente. O identificador externo da transação é a chave de deduplicação; movimentações já importadas ou conciliadas não geram um segundo lançamento. Atualizações de movimentações existentes continuam sendo reconciliadas pelo mesmo fluxo.

### Limpar dados importados sem apagar dados manuais

O botão **Limpar dados importados** remove somente os dados efetivamente criados/importados pela conexão Pluggy selecionada. **Ativos cadastrados manualmente e lançamentos digitados manualmente não são apagados por essa ação**, inclusive quando um lançamento manual foi conciliado com a Pluggy. A limpeza preserva os registros manuais e desfaz apenas os vínculos da integração. Para excluir um lançamento manual, use exclusivamente o botão **Excluir** na página **Lançamentos**.

**Limite de disponibilidade:** a consulta local não força o banco a enviar dados novos à Pluggy. O Lonely Wallet importa uma movimentação depois que a instituição financeira e a Pluggy a disponibilizam. O tempo de atualização depende da instituição, do conector e do produto Open Finance. Consulte o status e a última atualização do Item no MeuPluggy/Dashboard da Pluggy.

### 7. Proventos não aparecem ou não são marcados como recebidos

- Confirme se o ativo está em posição elegível e se a fonte de mercado publicou o evento.
- Verifique data-com, data de pagamento, ticker e valor.
- Para aparecer como **Recebido**, é necessária movimentação de investimento Pluggy elegível e conciliada. A data de pagamento passada ou o status de uma fonte de calendário não substituem essa confirmação.
- Eventos vencidos sem confirmação são removidos da projeção, mas podem continuar preservados no banco.
- Consulte comunicados do emissor e extrato da corretora para confirmar o crédito real.

### 8. Renda fixa sem saldo calculado

Confira se o lançamento possui emissor, tipo de título, indexador, taxa/percentual, forma de remuneração e vencimento quando aplicáveis. A ausência de dados contratuais ou de uma série histórica compatível pode impedir o cálculo. Não invente indexador ou taxa para preencher um campo obrigatório.

### 9. Importação B3 recusada

- Use a planilha `.xlsx` exportada pela B3.
- Confira os cabeçalhos e se a planilha ativa contém as colunas exigidas.
- Remova macros e salve novamente como `.xlsx`.
- Confira o limite de 16 MB, 200.000 linhas e 64 colunas.
- Analise a prévia antes de confirmar.

### 10. Credenciais deixaram de funcionar depois de restaurar um backup

A causa possível é incompatibilidade entre um ou mais cofres `tokens.db` e `.api-credentials.key`. Restaure o diretório de dados completo do mesmo backup ou recadastre as credenciais no cofre do usuário correspondente. Não gere manualmente uma nova chave com bancos antigos e espere que os segredos sejam decifrados.

### 11. Uma carteira está vazia ou não mostra conexões Pluggy

Confira o username no menu ao lado do logotipo e o nome da carteira selecionada. Os ativos e os bancos conectados via Pluggy são exclusivos de cada carteira. Uma carteira recém-criada começa sem operações, ativos ou conexões bancárias; é necessário cadastrar/importar dados e adicionar seus próprios `itemId` do MeuPluggy. Os tokens de API são reaproveitados automaticamente entre carteiras do mesmo usuário, mas os `itemId`, contas e movimentações Pluggy não são copiados.

### 12. Outro usuário não enxerga os dados da carteira

Isso é o comportamento esperado. Cada usuário acessa apenas suas próprias carteiras. O administrador pode criar contas adicionais em **Configurações → Adicionar usuário**; entregue à pessoa o username e o PIN inicial que foram cadastrados. Não compartilhe o mesmo login quando a intenção for manter dados separados.

## API HTTP interna

O frontend utiliza endpoints HTTP do próprio Flask. Os endpoints abaixo são referências internas do projeto, não uma promessa de API pública estável para integrações de terceiros.

| Endpoint | Métodos | Finalidade |
|---|---|---|
| `/api/health` | GET | Estado da aplicação, bancos, versão e motor de gráficos. |
| `/api/auth/status` | GET | Estado da autenticação, usuário atual, papel e carteira selecionada. |
| `/api/auth/setup` | POST | Criar a primeira conta (username + PIN) e associar a carteira legada. |
| `/api/auth/login` | POST | Autenticar por username + PIN. |
| `/api/auth/logout` | POST | Encerrar sessão. |
| `/api/auth/register` | POST | Criar usuário adicional; exige sessão de administrador e confirmação do PIN atual. |
| `/api/auth/change-username` | POST | Alterar username com confirmação do PIN atual. |
| `/api/auth/change-pin` | POST | Alterar PIN da conta atual. |
| `/api/wallets` | GET, POST | Listar ou criar carteiras do usuário atual (máximo de três). |
| `/api/wallets/<wallet_id>/rename` | PUT | Renomear uma carteira pertencente ao usuário autenticado. |
| `/api/wallets/<wallet_id>/select` | POST | Selecionar uma carteira pertencente ao usuário autenticado. |
| `/api/dashboard` | GET | Dados consolidados do dashboard. |
| `/api/carteira` | GET | Posições e indicadores da carteira. |
| `/api/operacoes` | GET, POST | Consultar e cadastrar operações. |
| `/api/operacoes/<id>` | PUT, DELETE | Editar ou excluir operação. |
| `/api/operacoes/exportar` | GET | Exportar lançamentos. |
| `/api/importar-b3` | POST | Analisar/importar planilha B3. |
| `/api/importar-b3/lotes` | GET | Listar lotes de importação. |
| `/api/importar-b3/lotes/<lote_id>` | DELETE | Excluir lote com vínculo seguro. |
| `/api/proventos` | GET | Consultar o histórico de proventos registrado por importações e integrações. |
| `/api/proventos/sincronizar` | POST | Solicitar atualização de eventos de proventos. |
| `/api/proventos/sincronizar/status` | GET | Consultar status da sincronização em segundo plano. |
| `/api/pluggy/state` | GET | Consultar conexões e dados Pluggy. |
| `/api/pluggy/items` | POST | Cadastrar `itemId`. |
| `/api/pluggy/sync` | POST | Endpoint técnico de sincronização; a interface utiliza o agendador local automático. |
| `/api/integracoes` | GET | Listar provedores e estado das credenciais. |
| `/api/integracoes/<provider>` | POST, DELETE | Salvar ou remover credencial de provedor. |
| `/api/integracoes/<provider>/test` | POST | Testar credencial/conexão quando implementado. |
| `/api/distribuicao` | GET, PUT | Consultar/salvar alocação-alvo. |
| `/api/benchmarks` | GET | Dados de comparação com indicadores. |
| `/api/performance-history` | GET | Consultar processamento do histórico de rentabilidade. |
| `/api/ativos/busca` | GET | Buscar ativos. |

Todos os endpoints de dados exigem sessão autenticada por username + PIN, exceto login/setup, arquivos estáticos e healthcheck. O registro de usuários exige sessão do administrador e confirmação do PIN. Os endpoints de carteira verificam a propriedade do `wallet_id` no servidor; alterar IDs manualmente não permite consultar a carteira de outra pessoa. Requisições de escrita também passam pela verificação de origem implementada pelo backend.

Para obter o contrato exato de parâmetros e respostas, consulte as funções de rota em `app/main.py` e o frontend em `app/templates/index.html`. Não exponha esses endpoints diretamente na internet sem VPN/proxy seguro.

## Desenvolvimento e testes

### Estrutura do projeto

```text
.
├── .gitignore                  # Segredos, bancos locais e arquivos gerados
├── app/
│   ├── main.py                  # Backend Flask, autenticação, carteiras, cálculos e integrações
│   ├── stock_data.py            # Normalização e validação dos dados de mercado
│   ├── stock_performance.py     # Cálculos puros de rentabilidade dos ativos
│   ├── templates/
│   │   ├── index.html           # Interface principal, seletor de carteiras e Segurança
│   │   └── auth.html            # Login username + PIN e configuração inicial
│   └── static/
│       ├── lonely-wallet-logo.png
│       ├── lonely-wallet-logotype.png
│       ├── lonely-wallet-logotype-light.png
│       ├── lonely-wallet-favicon.png
│       ├── lonely-wallet-favicon-light.png
│       └── vendor/
│           ├── chart-fallback.js
│           └── chartjs-build-status.json
├── scripts/
│   ├── entrypoint.py            # Preparação de permissões e redução de privilégios
│   ├── healthcheck.py           # Verificação de saúde do container
│   ├── backup.py                # Backup consistente dos bancos SQLite
│   └── vendor_chartjs.py        # Download e validação do Chart.js no build
├── tests/                       # Testes Python e JavaScript
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── VERSION
└── README.md
```

- No modo mobile em paisagem, o menu de ações mantém quatro atalhos em uma linha e posiciona “Adicionar lançamento” e “Sair” lado a lado, reduzindo a altura do cabeçalho.

### Tecnologias

- Python 3.12.
- Flask 3.1.3.
- Gunicorn 27.0.1 com worker `gthread`.
- SQLite.
- Requests para serviços HTTP.
- OpenPyXL para leitura/escrita de planilhas.
- `defusedxml` para proteção do processamento XML de arquivos XLSX.
- `cryptography`/Fernet para credenciais criptografadas.
- HTML, CSS e JavaScript no frontend.

As dependências Python estão fixadas em `requirements.txt`.

### Worker de cotações

A atualização de renda variável usa rodízio **somente intradiário** a cada 15 minutos por padrão (`LONELY_WALLET_QUOTE_ROUND_SECONDS=900`, mínimo configurado de 300 segundos). A ordem começa por Yahoo Finance, seguida por BRAPI e HG Brasil quando a credencial estiver ativa. Yahoo é público e não exige token. Bolsai e Dados B3 não entram no rodízio, mesmo quando suas chaves estão configuradas: são fontes de fechamento diário e ficam reservadas ao fallback por ativo quando a B3 está fechada. Durante o pregão, elas nunca são chamadas, mesmo que todas as fontes intradiárias falhem. CoinGecko continua separado para cripto.

**Informações operacionais antes exibidas em Configurações:** o resumo de status apresentava uma janela das **10h às 18h**, ciclos a cada **15 minutos**, a sequência **Yahoo Finance → BRAPI → HG Brasil** e revisita de cada fonte a cada **45 minutos**. O campo **Última fonte executada** é dinâmico: mostra a última fonte registrada pelo estado do worker (por exemplo, BRAPI), não uma fonte fixa.

**Nota de consistência da base `486615a`:** o módulo `app/quote_schedule.py` atualmente define `QUOTE_PROVIDER_SEQUENCE = ("yahoo", "brapi")` e agenda slots de 15 minutos em todos os dias úteis, sem restringir o horário a 10h–18h. Portanto, a janela e a sequência de três fontes descritas no resumo de status não estão integralmente refletidas no agendador efetivo desta base. Esta diferença precisa ser reconciliada no código antes de tratar 10h–18h e HG Brasil como comportamento garantido.

Cada fonte intradiária consulta os ativos sem preço válido naquele ciclo. Se uma rodada retornar zero preços válidos, o worker tenta imediatamente a próxima fonte intradiária, no máximo uma vez por ciclo; as tentativas e os motivos ficam no log e no estado persistido. Antes de BRAPI, a cota mensal segura (reserva de 30%) precisa cobrir todos os ativos restantes elegíveis. Cooldowns 429 persistem em SQLite; uma fonte em cooldown ou dentro da janela mínima é pulada. O preço canônico sempre protege o timestamp de mercado mais recente: resposta antiga, fechamento diário durante pregão ou falha não substituem o cache válido. Cada rodada registra fonte(s), ativos atualizados e preservados nas métricas `quote_cycle_metrics` e `quote_provider_metrics`.

### Preparar dependências offline

Use este procedimento quando o ambiente que executará os testes não tiver acesso ao PyPI, mas um computador Windows com Docker Desktop puder baixar os pacotes. Execute os comandos no **PowerShell**, na raiz do projeto, onde estão `requirements.txt` e `Dockerfile`.

**Pré-requisitos**

- Docker Desktop instalado, aberto e configurado para executar containers Linux.
- Acesso à internet no computador que fará o download.
- Arquivos do projeto extraídos localmente.

> **Compatibilidade:** o Dockerfile desta versão utiliza Python 3.12. Por isso, use `python:3.12-slim` (e não Python 3.13) ao montar o `wheelhouse`. A opção `--platform linux/amd64` prepara wheels para a arquitetura Linux `amd64` usada pelo pacote.

**1. Criar a pasta e baixar as dependências**

O comando baixa os pacotes fixados em `requirements.txt` e todas as dependências indiretas. `--only-binary=:all:` solicita arquivos wheel, evitando depender de compilação de código-fonte no ambiente offline.

```powershell
New-Item -ItemType Directory -Force .\wheelhouse | Out-Null

docker run --rm --platform linux/amd64 `
  -v "${PWD}:/work" `
  -w /work `
  python:3.12-slim `
  sh -lc "python -m pip download --only-binary=:all: -r requirements.txt -d wheelhouse"

if ($LASTEXITCODE -ne 0) {
  throw "Falha ao baixar as dependências. Verifique o Docker Desktop e a conexão com a internet."
}
```

**2. Compactar o `wheelhouse`**

```powershell
Compress-Archive -Path .\wheelhouse\* `
  -DestinationPath .\lonely-wallet-wheelhouse.zip -Force
```

O arquivo `lonely-wallet-wheelhouse.zip` contém os wheels necessários para instalar as dependências sem consultar o PyPI. Transfira esse arquivo para o ambiente Linux `amd64` com Python 3.12 que executará a validação. Ao compartilhar o pacote para suporte, anexe o ZIP gerado à conversa.

**3. Instalar sem acesso à internet no ambiente Linux**

Extraia o arquivo e instale usando somente os wheels locais:

```bash
unzip -o lonely-wallet-wheelhouse.zip -d wheelhouse
python3.12 -m pip install --no-index --find-links=wheelhouse -r requirements.txt
python3.12 -m pip check
```

`pip check` confirma se as dependências instaladas são compatíveis entre si. O `wheelhouse` gerado para Linux `amd64`/Python 3.12 não deve ser usado para instalar dependências nativas do Windows, macOS, outra arquitetura ou outra versão principal do Python.

A pasta `wheelhouse/` e o arquivo `lonely-wallet-wheelhouse.zip` são artefatos temporários; não precisam ser incluídos no pacote de atualização da aplicação nem commitados no repositório.

### Executar localmente para desenvolvimento

Com Python 3.12 disponível:

```bash
python -m venv .venv
source .venv/bin/activate       # Linux/macOS
# .venv\Scripts\activate      # Windows

pip install -r requirements.txt
```

Para iniciar localmente a partir da raiz do projeto:

```bash
ASSETS_DB_PATH=./dev-data/ativos.db \
TOKEN_DB_PATH=./dev-data/tokens.db \
DB_PATH=./dev-data/carteira.db \
DATA_DIR=./dev-data \
TZ=America/Sao_Paulo \
gunicorn -b 127.0.0.1:8080 -w 1 --threads 4 --timeout 1200 app.main:app
```

Crie previamente `dev-data/`. Não use o diretório de dados real de produção para testes. O backend inicia tarefas auxiliares de sincronização e pode modificar os bancos especificados nas variáveis de ambiente.

### Executar testes

Instale primeiro todas as dependências de `requirements.txt` e execute a suíte Python:

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

Os testes JavaScript com execução direta por Node podem ser executados individualmente, por exemplo:

```bash
node tests/test_proventos_chart_filters_runtime.js
node tests/test_proventos_distribution_modal_runtime.js
node tests/test_chart_fallback_runtime.js
```

Para verificar os scripts JavaScript embutidos no template, extraia os blocos `<script>` inline e use `node --check` em cada arquivo temporário. Para verificar Python:

```bash
python -m compileall -q app scripts tests
```

Para verificar o YAML, utilize um validador compatível com Docker Compose ou execute `docker compose config` no diretório do projeto.

## Limitações conhecidas e avisos

- Cotações e eventos dependem de provedores de terceiros, cobertura por ticker, consentimento, plano, limite de requisições e disponibilidade externa.
- A Pluggy não garante que toda instituição disponibilize todos os investimentos ou movimentações.
- A planilha B3 depende do formato exportado e dos cabeçalhos reconhecidos pelo parser da versão.
- O Yahoo Finance é consultado por endpoints não oficiais e pode mudar sem aviso.
- O renderer alternativo de gráficos é simplificado em relação ao Chart.js. Consulte `/api/health` para saber qual motor está ativo.
- Cálculos de renda fixa dependem dos detalhes do título e de séries históricas disponíveis.
- Estimativas de IOF/IR, saldo líquido, rentabilidade e proventos não substituem extratos, informes oficiais ou apuração profissional.
- O sistema possui exatamente três papéis: **Master**, **Admin** e **Usuário comum**. O Master é a primeira conta cadastrada e existe apenas um por instalação. Ninguém pode gerenciar, renomear, redefinir PIN, promover, rebaixar ou excluir a conta Master; somente o próprio Master pode alterar seu username/PIN ou apagar a própria conta. Se houver outras contas, a mais antiga restante é promovida a Master e precisa entrar novamente; se ele for o último usuário, a instalação é reiniciada.
- **Master:** pode criar usuários comuns e Admins; listar, renomear, redefinir PIN, excluir e alterar o papel de qualquer conta não-Master. Pode promover Usuários comuns a Admin e rebaixar Admins a Usuários comuns. Não pode criar outro Master. Sua própria conta não pode ser gerenciada por nenhuma outra conta.
- **Admin:** pode criar somente Usuários comuns, redefinir PIN e excluir somente Usuários comuns. A lista de gerenciamento mostra apenas sua própria conta e usuários comuns; não revela nomes de outros Admins nem do Master. Não pode renomear outras contas, redefinir PIN de Admin, promover/rebaixar ou gerenciar outros Admins.
- **Usuário comum:** pode redefinir o próprio PIN, usar suas carteiras e apagar a própria conta. Não pode alterar seu username, listar, criar ou gerenciar outras contas.
- O papel escolhido na criação é aplicado pelo servidor. Somente o Master pode alterar o papel de uma conta existente. A seleção de papel na edição aparece exclusivamente para o Master; endpoints recusam tentativas fora da hierarquia mesmo se a interface for manipulada.
- A rotina interna de criação também exige o identificador e a versão da sessão do Master/Admin responsável; chamadas sem contexto autenticado, com sessão revogada ou com versão desatualizada são recusadas. Erros de autorização retornam HTTP 403; o limite de frequência de cadastro permanece HTTP 429.
- Admin pode excluir usuários comuns e sua própria conta; Master pode excluir usuários comuns e Admins, além de sua própria conta. Usuários comuns também podem apagar a própria conta. A exclusão de uma conta remove seus bancos financeiros, cofre de tokens, carteiras e caches, sem afetar os demais usuários. Quando o Master sai com outras contas restantes, a mais antiga é promovida a Master e precisa entrar novamente; quando ele é o último usuário, a instalação local é reiniciada. Backups antigos que contenham os dados excluídos permanecem preservados.
- Não existe recuperação automática de username/PIN. A carteira Padrão não pode ser excluída; carteiras adicionais podem ser excluídas individualmente mediante confirmação do PIN. Proteja o backup de `users.db` e das chaves de criptografia.
- O primeiro usuário após a migração recebe acesso aos dados existentes; usuários novos começam com uma carteira vazia e precisam cadastrar suas próprias conexões.
- O projeto-fonte do servidor não inclui um APK Android. O cliente Android é um projeto separado/em desenvolvimento.

## Privacidade e segurança operacional

1. Mantenha o ZimaOS e o Docker atualizados.
2. Restrinja a porta do aplicativo à rede local confiável.
3. Para uso fora de casa, prefira VPN privada (por exemplo, WireGuard/Tailscale) ou proxy reverso com HTTPS válido e controle de acesso adicional.
4. Não encaminhe diretamente a porta `8085` do roteador para a internet.
5. Ative o PIN e escolha um código que não seja reutilizado em outros serviços.
6. Proteja backups, principalmente quando incluírem `.api-credentials.key` e `.lonely-wallet-session.key`.
7. Não envie logs, bancos, tokens ou chaves a terceiros sem remover informações sensíveis.
8. Não compartilhe `Client Secret`, tokens de API, `itemId` ou arquivos de credenciais.
9. Antes de excluir operações, lotes B3 ou dados Pluggy, faça backup e confira o escopo da exclusão.

O volume `/data` contém informações financeiras e segredos. Trate-o como dado sensível.

## Licença

O pacote atual não inclui um arquivo `LICENSE`. Portanto, a licença de distribuição e reutilização do projeto ainda precisa ser definida pelo mantenedor antes de uma publicação pública no GitHub ou em uma loja de aplicativos. Não presuma que o código esteja sob MIT, Apache-2.0 ou outra licença sem a inclusão de um arquivo de licença válido.

---

<div align="center">
  <strong>Lonely Wallet</strong><br>
  Controle pessoal de investimentos · Dados persistidos no servidor do usuário
</div>
