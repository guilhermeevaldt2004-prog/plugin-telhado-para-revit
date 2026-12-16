# Telhado Completo para Revit

Add-in para **Revit 2025 e 2026** que transforma um telhado desenhado por perímetro em um telhado completo, com itens separados:

- **Terças**: o telhado vira vidraça inclinada só com montantes;
- **Telhas**: elemento próprio com as ondas do fabricante (fibrocimento, metálica, termoacústica, cerâmica, concreto), mais cumeeira e espigões;
- **Tesouras**: famílias de madeira (Howe), com as peças cortadas umas nas outras e apoiadas na laje, quando houver;
- **Beiral** (telhado com beiral): o perímetro é desenhado pelo limite do prédio; escolha o tamanho do beiral e as bordas que o recebem (clicando nas bordas laranja, como na calha, ou "Todo o perímetro"). A linha da tesoura vai até o perímetro e a perna, as terças e as telhas passam o tamanho do beiral para fora;
- **Rufos metálicos** (opcional): onde a borda do telhado encosta numa parede mais alta que ele (encosto do telhado de 1 água, oitões junto a platibanda). Cada trecho é um elemento "Rufos metálicos telhas" com a metragem nos parâmetros;
- **Calhas de alumínio** (opcional): retas, seção retangular (15x10 a 50x25 cm). Depois de gerar, as bordas do telhado ficam azuis: clique nas bordas onde vai calha (ficam selecionadas), clique de novo para tirar e termine em Concluir, na barra de opções do Revit; a calha vai da borda do perímetro para dentro, a telha avança por cima dela, a terça da borda passa para depois da calha e a tesoura ganha apoio de madeira se a calha ficar no ar. Para mudar as calhas depois, rode o **Telhado Completo** de novo (manter, editar ou tirar);
- **Tabela "Telhado - Quantitativos"**: telhas (quantidade e área), cumeeira, tesouras por tamanho, terças (quantidade e metros) e rufos (metros), uma linha por item e por telhado, com "-" onde não há valor. Nas quinas, os rufos se encontram e a quina externa recebe chapa de canto.

**Editar depois de pronto:** clique nas telhas (ou em qualquer peça do telhado) e aparece o botão **Editar perímetro do telhado** perto do mouse; ele abre o *Editar contorno*, mude o perímetro e *Concluir*. Telhas, cumeeira, tesouras, rufos e a tabela são refeitos sozinhos, com as opções usadas na primeira vez. Mudar a inclinação ou o deslocamento do telhado também refaz tudo.

Não precisa de pyRevit: o add-in traz o próprio motor Python (IronPython 2.7.12) e roda os scripts da pasta `scripts/`.

## Instalar

1. Baixe o `TelhadoCompleto-x.y.z.zip` em [Releases](../../releases).
2. Extraia o zip e dê dois cliques em `Instalar.bat` (não precisa de administrador).
3. Abra o Revit: aparece a aba **Telhado** com o botão **Telhado Completo**.

Para remover, use `Desinstalar.bat`.

> Se a versão pyRevit do plugin (`Telhado.extension`) também estiver instalada, remova-a ou desative-a no pyRevit para não ter duas abas iguais.

## Usar

1. Desenhe um telhado por perímetro, com as inclinações.
2. Selecione o telhado e clique em **Telhado Completo**.
3. Escolha telha, terças, tesouras, beiral e rufos, e clique em **Gerar**. A tabela de quantitativos abre no final.

Para refazer com outros valores, rode de novo no mesmo telhado: as peças antigas são trocadas. Ctrl+Z desfaz.

## Estrutura

```
scripts/
  Telhado.tab/          botão (script.py + janela .xaml + ícone), mesmo formato do pyRevit
  lib/                  telhado_core (motor), telhado_rufos, telhado_quant (tabela), telhado_auto (atualização automática)
  startup.py            liga a atualização automática ao abrir o Revit
  shim/pyrevit/         substituto mínimo do pyRevit (revit.doc, forms, script)
src/TelhadoCompleto/    add-in C#: cria a aba e executa os scripts no IronPython
install/                manifesto .addin e instaladores
build/package.ps1       compila e monta o zip
Atualizar.bat           copia scripts/ para o add-in instalado (vale no próximo clique)
```

A versão antiga, toda em C#, está no ramo `csharp-antigo`.

## Compilar

Precisa do .NET 8 SDK.

```powershell
.\build\package.ps1 -Version 2.3.0
```

O zip sai em `dist\`. O GitHub Actions faz o mesmo a cada push; uma tag `vX.Y.Z` gera a release.
