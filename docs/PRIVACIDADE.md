# Privacidade

Imagem de câmera com pessoa é dado pessoal (LGPD art. 5º, I; GDPR art. 4º). Em ambiente de trabalho, o tratamento envolve pessoas com pouca margem para recusar — o cuidado tem de ser maior, não menor. Este repositório não é aconselhamento jurídico; o que segue é o que o projeto adotou.

## Desenho

- **Conta, não identifica.** Sem reconhecimento facial, sem rastreamento de pessoa entre amostras, sem vínculo com matrícula, crachá, ponto ou escala.
- **Saída agregada** por área e período. Se um dia houver contagem por grupo pequeno (ex.: por função), suprima a célula com menos de *k* pessoas (k = 3 é um bom começo): "1 soldador no posto 12 das 14h às 15h" identifica alguém sem nome nenhum.
- **Sem imagem em disco em operação.** Rode o coletor com `--sem-snapshot`. Recortes e cenas só existem durante uma rotulagem declarada, com prazo de expurgo.
- **Nada sai da máquina.** Nada de nuvem, serviço de anotação ou envio a fornecedor sem avaliação prévia — enviar frame é transferir dado pessoal.
- **Segredos no `.env`**, fora do git. Nenhuma URL com credencial em log.

## Antes de usar num local de trabalho

1. Avaliação prévia por quem responde por privacidade e compliance na organização, com finalidade, base legal, retenção e descarte por escrito.
2. Aviso claro aos trabalhadores sobre o que é medido e o que não é.
3. Promessas da avaliação implementadas como mecanismo verificável (ver lição 4 em [LICOES.md](LICOES.md)).

## Uso do resultado

A contagem é estimativa de modelo com margem de erro conhecida. **Não use como base única para avaliar desempenho, disciplina, contratação ou desligamento de ninguém.** Qualquer uso sobre pessoas exige revisão humana, e o relatório deve dizer isso de forma visível.
