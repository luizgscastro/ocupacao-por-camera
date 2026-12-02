# Resultados

Câmeras de vigilância já instaladas em galpões industriais (DVR, 1080p, montadas alto e abertas para cobrir a área). Três perguntas foram feitas; uma se sustentou.

## 1. Ocupação e movimento por área — funciona

Pessoas por área, pessoas em posto versus em passagem, e tempo sem movimento, a cada ~2 minutos por câmera. Piloto de dois dias com ~1.500 amostras; depois, relatório diário em operação supervisionada.

O que sustenta o número: as medidas da seção 2 de [METODO.md](METODO.md), zonas desenhadas sobre o quadro de referência e a cobertura por hora reportada ao lado de cada valor.

## 2. Atividade por pessoa — reprovada duas vezes

### Tentativa 1

Classes "trabalhando / não trabalhando / não sei", recortes de quatro câmeras de entrada de área, split por dia.

| | |
|---|---|
| macro-F1 do modelo | **62,2%** |
| piso exigido | 68,1% |
| baseline "só a câmera de origem" | **74,3%** — o fundo da câmera acerta mais que o modelo |
| curva de aprendizado (75% → 100% do treino) | −2,3 pontos: estagnada, mais dado do mesmo tipo não ajuda |
| tamanho mediano do recorte | 80 × 178 px; 34% abaixo de 60 × 120 |
| recorte com +100% de contexto | 70,0% — mas ~59,5% em câmera não vista: era memorização de cenário |

### Tentativa 2

Outro galpão, nove câmeras, classes "soldando / trabalhando / parado / circulando / não sei", critério e limiares congelados antes. 759 rótulos em quatro dias; treino em dois dias (538 úteis), validação no terceiro, holdout no quarto, medido uma única vez.

| | validação | **holdout** |
|---|---|---|
| recortes avaliados | 74 | 248 |
| macro-F1 do modelo | 48,4% | **49,9%** |
| baseline só-câmera | 63,3% | 43,3% |
| exigido (só-câmera + 10) | 73,3% | 53,3% |
| F1 trabalhando (limiar 0,80) | 0,64 | **0,50** |
| F1 parado (limiar 0,70) | 0,60 | **0,51** |
| F1 circulando (limiar 0,70) | 0,21 | **0,49** |
| macro-F1, recorte ≥ 150 px / < 100 px | 61,5% / 40,7% | 56,4% / 47,0% |
| erro em "produtivos por câmera×hora" | 0,86 pessoa | 1,21 pessoa (média real 1,50) |
| câmeras com ≥ 50 exemplos por classe | nenhuma | nenhuma |
| "soldando" | 2 exemplos no treino → sem evidência | idem |

### Leitura

**Um quadro parado de uma pessoa pequena, vista de cima e de longe, não carrega "o que ela está fazendo".** As duas tentativas, com câmeras, classes e galpões diferentes, bateram no mesmo teto. O baseline "só a câmera" mostra o atalho: o modelo aprende o cenário, não a atividade.

O que poderia mudar a resposta — e é projeto novo, não ajuste deste:

- **câmera dedicada, próxima e frontal** ao posto (a única faixa que se aproximou de algo útil foi a de recorte ≥ 150 px);
- **sinal de vídeo** — movimento de mãos e ferramenta ao longo de segundos — em vez de quadro parado;
- **marcador visual** (cor de capacete, colete) se a pergunta for função e não atividade.

## 3. Horas de solda por posto, pelo clarão do arco — reprovada

Detecção de arco por rajada de quadros dentro de um polígono do posto.

| | |
|---|---|
| precisão em 100 detecções conferidas uma a uma | **26%** |
| limiar sobre área, amplitude, matiz e halo | indistinguíveis entre acerto e erro; cortar piorou (25% → 16%) |
| exigir pessoa perto do arco | precisão caiu para 24% e descartou 54% dos acertos |
| fábrica parada | 0 detecções em 24 amostras — não inventa arco no vazio |

O detector acerta que **há** solda na área e erra **onde**: o reflexo cai em parede, piso e peça. E exigir pessoa perto falhou pelo motivo oposto ao esperado — **o clarão do arco apaga o contorno de quem solda**; o soldador é justamente a pessoa que o detector de pessoa menos encontra.

"Houve solda nesta área hoje" é sustentável. "O posto 7 soldou 3h39" não.

## 4. Sobre comprar pronto

A mesma régua vale para produto de mercado: entrada do mesmo DVR (não vídeo de celular), dia e noite, gabarito humano feito antes, critério por câmera e por indicador. Com as câmeras deste tipo, a limitação está na câmera, não no software — uma demonstração sem número de acurácia sobre essas câmeras não responde à pergunta.

## Custo das reprovações

Cada reprovação custou horas ou poucos dias, não semanas: o piloto da tentativa 1 evitou três semanas de coleta, e o gabarito de solda evitou publicar um número errado para a gestão. Esse é o valor de um critério que pode dizer não.
