# -*- coding: utf-8 -*-
"""Liga a atualizacao automatica do Telhado completo (refaz telhas, tesouras,
rufos e quantitativos quando o perimetro do telhado e editado) e o botao
flutuante "Editar perimetro do telhado" que aparece ao clicar nas telhas."""
try:
    import telhado_auto
    telhado_auto.register(__revit__.ActiveAddInId)
except Exception as ex:
    print("Telhado: atualizacao automatica desligada ({})".format(ex))
try:
    import telhado_botao
    telhado_botao.register(__revit__)
except Exception as ex:
    print("Telhado: botao de editar desligado ({})".format(ex))
