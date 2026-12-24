# Pintor do Estúdio de Temas

Copie o diretório inteiro, incluindo `dados/`. O pacote importa apenas a biblioteca padrão, NumPy e Pillow. Os caminhos de entrada são relativos ao pacote. Nenhum XML é alterado.

```python
import pintor
from pathlib import Path

cores = pintor.font_colors({})
amostras = pintor.preview({}, ["Inventory", "ItemMallHot.xml"])
arquivos = pintor.render({}, Path("exportacao"), textures=["main.dds"])
```

`render` recebe um diretório de destino, cria os diretórios necessários e substitui os arquivos selecionados. O filtro usa nomes de DDS sem distinguir maiúsculas. Uma lista vazia não grava texturas. Sem filtro, são 51 DDS BGRA32. `preview` recebe nomes dos XMLs com ou sem extensão e retorna RGBA nas chaves solicitadas. Nomes desconhecidos são ignorados. Movimentos e dados fornecidos pelo cliente não são simulados. Para os UVs provisórios das estrelas de OptimizeRecommendedEvents a prévia mostra a primeira estrela fixa. Coordenadas extremas de controles pln_* ficam fora da montagem.

`dados/padrao.json` é Forja. Cada campo inválido de uma receita v2 volta ao valor padrão. `dados/pecas.json` reproduz o mapa do lote 5. `dados/janelas.json` contém os controles visíveis na ordem de desenho, com coordenadas relativas e âncoras de texto para evitar sobreposição de enfeites. Os PNG de `dados/fontes/` preservam o RGBA decodificado das texturas e a máscara inicial do botão novo. Para regenerar esses dados no projeto de origem, use `preparar5.py` sobre a cópia aprovada do lote 4 e a lista de janelas não citadas. O arquivo `pecas-mortas.json` guarda os recortes removidos. Os atlas sem peças continuam na exportação durante o teste no jogo.

A cor de slots em painéis escuros é escurecida se a receita pedir uma cor mais clara que o painel. As cores das receitas permanecem intactas. Faixas de 34 px fecham um número inteiro de ciclos. As abas conservam o alfa original. A moldura junta título e corpo antes de aplicar os cortes. O anel de missão é recomposto por último. As cores de texto ficam em `font_colors`, com chaves `color` e `titleColor`. O pintor não desenha legendas dinâmicas nos DDS.

Para executar os testes a partir do diretório que contém o pacote, use `python -B -m unittest discover -s pintor/testes`. Para conferir uma exportação, use `python -B -m pintor.testes.verifica receitas/forja.json saida5/forja`. O verificador retorna código de saída 1 se encontrar divergência. As provas e os tempos podem ser regenerados separadamente com `provas5.py` e `validar5.py`.

## Lote 5

O módulo `hud` cobre **apenas as três cores** `hp`, `mp` e `exp`. Formatos de retratos, placas e cargas não são aplicados. A prévia simula níveis parciais para mostrar o trilho e o preenchimento. Os DDS contêm as faixas inteiras. Os UVs transparentes compartilhados permanecem transparentes. O fundo da janela contém os trilhos visíveis.

`font_colors(receita)` entrega a cor do botão normal e a do título. Para outros fundos use `font_colors(receita, "painel")`, `font_colors(receita, "botao", "foco")` ou passe a cor de fundo em hexadecimal. As duas chaves de retorno e o JSON de entrada permanecem iguais. O contraste mínimo de 4,5 é calculado sobre o miolo, sem contar contornos e brilhos. Quando nenhum texto serve para os dois extremos de um degradê de botão ou título, o pintor desloca os tons do miolo. Para texto sobre arte, transparência ou uma trama de alto contraste, utilize a cor composta da área do texto.

As peças exclusivas das janelas não citadas ficam fora da pintura. As áreas sem peça conservam o alfa e recebem uma escala de luminosidade da receita somente nos pixels violetas. A máscara dos ícones de UI é local. A missão completa e as estrelas são preservadas. A prévia recorta a faixa de seleção de Diary_QuestLog pelo canto superior sem modificar a faixa usada por outras janelas.
