# Método

Como o projeto foi conduzido, do cadastro de câmera ao veredito do classificador. As regras abaixo foram escritas **antes** de rotular e de medir, para que a medição pudesse reprovar. Esse é o ponto: um critério que só aprova não mede nada.

## 1. Arquitetura em dois estágios

```
quadro RTSP ─► [1] detector de pessoa PRÉ-TREINADO (não se treina)
                    └─► recorte de cada pessoa
                          └─► [2] classificador TREINADO com imagens locais ─► classe
                                └─► [3] pé da pessoa dentro de qual polígono ─► contagem por área/período
```

Por que dois estágios e não um modelo único que detecta e classifica:

- **Rotular caixa custa dez vezes mais que rotular recorte.** Desenhar retângulo em milhares de imagens é semana de trabalho; escolher entre três teclas num recorte é tarde.
- **O estágio 1 já está resolvido.** YOLOv4 (COCO) via OpenCV DNN encontra pessoa razoavelmente bem em câmera de vigilância — recall medido em torno de 0,8 em câmera ampla. Treinar detector do zero exigiria GPU e milhares de caixas.
- **O estágio 3 é geometria, não aprendizado.** "Está no posto ou no corredor" se resolve por polígono, de graça e sem erro de modelo.

Estágio 2 usa um extrator congelado (MobileNetV2 ImageNet, ONNX, rodando no próprio OpenCV) e uma regressão logística por cima. É barato, treina em segundos em CPU e não tem hiperparâmetro para "ajustar até passar".

## 2. Medir ocupação e movimento sem se enganar

| Problema medido | Decisão |
|---|---|
| Link HEVC corrompia ~37% das amostras; `max − min` dos quadros inflava o movimento 4,3x | **mediana das diferenças entre pares consecutivos** — um quadro ruim afeta 2 pares de N−1 |
| Chuvisco de compressão parecia movimento | **abertura morfológica + componentes conexas**; só conta mancha ≥ 0,03% do quadro (o tamanho mínimo de uma pessoa) |
| Decodificador repetindo quadro fazia a área parecer parada | **pares idênticos bit a bit** marcam a amostra como congelada e ela é descartada |
| Relógio do DVR sobreposto à imagem mudava todo segundo | máscara fixa nas faixas de texto (OSD) |
| Burst de 0,5 s: quem solda ou mede parece imóvel | segunda janela de ~10 s com 1 quadro a cada 1,2 s, lida continuamente (dormir e reler devolve quadro da fila) |
| Corredor de passagem inflava a ocupação | **zona morta** zerada antes das manchas e fora da contagem de pessoas |
| Caixa da pessoa atravessa a borda da zona | a zona é decidida pelo **pé** (centro da base da caixa) |
| Zonas sobrepostas davam resposta conforme a ordem do desenho | prioridade fixa: isolamento > posto > zona morta |
| Redesenhar zona tornava números incomparáveis sem ninguém notar | cada linha de saída leva a **versão (data) das zonas** |

## 3. Rotulagem

- **O rótulo é o ativo mais caro do projeto.** Modelo se troca numa tarde; rótulo leva semanas.
- **Critério escrito antes de rotular**, com exemplo de cada classe e dos casos de fronteira. Dois rotuladores sem critério discordam, e o modelo aprende a discordância.
- **Medir concordância** entre dois rotuladores num lote de ~100 recortes antes de escalar. Concordância baixa é problema de critério, não de modelo, e mais dado não resolve.
- **Classe "não sei" obrigatória.** Imagem ambígua vai para fora do treino em vez de virar chute.
- **Procedência em toda linha:** câmera, data, hora, turno, tamanho da caixa. Sem ela não existe split honesto nem auditoria de viés.
- **Função não é atributo visual.** Um soldador esmerilhando parece outro ofício; o projeto trocou "soldador/ajudante" por **atividade** ("soldando", "trabalhando", "parado", "circulando") porque é o que a câmera de fato enxerga. Se a pergunta for função, a solução é um marcador visual estável (cor de capacete), não um modelo.

## 4. Verificação que pode reprovar

1. **Split por câmera e por dia inteiro**, nunca por quadro sorteado. Quadros vizinhos são quase idênticos: um no treino e o vizinho no teste dá métrica excelente e modelo inútil.
2. **Três conjuntos:** treino (aprende), validação (ajusta), **holdout** (mede uma vez, no fim). Mexer no modelo depois de ver o holdout invalida o holdout. O script recusa rodar o holdout duas vezes.
3. **Mínimo de exemplos por classe** no conjunto avaliado (50). Abaixo disso o resultado é **inválido**, não "aprovado com ressalva".
4. **Precision, recall e F1 por classe, e matriz de confusão.** Accuracy e média global são proibidas como critério — escondem a classe minoritária.
5. **Dois baselines no próprio conjunto avaliado:**
   - classe majoritária (o preditor constante);
   - **só a câmera de origem** — prever, para cada recorte, a classe mais comum daquela câmera. Esse é o atalho que um modelo de imagem aprende primeiro (o fundo da cena). O modelo precisa superá-lo por uma folga declarada (10 pontos de macro-F1).
6. **Limiar por classe**, decidido antes (ex.: F1 ≥ 0,80 para "trabalhando", ≥ 0,70 para as outras). Uma classe abaixo → **reprova**. Não existe "passou na média".
7. **Erro da métrica de negócio**, não só da classificação: erro absoluto médio de "pessoas produtivas por câmera e hora", predito contra rotulado. F1 alto com contagem errada é possível, e a contagem é o que vai para o relatório.
8. **Dia e noite separados.** Métrica só de dia não autoriza uso 24 h.
9. **Desempenho por tamanho do recorte** (< 100 px, 100–150 px, ≥ 150 px de altura). É aí que a resposta costuma estar.

O critério mora em `config/criterio-atividade.json` e é congelado antes do primeiro rótulo. `scripts/treinar_atividade.py` aplica todas as regras acima e escreve a evidência em `docs/verificacao/` (só números).

## 5. Verificação do estágio que funciona

Para a contagem por área a forma de verificação é outra: **vídeos de referência com contagem anotada à mão**, comparados com a saída do coletor dentro de uma tolerância declarada, e a cobertura de cada hora (amostras recebidas / esperadas) reportada junto com o número.

## 6. Ambiente

Windows 11, Python 3.14, sem GPU. O ecossistema necessário (OpenCV com DNN, scikit-learn) instala sem privilégio de administrador dentro de um venv. Treinar detector exigiria GPU; o desenho em dois estágios dispensa isso.
