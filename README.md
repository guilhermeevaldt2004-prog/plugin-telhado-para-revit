# Telhado Completo para Revit

Add-in para **Revit 2021 a 2026** que transforma um telhado desenhado por perímetro em um telhado completo, com três itens separados:

- **Terças**: o telhado vira vidraça inclinada só com montantes;
- **Telhas**: elemento próprio com as ondas do fabricante (fibrocimento, metálica, termoacústica, cerâmica, concreto), mais cumeeira e espigões;
- **Tesouras**: famílias de madeira (Howe), com as peças cortadas umas nas outras e apoiadas na laje, quando houver.

Não precisa de pyRevit nem de nenhum outro programa.

## Instalar

1. Baixe o `TelhadoCompleto-x.y.z.zip` em [Releases](../../releases).
2. Feche o Revit, extraia o zip e dê dois cliques em `instalar.bat`.
3. Abra o Revit: aparece a aba **Telhado** com o botão **Telhado Completo**.

## Usar

1. Desenhe um telhado por perímetro, com as inclinações.
2. Selecione o telhado e clique em **Telhado Completo**.
3. Escolha telha, terças, tesouras e beiral, e clique em **Gerar**.

Para refazer com outros valores, rode de novo no mesmo telhado: as telhas e as tesouras antigas são trocadas. Ctrl+Z desfaz.

## Compilar

Requer o .NET 8 SDK.

```powershell
.\build.ps1                # todas as versões, gera dist\TelhadoCompleto-<versão>.zip
.\build.ps1 -Versoes 2026  # só uma
```
