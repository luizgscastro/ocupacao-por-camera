# Lições de operação

Cada uma custou dado real. O padrão comum: **a falha não dá erro** — o arquivo continua válido, o relatório continua saindo, e o número está errado.

## 1. Senha com `@` quebra a URL e a máscara de log
Credencial sem escape na URL RTSP parece "câmera fora do ar". E máscara de log feita por regex sobre `usuario:senha@host` deixa parte da senha à mostra quando ela própria tem `@`.
**Faça:** escape login e senha (`urllib.parse.quote(x, safe="")`) e nunca escreva a URL em log — escreva o id da câmera.

## 2. Ler e escrever o mesmo arquivo na mesma linha apaga o arquivo
`Import-Csv X | ... | Export-Csv X` (PowerShell) zera X sem erro: a escrita trunca antes da leitura terminar. Coleta de câmera não se refaz.
**Faça:** escreva em arquivo novo e renomeie no fim; faça cópia antes de migrar esquema.

## 3. Anonimização não pode depender do detector
Pixelizar "cada pessoa detectada" herda o recall do detector (~0,8): uma em cada cinco pessoas sai visível, e o script reporta sucesso.
**Faça:** para publicar imagem, borre o quadro inteiro e revele só o que precisa aparecer — ou não publique imagem.

## 4. Promessa de privacidade sem mecanismo vira mentira
Um documento dizia "nada de imagem vai para disco". Um inventário dois meses depois achou 2.853 arquivos com pessoa (~438 MB), o primeiro gravado no dia da promessa.
**Faça:** toda promessa vira código verificável — flag que desliga a gravação por padrão (`--sem-snapshot`), expurgo agendado com prazo, inventário que conta os arquivos.

## 5. Tarefa agendada não religa processo que morreu
O Windows Update reiniciou a máquina no meio da coleta; a tarefa constava como "bem-sucedida" e sete horas se perderam. O agendador garante a *partida*, não a *permanência*.
**Faça:** trava de instância + tarefa que tenta religar a cada N minutos (a trava faz a segunda sair na hora se a primeira estiver viva); monitore a contagem de amostras, não o código de saída.

## 6. Estação não é servidor
Notebook desdocado às 17h deixou o coletor pendurado sem câmera; a máquina dormiu às 23h e perdeu todas as tarefas noturnas; ao acordar, o processo continuou escrevendo o dia seguinte no CSV do dia anterior, e uma suspensão no meio da escrita partiu uma linha.
**Faça:** pedir ao sistema para não suspender enquanto coleta (`SetThreadExecutionState`), um CSV por processo com escrita linha a linha, data da pasta decidida pela amostra, e — para produção — uma máquina que fique ligada.

## 7. Processo lançado pela sessão de um agente/IDE morre com ela
Timeout da ferramenta manda Ctrl+C ao grupo de processos; encerrar a sessão mata a árvore inteira; dois `.cmd` redirecionando para o mesmo log fazem o segundo morrer; `.cmd` salvo em UTF-8 com LF executa linhas de comentário.
**Faça:** coleta longa é iniciada pelo operador ou pelo agendador, nunca de dentro da sessão de uma ferramenta; o coletor ignora SIGINT; `.cmd` em ASCII com CRLF; um log por processo.

## 8. Falta de dado não é ausência de pessoa
"64 minutos sem ninguém na área" era exatamente a lacuna de coleta de 65 minutos. Pausas de almoço "medidas" atravessavam horas sem amostra.
**Faça:** todo vazio, pausa ou parada exige amostras contínuas (intervalo ≤ ciclo × folga) cobrindo o trecho; reporte cobertura ao lado do número; hora sem cobertura sai como "sem dado", nunca como zero.

## 9. Leitura RTSP pode travar por mais de uma hora
Com `timeout` do FFmpeg configurado, uma única leitura bloqueou 5.636 s.
**Faça:** captura em thread daemon com prazo; estourou, abandone a thread, conte quantas foram abandonadas e siga o ciclo.

## 10. Duas instâncias no mesmo CSV não dão erro
As linhas se intercalam, o ciclo medido cai pela metade (72 s em vez de 120 s) e todo minuto do relatório sai errado.
**Faça:** trava por PID verificado (não por data), tomada antes de qualquer import pesado.

## 11. Critério que não reprova não mede
Uma primeira revisão do plano reprovou o próprio plano: o critério de aceite passava com um preditor constante.
**Faça:** sempre compare com o baseline trivial e com o "só a câmera"; escreva o limiar antes; deixe o script recusar o segundo holdout.
