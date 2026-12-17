# Commerce Discovery Lab — SPEC v1.0

**Autor do projeto:** Joabe Santos  
**Tipo:** projeto open-source de portfólio (Computer Science × Analytics Engineering × Decision Science)  
**Idioma:** documentação pública, código, nomes de tabelas e interface em inglês; esta especificação está em português.  
**Status:** proposta para implementação, não um sistema já construído.

## 1. Visão e objetivo

Construir um laboratório reproduzível de descoberta de produtos: um pequeno e-commerce fictício com busca textual, autocomplete, ranking e recomendações, acompanhado de instrumentação, avaliação offline e uma camada analítica capaz de mostrar a diferença entre estratégias.

A pergunta central é: **como diferentes estruturas de dados e estratégias de ranking afetam a relevância, o custo computacional e a capacidade de apoiar decisões de produto?**

O projeto deve ser uma extensão natural do portfólio de Joabe (Marketplace Event Lakehouse, Subscription Analytics, Neighborhood Evaluator), sem repetir um pipeline genérico. O núcleo demonstrará estruturas de dados implementadas conscientemente, complexidade algorítmica e testes; a camada analítica mostrará o significado dos resultados e a disciplina experimental. O domínio é inspirado em problemas comuns de marketplaces e busca em e-commerce, não em código, dados internos ou design proprietário de qualquer empresa.

### Público
- Recrutadores de Analytics Engineering, Product Analytics, Decision Science e empresas de marketplace.
- Engenheiros que desejam avaliar a qualidade de uma implementação de busca.
- Usuários técnicos interessados em comparar estratégias por relevância e latência.

### Cenários de demonstração
1. Digitar "wireless headphones" e ver sugestões de consulta/produto.
2. Comparar ranking lexical e ranking lexical + sinais comportamentais numa mesma consulta.
3. Abrir um produto e receber itens relacionados com explicação da pontuação.
4. Executar benchmark e avaliação offline reproduzíveis.
5. Explorar métricas de qualidade, desempenho e funil da loja fictícia.

### Não objetivos
- Construir uma loja comercial, checkout real, sistema de pagamentos ou coleta de dados pessoais.
- Replicar um motor comercial, software proprietário ou alegar equivalência industrial.
- Construir LLM, embeddings, sistema distribuído ou arquitetura de streaming na primeira versão.
- Alegar aumento de conversão, receita ou causalidade com dados simulados.
- Adicionar infraestrutura para impressionar sem justificar necessidade.

## 2. Decisões de arquitetura

| Camada | Escolha | Motivação |
|---|---|---|
| Algoritmos | Python 3.11+ | Legibilidade e controle sobre estruturas e invariantes |
| Modelos de contrato | Pydantic | Validação de entradas e saídas |
| API | FastAPI + Uvicorn | Interface entre motor e dashboard |
| Persistência | Parquet + DuckDB | Dados locais, reprodução simples e análise SQL |
| Analytics | SQL/dbt-duckdb (fase posterior) | Métricas com grain explícito e testes |
| UI | Streamlit | Demo interativa e exploração rápida |
| Testes | pytest, hypothesis opcional | Testes unitários, casos-limite e propriedades |
| Qualidade | Ruff, mypy, pre-commit opcional | Lint, formatação, tipagem de fronteiras |
| CI | GitHub Actions | Testes, smoke test e avaliação pequena |
| Empacotamento | pyproject.toml, uv ou pip/venv | Escolher um fluxo principal e versionar lockfile |
| Execução | local; Docker Compose opcional | Sem serviços pagos, credenciais ou cloud obrigatória |

Dependências e versões são propostas, a resolver e fixar ao iniciar a implementação. Não exigir Redis, Elasticsearch, Spark, Kubernetes ou banco separado no MVP. Não usar bibliotecas prontas de busca/recomendação para substituir o núcleo didático; biblioteca padrão é permitida (heapq, collections, math, re, unicodedata). O uso de heapq deve ser explicado; opcionalmente implementar heap manual como extensão testada.

### Fluxo

```mermaid
flowchart LR
    G["Synthetic data generator"] --> P["Parquet snapshots"]
    P --> I["Build indexes & popularity / co-purchase features"]
    I --> S["Search / autocomplete / ranking"]
    I --> R["Recommendations"]
    S --> A["FastAPI"]
    R --> A
    A --> U["Streamlit demo"]
    A --> E["Append-only events"]
    P --> O["Offline evaluation"]
    I --> O
    E --> D["DuckDB analytics"]
    O --> D
    D --> U
```

### Responsabilidades e limites
- **Domain:** dataclasses ou tipos imutáveis, funções de normalização e invariantes.
- **Core engine:** Python puro; não conhece HTTP, SQL ou Streamlit.
- **Repository:** leitura de snapshots; interfaces injetáveis para testes.
- **Service:** orquestra busca, filtros, ranking e recomendações.
- **API:** valida parâmetros, gera IDs de consulta, serializa respostas e instrumenta.
- **Analytics:** dados persistidos, métricas reproduzíveis e documentação de grain.
- **Evaluation:** executa contra versões imutáveis de dados e configurações sem depender da interface.

## 3. Dados e reprodutibilidade

### 3.1 Dataset padrão

Gerar catálogo fictício em inglês com seed explícita. Utilizar vocabulários controlados de categorias, marcas fictícias e atributos; criar consultas ambíguas, erros de digitação controlados e produtos com popularidade variada. Não coletar dados reais. Para trabalho posterior, aceitar dataset público licenciado, com atribuição e tabela de correspondência documentadas; não incluir como dependência do MVP.

| Perfil | Produtos | Usuários sintéticos | Eventos | Uso |
|---|---:|---:|---:|---|
| tiny | 100 | 30 | 1.000 | Testes e CI |
| demo | 10.000 | 5.000 | 150.000 | UI e avaliação |
| stress | 100.000 | 20.000 | 1.000.000 | Benchmark opcional |

Números são parâmetros propostos, não capacidade comprovada. Usar seed 42 e intervalo de datas fixo no perfil padrão. Gerar entidades e IDs estáveis, ordenar saídas determinísticas, escrever manifesto com seed, versão do schema/generator, contagens, timestamps e hash dos arquivos. O dataset deve ser regenerável sem rede.

### 3.2 Contratos de tabelas

Todos os timestamps em UTC. Valores monetários em centavos inteiros (USD fictício). IDs string estáveis. Snapshot catalogado em manifesto; dados experimentais têm proveniência explícita.

| Tabela / grain | Campos principais | Restrições |
|---|---|---|
| products / 1 linha por product_id | product_id, title, description, brand, category, attributes_json, price_cents, in_stock, created_at | PK, preços não negativos, categoria e título não vazios |
| users / 1 usuário fictício | user_id, segment, created_at | PK, sem PII |
| sessions / 1 sessão | session_id, user_id (nullable), started_at, ended_at | PK; fim >= início |
| queries / 1 requisição de busca | query_id, session_id nullable, query_text, normalized_query, requested_at, strategy, filters_json, index_version, latency_ms, result_count | PK; latência e contagem não negativas |
| impressions / 1 produto exibido por consulta e posição | query_id, product_id, rank, score, shown_at | PK (query_id, rank); produto sem repetição na consulta; rank >= 1 |
| events / 1 evento | event_id, timestamp, event_type, session_id, user_id nullable, query_id nullable, product_id nullable, source, order_id nullable, amount_cents nullable | PK; tipos conforme abaixo |
| qrels / 1 julgamento por consulta de avaliação e item | eval_query_id, query_text, product_id, relevance, judgment_source, split | relevância ordinal 0–3; unicidade por query e produto |
| evaluation_runs / 1 execução | run_id, dataset_version, strategy, seed, config_hash, split, created_at, metrics_json | PK |
| benchmark_runs / 1 medição agregada | run_id, operation, dataset_version, size, strategy, repeats, p50_ms, p95_ms, p99_ms, peak_memory_bytes, build_ms, hardware_json | resultados medidos; sem valores inventados |

Tipos de evento: search, impression, click, add_to_cart, purchase, recommendation_impression, recommendation_click. As linhas de impressions são a fonte canônica de exposição de busca; eventos impression, caso emitidos, têm propósito de auditoria e não são somados a essa tabela para métricas. Compra exige order_id; caso contrário, amount_cents deve ser nulo. Uma compra pode conter vários produtos, mas o order_id é o mesmo. Evento de clique deve referenciar a exposição quando aplicável. Gerador impõe ordem temporal dentro da sessão; eventos podem não converter.

### 3.3 Separação e controle de vazamento

- Ordenar por tempo: primeiros 60% da janela para treino, 20% validação, últimos 20% teste.
- Popularidade, coocorrência, features individuais e parâmetros de score são derivados apenas dos dados anteriores à janela avaliada. Ajustar pesos na validação; congelar antes do teste.
- Julgamentos lexicais independentes do ranking em avaliação: definir pares consulta/produto segundo atributos e intenções sintéticos predeterminados. Incluir consultas com nenhum item relevante.
- Para recomendações, testar próximos itens em sessões com histórico e compras posteriores ao corte; candidato já conhecido não deve ser avaliado como se fosse novo. Definir se repetições são permitidas por protocolo e registrar a decisão.
- Não observar o teste para selecionar parâmetros; não gerar relevância a partir da estratégia candidata.
- Documentar cobertura, vieses do gerador, itens sem julgamento, cold start e diferença entre dados sintéticos e comércio real.

## 4. Núcleo de estruturas de dados

Cada componente deve ter docstring, invariantes, testes de entradas vazias/degradas e nota de complexidade com variáveis definidas. Não confundir custo médio com pior caso. As classes abaixo são contratos mínimos, nomes podem mudar mediante ADR.

| Estrutura | Contrato | Invariantes / complexidade esperada |
|---|---|---|
| ProductCatalog (hash map) | get(product_id), add(product), remove(id) | chaves únicas; lookup médio O(1), pior caso possível O(n) |
| Tokenizer | normalize(text), tokenize(text) | determinístico, casefold Unicode, normalizar acentos conforme configuração, separar pontuação; O(L) esperado |
| InvertedIndex | build(products), postings(token), candidates(tokens) | mapa token → postings de product_id e term frequency; sem duplicatas; construção O(T) média em hash map; recuperação depende da soma dos postings acessados |
| Trie | insert(term, weight), suggest(prefix, limit) | nós por caractere, terminais e pesos; busca de prefixo O(P); enumerar sugestões custa O(V) nos nós visitados e seleção top-k adicional; desempates estáveis |
| TopKSelector | select(scored_items, k) | heap de tamanho <= k, ordem estável score desc/id asc; O(m log k) para candidatos e O(k log k) para saída ordenada, memória O(k) |
| CooccurrenceGraph | fit(train_sessions), neighbors(item_id, k) | grafo esparso não dirigido, peso >=0, sem self-loop; contagem por sessão ou cesta com deduplicação; O(sum(u_s²)) na geração de pares de uma sessão com u_s itens únicos |
| LRUCache | get(key), put(key, value), invalidate() | capacidade fixa, leitura atualiza recência; mapa + lista duplamente encadeada, O(1) médio; opcional OrderedDict como baseline |
| FilterSet | apply(candidate_ids, selected_filters) | AND entre tipos de filtro e OR dentro de cada tipo; checagem de pertencimento via sets |

T = tokens processados; L = comprimento do texto; n = produtos; P = comprimento do prefixo; V = nós percorridos; m = candidatos; k = limite. Documentar memória por postings, nós de trie e arestas. Limitar sessões/cestas gigantes na geração de pares e explicitar cap.

Exemplo de normalização: "Wireless, HEADPHONES!" → ["wireless", "headphones"]. Acentos e termos vazios têm política consistente; preservar termos relevantes como números de modelos. Não implementar fuzzy search antes de baseline estável. Extensões: edit distance, n-grams, tries com top-k cache, Bloom filter apenas se houver hipótese e benchmark.

## 5. Busca e ranking

### 5.1 Baselines
- **Naive:** varrer o catálogo e computar correspondência de tokens, sem índice. Usar a mesma semântica de matching da implementação indexada quando benchmarkar aceleração. Não comparar algoritmos com saídas semanticamente distintas como se fossem equivalentes.
- **Lexical:** índice invertido com OR de tokens como padrão e filtros antes do ranking. Ranking por BM25 (documento = título + descrição + atributos concatenados em ordem estável). Valores iniciais k1=1.2, b=0.75, configuráveis. IDF = ln(1 + (N - df + 0.5)/(df + 0.5)); score = soma de IDF * tf*(k1+1)/(tf+k1*(1-b+b*dl/avgdl)). N = documentos, df = frequência de documento, tf = frequência no item, dl = comprimento do item. Corpus vazio ou avgdl=0 retorna vazio, nunca NaN. Documentar token repetido (deduplicar consulta no scoring).
- **Popularidade:** ordenar candidatos lexicalmente elegíveis por frequência histórica de cliques ou compras suavizada, sem transformar exposição em relevância.
- **Hybrid:** combinação lexical + popularidade histórica; opcional personalização.

### 5.2 Contrato de score híbrido

Para o conjunto elegível e features de treino, normalizar cada componente em [0,1] por estratégia fixa (ex.: lexical min-max por consulta; popularidade log1p com máximo congelado no treino). Se todos os valores forem iguais, componente normalizado = 0, registrando o caso. Ausências = 0. Fixar configuração:

```text
hybrid_score = 0.80 * lexical_norm + 0.20 * popularity_norm
personalized_score = 0.65 * lexical_norm + 0.20 * popularity_norm + 0.15 * affinity
```

affinity = proporção histórica de interações do usuário na categoria, com fallback 0 (cold start); recurso opcional na fase 2. Pesos hipotéticos, ajustáveis somente na validação. Sempre retornar breakdown dos componentes e strategy_id. Empates por product_id ascendente. Filtros em estoque, categoria, preço mínimo/máximo são regras duras aplicadas antes da seleção. Consulta vazia retorna popularidade global ou [] conforme política documentada; MVP: [] e sugestão de iniciar busca. Consultas sem candidatos retornam [] com reason=no_matches; não fingir correspondência.

### 5.3 Autocomplete

Indexar termos de catálogo e consultas históricas de treino, com deduplicação. Retornar até 10 sugestões, ordenadas por frequência e ordenação lexical em empate. Prefixo vazio retorna []; limite máximo 20; entradas normalizadas. Exibir sugestões distintas de produtos. Medir cobertura de prefixos e latência, sem assumir melhora de UX.

### 5.4 Recomendações

- Baseline: popularidade por categoria, excluir produto consultado.
- Estratégia: grafo de coocorrência de itens únicos numa cesta/sessão de treino. Peso inicial contagem de cestas em comum; extensão: Jaccard = co_count/(count_i+count_j-co_count), com denominador >0.
- Retornar Top-K vizinhos elegíveis, score, rationale e strategy_id; quando insuficiente, completar com popularidade da categoria sem duplicações; rotular fallback.
- Produto inexistente → 404; produto sem histórico → fallback. Produto indisponível não aparece nas sugestões. Não atribuir popularidade de teste ao grafo.

## 6. API e contratos

API local, JSON, prefixo /v1. Não implementar autenticação no MVP (somente acesso local; se publicar, adicionar limites de uso). Validação de entradas e limites de consulta. Sem IDs pessoais reais.

| Método e rota | Finalidade | Parâmetros / retorno |
|---|---|---|
| GET /health | readiness do índice | status, index_version, dataset_version |
| GET /v1/search | buscar produtos | q (max 200 caracteres), strategy, limit 1..100, category, min/max_price_cents, in_stock, session_id opcional; query_id, strategy, results, latency_ms |
| GET /v1/autocomplete | sugerir termos | prefix (max 100), limit 1..20; suggestions [{term, score}] |
| GET /v1/products/{product_id}/recommendations | recomendar | strategy, limit 1..50, session_id opcional; results e reasons |
| GET /v1/products/{product_id} | detalhes | metadados do produto |
| POST /v1/events | registrar interação sintética de demo | event_id, session_id, query_id, product_id, event_type, timestamp; 201 ou 200 se repetição idêntica; 409 se payload divergente para mesmo ID |
| GET /v1/config | metadados | estratégias disponíveis, versão do índice e dataset |

Exemplo de contrato (valores ilustrativos):

```json
{
  "query_id": "q_001",
  "query": "wireless headphones",
  "strategy": "hybrid_v1",
  "index_version": "catalog-v1",
  "latency_ms": 2.8,
  "total_candidates": 73,
  "results": [
    {
      "product_id": "p_012",
      "title": "Wireless Headphones",
      "price_cents": 5900,
      "rank": 1,
      "score": 0.91,
      "score_breakdown": {"lexical_norm": 0.95, "popularity_norm": 0.75},
      "reason": "lexical_match_plus_popularity"
    }
  ]
}
```

HTTP: 400 para filtros incompatíveis conforme validação de serviço, 422 para payload inválido, 404 item não encontrado, 409 conflito de event_id, 503 índice não inicializado, 500 erros internos sem stack trace exposta. Respostas tipadas. Limitar memória de índices por configuração e rejeitar cargas indevidas. Carregar índice no startup da aplicação. Não reconstruir índice em cada requisição. Cache key inclui query normalizada, filtros canônicos, limite, strategy e index_version (e identidade sintética se houver personalização). Invalidar na troca de versão.

## 7. Instrumentação e camada analítica

Para o MVP, gravar interações em log JSONL append-only por instância, com um writer serializado. Nunca executar escrita concorrente insegura no mesmo arquivo DuckDB; carregar logs em lote, deduplicar por event_id, validar e materializar Parquet/DuckDB. No dashboard, mostrar timestamp do último carregamento e origem demo vs offline. Eventos inválidos vão para relatório de rejeições, sem perder rastreabilidade. Não logar consultas de pessoas reais nem tokens.

### Modelagem SQL

| Modelo | Grain / origem |
|---|---|
| stg_products, stg_sessions, stg_queries, stg_impressions, stg_events | 1 linha por ID ou chave declarada; tipagem e validação |
| dim_product, dim_date | 1 por produto/snapshot e dia |
| fct_search_query | 1 por query_id; estratégia, contagem, latência |
| fct_search_impression | 1 por query_id/rank; item e posição |
| fct_interaction | 1 por event_id válida |
| mart_search_daily | 1 dia × strategy × dataset_version |
| mart_search_funnel | 1 dia × strategy; denominadores de consulta e sessão explicitados |
| mart_offline_quality | 1 run × strategy × split × k |
| mart_benchmark | 1 run × operação × tamanho × strategy |

dbt opcional após versão SQL funcional; testes not_null, unique, relationships e accepted_values. Documentar chaves e cardinalidade em cada modelo. Evitar joins 1:N que multipliquem receita. Atribuição: usar query_id explícito; a sessão com múltiplas estratégias não deve ser atribuída simultaneamente ao braço A/B. Compras sem query_id entram em métricas gerais, não específicas de busca.

### Métricas de produto

| KPI | Fórmula / denominador |
|---|---|
| Zero-result rate | queries com result_count=0 / queries válidas |
| Search engagement rate (query CTR) | queries com >=1 clique atribuível / queries válidas |
| Impression CTR | impressões clicadas pelo menos uma vez / impressões |
| Search add-to-cart rate | queries com >=1 add-to-cart atribuível / queries |
| Search conversion rate | queries com >=1 compra atribuível / queries |
| Revenue per search | soma de amount_cents atribuível sem duplicar linhas de compra / queries / 100 |
| Recommendation CTR | impressões de recomendação clicadas / impressões de recomendação |
| Latency p50/p95/p99 | percentis de latência medida, por estratégia/operação |

Divisor zero = NULL, não zero. Mostrar contagens e janela ao lado da taxa. Marcar revenue e conversão do gerador como **synthetic / not production evidence**. Cliques de visitantes da demo são interações de demonstração; não misturar com experimento simulado ou avaliação offline.

## 8. Avaliação offline e experimentação

### Relevância de busca
Para k=5 e 10 (configurável), por query; agregar média macro e reportar n de consultas, inclusive quantas sem relevância:
- Precision@K = número de relevantes recuperados entre posições 1..K / K (relevante = r>=1; resultados faltantes contam como não relevantes).
- Recall@K = relevantes recuperados / total de relevantes no conjunto de julgamentos.
- DCG@K = soma (2^r_i - 1)/log2(i+1), i de 1 a K.
- NDCG@K = DCG@K / IDCG@K, onde IDCG ordena julgamentos por relevância decrescente.
- MRR@K = média de 1/rank do primeiro relevante (0 se ausente).
- Para Recall e NDCG quando denominador = 0, excluir da respectiva média e reportar cobertura/separadamente as consultas sem relevantes. Julgamentos não conhecidos contam como 0 sob o protocolo sintético; publicar limitação.

Recomendações: HitRate@K, Recall@K, diversidade por categoria e cobertura de catálogo, usando itens futuros como positivos e especificando candidatos. Nunca misturar ranking de busca com recomendação na mesma métrica agregada.

### Benchmark computacional
- Perfil tiny no CI + demo local; stress opcional.
- Comparar naive vs inverted index com mesma semântica, full sort vs Top-K heap, autocomplete trie vs varredura de termos e cache ligado/desligado.
- Fixar seed, consultas, filtros, K, versões; aquecer e medir cold/warm separadamente; no mínimo 100 queries por série demo, múltiplas repetições; perf_counter_ns e estimativa de memória (tracemalloc, com execução de tempo separada para não contaminar latência). Registrar CPU, RAM, OS, Python, dataset/index version, commit se disponível. Não prometer p95 absoluto universal.
- Reportar custo de construção do índice, p50/p95/p99, pico de memória e distribuição por caso. Comparar equivalência de resultados na linha de base. Falha de equivalência bloqueia afirmações de speedup. Sem metas temporais frágeis em CI; usar invariantes e registrar tempos.
- Benchmark não é teste de qualidade de ranking: exibir resultados distintos.

### A/B testing (fase 2, simulação somente)
Design: comparar lexical (controle) com híbrido (tratamento), atribuição determinística por hash(user_id, experiment_id, salt) 50/50, estável por usuário, nunca por consulta; excluir usuários sem identificador segundo política predefinida. Simulador com propensão conhecida e ruído, sem usar a própria fórmula de ranking como única definição de verdade. Registrar assignment, event exposure e resultados. Analisar na unidade de randomização.

- Métrica primária: proporção de usuários atribuídos com compra na janela (intention-to-treat). Secundárias: cliques, zero-result; guardrails: latência e abandono simulado.
- Reportar grupos, baseline, diferença absoluta, lift relativo (NULL se baseline zero), IC 95% apropriado para proporções; demonstrar cálculo de tamanho amostral a partir de baseline e MDE definidos antes; verificar sample ratio mismatch (SRM) e integridade de exposição.
- Separar análise planejada de exploração pós-hoc; não parar ao primeiro p<0.05. Rotular resultados sintéticos; não são prova de lift real nem de causalidade em produção.
- Não usar teste como mecanismo de tuning e depois anunciar o mesmo desempenho como validação independente.

## 9. UX mínima

Streamlit com navegação clara, desktop/mobile razoável e sem dependência de API externa. UI própria, inspirada em problemas genéricos de comércio, não cópia de Constructor ou outra empresa. Mostrar apenas texto útil.

1. **Search Playground:** campo busca, autocomplete, estratégia, filtros, ranking de produtos, score e justificativa; opção comparar baseline/híbrido lado a lado sem misturar os eventos.
2. **Product & Recommendations:** detalhes e Top-K vizinhos; explicação de coocorrência/fallback.
3. **Ranking Evaluation:** seletor run/split/k; tabela/plots de relevância, exemplos de acertos/erros, cobertura e casos sem resultado.
4. **Performance Benchmarks:** tamanho dataset, latência, memória e build time comparáveis; mostrar hardware/configuração.
5. **Product Analytics:** funil, CTR, zero-results e conversão simulado; filtros fonte/dia/estratégia; rótulo de simulação visível.

Se dados não existem, mostrar instrução para gerar/rodar, não preencher com números decorativos. Assets fictícios (placeholder neutro ou imagens próprias/licenciadas), sem logos reais. A UI deve permitir concluir o fluxo sem ler código.

## 10. Organização proposta do repositório

```text
commerce-discovery-lab/
  README.md
  SPEC.md
  AGENTS.md
  LICENSE
  pyproject.toml
  uv.lock
  .gitignore
  .github/workflows/ci.yml
  configs/
    tiny.yaml
    demo.yaml
    stress.yaml
    ranking.yaml
  src/commerce_lab/
    domain/
      models.py
      tokenizer.py
    structures/
      catalog.py
      inverted_index.py
      trie.py
      topk.py
      graph.py
      lru.py
    engine/
      search.py
      ranking.py
      recommendations.py
      filters.py
    data/
      generator.py
      repository.py
      manifest.py
      events.py
    evaluation/
      relevance.py
      recommendations.py
      benchmark.py
      experiment.py
    analytics/
      load_events.py
      sql/
    api/
      app.py
      schemas.py
      dependencies.py
    cli.py
  dashboard/
    app.py
    pages/
  analytics/dbt/         # fase 2, se adotado
  tests/
    unit/
    integration/
    contract/
    fixtures/
  docs/
    architecture.md
    data_dictionary.md
    algorithms.md
    evaluation_protocol.md
    decisions/
  data/                  # artefatos locais ignorados, não commitar grandes datasets
  artifacts/             # outputs locais ignorados; amostras pequenas documentadas
```

AGENTS.md deve incluir invariantes, checagem de regressões, comandos, critérios de aceite e proibição de métricas inventadas. Se usar pip, substituir lockfile e instruções por mecanismo equivalente; não manter dois fluxos concorrentes. Licença sugerida MIT, confirmar antes de publicar. README em inglês com diagrama, demo, make/CLI, benchmark reproduzível, limitações e screenshots reais após implementação.

### CLI esperada (contrato proposto; implementar e validar)
```bash
uv sync
uv run commerce-lab generate --profile demo --seed 42
uv run commerce-lab build-index --profile demo
uv run commerce-lab evaluate --profile demo --split test
uv run commerce-lab benchmark --profile demo
uv run commerce-lab analytics-refresh --profile demo
uv run uvicorn commerce_lab.api.app:app --host 127.0.0.1 --port 8000
uv run streamlit run dashboard/app.py
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```
Comandos acima não foram executados: são requisitos de experiência do desenvolvedor. Usar entry point do pyproject, documentação do caminho de dados e configuração compartilhada entre API e CLI. A API e a UI devem apontar para o mesmo snapshot. Adicionar smoke test completo com tiny.

## 11. Plano de execução e critérios de aceite

Milestones devem ser concluídos incrementalmente, com testes verdes e atualização dos documentos. Não desenvolver o dashboard inteiro antes do motor funcional.

### M0 — Scaffold e projeto (1–2 sessões)
- Layout, pyproject, CLI skeleton, CI, pre-commit opcional, README inicial, ADR sobre Python puro/stack.
- Aceite: instalação local documentada, imports e testes simples funcionam, CI executa lint e pytest em tiny, nenhuma dependência de serviços pagos.

### M1 — Dados e retrieval (2–4 sessões)
- Gerador, manifesto, tokenizer, catálogo, índice invertido, busca naive e filtros.
- Aceite: tiny determinístico, integridade referencial, consulta e filtros corretos; retrieval naive/index têm mesmo conjunto de candidatos no protocolo lexical; testes de vazio, acentos e IDs.

### M2 — Ranking, trie e Top-K (2–4 sessões)
- BM25, autocomplete, seleção heap, desempates estáveis, comparação full-sort, cache LRU após funções corretas.
- Aceite: scores finitos, Top-K idêntico ao full sort, prefixos ordenados, resultados estáveis em empates, cache invalidado ao mudar index_version. Testes de k=0 internamente, k>m, scores iguais.

### M3 — Grafo e recomendações (1–3 sessões)
- Grafo esparso, baseline popularidade, fallback e testes de dados de treino.
- Aceite: arestas simétricas, sem self-loop, nenhum item repetido, desconhecido retorna erro coerente, sem leakage de sessões futuras.

### M4 — API e UI básica (2–4 sessões)
- Endpoints tipados, query IDs, instrumentação idempotente, Search Playground e recomendações.
- Aceite: smoke test API com tiny, 404/422/409 cobertos, falha de índice explícita, demo local clicável e eventos registrados.

### M5 — Avaliação e analytics (3–5 sessões)
- Julgamentos sintéticos, métricas offline, benchmark, SQL marts, páginas analíticas.
- Aceite: comparação em fixture manual, invariantes de métricas [0,1] quando aplicável, ausência de vazamento, consultas sem resultado tratadas, latência medida, contagens reconciliadas e artefatos reais. README com resultados obtidos localmente e limitações.

**Fim do MVP:** M0–M5. Meta de escopo: implementação sólida, não quantidade de funcionalidades.

### M6 — Extensões opt-in (pós-MVP)
- dbt-duckdb, experimento simulado, personalização, fuzzy search, observabilidade, Docker, deploy de demo sem dados sensíveis.
- Cada extensão precisa de ADR, hipótese, baseline, medição e teste. Publicar demo somente sob instrução do usuário.

## 12. Estratégia de testes e riscos

### Casos mínimos obrigatórios
- Tokenização vazia, Unicode, pontuação, repetição, normalização determinística.
- Índice: posting inexistente, duplicação de product_id, índice vazio, consistência do candidato em fixture.
- Trie: prefixo inexistente, empates, limite, terminal que também tem filhos.
- Heap: comparar com sorted para listas aleatórias, incluindo empates.
- LRU: atualização de recência, capacidade 1, eviction, invalidação e concorrência controlada no serviço.
- BM25: consulta ausente, corpus vazio, IDF conhecido e resultado esperado em fixture pequena.
- Grafo: sessão repetida, self-loop, simetria e fallback cold start.
- Integração: generate → build → API search → impression/click → refresh → métricas.
- Eventos: idempotência, referências inválidas, dados simulados separados; rejeições observáveis.
- Avaliação: ranks perfeitos e invertidos, K maior que resultados, denominador zero, split sem overlap temporal.
- Benchmark: mesmos inputs e equivalência de saídas para comparação de desempenho.
- SQL: grain, reconciliação de contagens e valor, cardinalidade de joins, timezone.

### Gates de qualidade
- Todos os testes passam; lint/format passam; smoke test reproduzível do zero.
- Meta sugerida >=80% de cobertura de branches no núcleo, medido e não alegado se não alcançado; validar funções críticas independente da cobertura global.
- Sem números de benchmark ou negócio fabricados.
- Documentar limitações de memória e concorrência. Não publicar chaves, PII, artefatos enormes ou arquivos de ambiente.
- Ações que alteram serviços externos, publicam, fazem push ou criam recursos pagos exigem pedido explícito; implementação local e commits locais somente conforme instruções do usuário.

## 13. Narrativa para portfólio

A entrega deve permitir a Joabe explicar em inglês:
- Why was an inverted index preferable to scanning the catalog? When is a scan still reasonable?
- Why use a heap when only the first K results matter?
- How could popularity bias or position bias make offline relevance misleading?
- How did we separate the computation of features from held-out evaluation?
- How did we define CTR and conversion denominators and avoid event duplication?
- What changes would be needed before deploying this system to a high-traffic marketplace?

Nome sugerido do repo: **commerce-discovery-lab**.

Descrição sugerida (após implementação):
> A reproducible e-commerce discovery lab exploring search indexes, top-K ranking, graph-based recommendations, offline evaluation, and product analytics with synthetic data.

Não usar o projeto para alegar experiência profissional inexistente em motores de busca. Apresentar como projeto autoral que evidencia aprendizado e capacidade técnica. Documentar o uso de AI coding assistants de forma honesta e defender o código e decisões em entrevista.

## 14. Prompt inicial para Codex

Copiar esta SPEC para a raiz como SPEC.md e iniciar o Codex com:

```text
Implement Commerce Discovery Lab according to SPEC.md.

Start with Milestone M0 only. Inspect the workspace and existing instructions first.
If the repository is empty, initialize the local project structure, pyproject.toml,
README.md, AGENTS.md, configuration, smoke tests and a minimal CI workflow. Use
Python 3.11+ and choose one reproducible dependency workflow. Keep the core
domain independent from FastAPI, DuckDB and Streamlit.

Before changing files, present a short implementation plan and flag any
technical conflict with the spec. After implementing M0, run the actual tests
and lint, report exact commands/results and list what remains unimplemented.
Do not fabricate benchmarks or business results. Do not implement later
milestones until M0 is verified. Do not push, publish, contact anyone, create
paid resources, or use production/private company data.

For subsequent milestones: read SPEC.md and AGENTS.md, inspect existing tests,
implement the next smallest vertical slice, add tests for invariants, run
regressions, update README/ADR as needed, then report readiness and gaps.
Keep synthetic data clearly labeled throughout.
```

**Definition of Done final:** uma pessoa consegue clonar o repo, instalar dependências, gerar dataset sintético, rodar busca/recomendação, executar avaliação e benchmark, abrir o dashboard e explicar resultados e limitações usando somente a documentação e os artefatos produzidos pelo projeto.
