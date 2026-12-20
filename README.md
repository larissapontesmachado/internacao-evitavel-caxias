# Internação evitável em Duque de Caxias

Painel de dados abertos que acompanha as **internações por condições sensíveis à atenção primária (ICSAP)** de moradores de Duque de Caxias (RJ), de jan/2023 a out/2026: onde acontecem, quanto custam, o que mudou durante a expansão das Clínicas da Família e o que ainda não melhorou.

Projeto do Hackathon Tech Girls, com tema Saúde Pública.

## O problema

ICSAP são internações que um bom acompanhamento na atenção primária costuma evitar: hipertensão, diabetes, insuficiência cardíaca, infecção urinária, asma. Elas lotam os hospitais e custam caro ao SUS. Caxias tem cerca de 805 mil habitantes, e a cobertura da Saúde da Família no município passou de cerca de 20% para mais de 60% até 2026, segundo a prefeitura. Não havia uma forma simples e pública de ver se isso aparece nos hospitais, nem em quais distritos e bairros.

## Principais resultados

| Achado | Valor |
|---|---|
| Queda das internações evitáveis (jan–jun 2026 × jan–jun 2023) | **−26%** (3.730 → 2.768) |
| Queda de todas as internações, mesmo período | −7% |
| Custo das internações evitáveis para o SUS | R$ 7,5 milhões por ano (2023–2025) |
| Moradores internados fora de Caxias | 25% |
| Internações com o CEP do hospital no lugar do CEP do paciente | **16,3%** |
| Distritos | queda nos 4, de −16% (Imbariê) a −38% (Xerém) |
| Grupos que não caíram | pneumonias e asma (estáveis), pré-natal (+22%) |
| Hipótese "bairro mais vulnerável interna mais" | **não confirmada**: razão 0,98 (IC 95% 0,93–1,02) |
| Custo anual (2023–2025) | **R$ 7,5 mi** pagos pelo SUS, **115 leitos** ocupados o ano todo, 42 mil dias de hospital; R$ 3,7 mi gastos fora de Caxias |
| Mortes no hospital por doença evitável | **~620 por ano**; letalidade de 9,2%, chegando a 26,5% acima de 80 anos |
| Modelo de risco de óbito (regressão logística) | idade e tipo de doença explicam o risco; sexo, distrito e ser internado fora de Caxias não mudam o risco. AUC de 0,81 em 2026 (dados não vistos) |

A queda coincide com a expansão da atenção primária, mas **associação não é causa**.

## Como funciona

```
DATASUS (SIH, CNES) ─┐
IBGE (Censo, CNEFE) ─┼─> Python: leitor .dbc, limpeza ─> DuckDB (modelo estrela) ─> SQL/estatística ─> dados.json ─> site estático (HTML+JS)
Portaria 221/2008 ───┘
```

| Etapa | Script | O que faz |
|---|---|---|
| Leitura | `src/datasus_io.py` | Leitor de `.dbc` do DATASUS em Python puro: um port do descompressor PKWare DCL (*blast*) e um parser DBF. Substitui o PySUS, que não instala no Windows sem compilador C |
| Validação | `src/01_validar_cep_caxias.py` | Teste inicial de viabilidade: preenchimento do CEP e dos campos |
| Ingestão | `src/02_ingestao_sih.py` | 46 arquivos mensais do SIH (RJ, 3,5 mi de internações), em paralelo, filtrando moradores de Caxias |
| Referências | `src/03_referencias.py` | Lista ICSAP (206 códigos CID-10), 41 bairros oficiais (IBGE) e CEP → bairro pelo CNEFE 2022 |
| Hospitais | `src/03b_hospitais.py` | Localiza os hospitais pela coordenada (API CNES) e pelo endereço do CNEFE mais próximo |
| Banco | `src/04_banco.py` | DuckDB em modelo estrela (`fato_internacao`, `dim_bairro`, `dim_cep`, `dim_icsap`, `dim_hospital`) com as regras de qualidade |
| Análises | `src/05_analises.py` | Taxas por distrito e bairro, custo, evasão, doenças |
| Vulnerabilidade | `src/06_vulnerabilidade.py` | Índice por PCA, taxas padronizadas por idade, razão de taxas com IC 95% |
| Tendência | `src/07_tendencia.py` | Comparação 2023–2026 nos mesmos meses |
| Impacto | `src/09_impacto.py` | Custo, dias, leitos e perfil dos internados (média anual 2023–2025) |
| Mapa | `src/10_mapa.py` | Malha de bairros do Censo 2022 (IBGE) lida com pyshp, projetada e simplificada (Douglas-Peucker) em caminhos SVG |
| Óbitos | `src/08_obitos.py` | Regressão logística do óbito hospitalar (IRLS em NumPy), com validação temporal (treino 2023–2025, teste 2026), AUC e calibração |

### Qualidade de dados: o achado técnico central

O SIH traz o CEP de residência em quase 100% das internações, mas o campo não é confiável:

- **CEP do hospital:** um único CEP tinha 16 mil internações, 99% de um só hospital. A regra marca como "CEP do hospital" o CEP igual ao do estabelecimento que internou, ou o CEP com 50 ou mais internações em que 80% ou mais vêm de um único hospital. O resultado foi 16,3% das internações.
- **CEP de rodovia:** CEPs como o da Rodovia Washington Luiz atravessam vários bairros. Quando o bairro mais comum de um CEP tem menos de 50% dos domicílios, o CEP é marcado como ambíguo.
- **CEP genérico** (terminado em 000) e **CEP fora do cadastro do IBGE** também ficam sem bairro.
- **Atraso de envio:** os meses mais recentes chegam incompletos ao SIH. Por isso as comparações usam jan–jun.

O CEP é ligado ao bairro pelo **CNEFE 2022**, o cadastro de endereços do Censo: CEP → setor censitário → bairro oficial → distrito. Não há serviço externo nem casamento por nome.

### Métodos

- **ICSAP:** diagnóstico principal na lista da Portaria SAS/MS nº 221/2008.
- **Taxas:** por 10 mil habitantes por ano, com a população do Censo 2022 e **padronização direta por idade** em 5 faixas (padrão: população de Caxias).
- **Índice de vulnerabilidade:** 1º componente principal de 5 indicadores do Censo 2022 (sem rede de água, esgoto inadequado, lixo não coletado, sem banheiro, analfabetismo 15+). Explica 55% da variância.
- **Comparação:** razão de taxas entre tercis de vulnerabilidade, com IC 95% (aproximação de Poisson), e correlação de Spearman entre bairros.
- **Risco de óbito:** regressão logística com faixa etária, sexo, grupo de doença, urgência, internação fora de Caxias e distrito. É implementada do zero (Newton-Raphson), e o resultado aparece como razões de chance com IC 95%. A validação é fora do tempo: o modelo treina em 2023–2025 e é testado em jan–out/2026, com AUC de 0,81 e 392 óbitos previstos contra 377 observados. O modelo é explicativo, não serve para decisão clínica individual.

## Privacidade (LGPD)

- Os microdados (`dados_brutos/`, `dados/`) **não estão no repositório**, porque CEP, idade e data juntos podem identificar uma pessoa.
- O site publica só **agregados**: grupos com menos de 10 internações são suprimidos.
- Todas as fontes são públicas e oficiais.

## Limitações

- Associação não é causalidade: a queda das ICSAP coincide com a expansão das Clínicas da Família, mas outras mudanças no período também podem ter influído.
- A cobertura de 20% para mais de 60% é informação divulgada pela prefeitura e não foi calculada aqui.
- As taxas por bairro usam os ~80% de casos com bairro identificado e ficam abaixo da real.
- O período da COVID (2020–2022) foi excluído.

## Como reproduzir

Requer Python 3.11 ou mais recente. Nenhum compilador é necessário.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
python -I src/02_ingestao_sih.py      # ~15 min, baixa ~270 MB do DATASUS
# baixe os arquivos do IBGE listados em src/03_referencias.py para dados_brutos/ibge e dados_brutos/cnefe
python -I src/03_referencias.py
python -I src/03b_hospitais.py
python -I src/04_banco.py
python -I src/05_analises.py
python -I src/06_vulnerabilidade.py
python -I src/07_tendencia.py
python -I src/08_obitos.py
python -I src/09_impacto.py
python -I src/10_mapa.py              # completa site/dados.json (precisa da malha RJ_bairros_CD2022 em dados_brutos/malha)
python -m http.server --directory site 8000
```

O site (`site/index.html` + `site/dados.json`) é estático e roda em qualquer hospedagem.

## Fontes

- SIH-SUS, AIH reduzida (RD), e CNES: DATASUS / Ministério da Saúde
- Censo Demográfico 2022, Agregados por bairros e setores, e CNEFE 2022: IBGE
- Portaria SAS/MS nº 221, de 17/04/2008: Lista Brasileira de ICSAP
- API de dados abertos do CNES: apidadosabertos.saude.gov.br
