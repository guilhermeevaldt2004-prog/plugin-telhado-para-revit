# -*- coding: utf-8 -*-
"""Desenha, muda o tamanho ou tira as calhas de aluminio de um telhado ja gerado."""
import os
import traceback

from pyrevit import revit, DB, UI, forms, script
from Autodesk.Revit.Exceptions import OperationCanceledException

import telhado_core as tc
tc = reload(tc)
import telhado_auto
import telhado_botao

__persistentengine__ = True

HERE = os.path.dirname(__file__)
TITLE = u"Calha de alumínio"


class CalhaWindow(forms.WPFWindow):
    def __init__(self, prm, n):
        forms.WPFWindow.__init__(self, os.path.join(HERE, "calha.xaml"))
        self.acao = None
        for i in range(len(tc.tcal.CALHAS)):
            self.cb_calha.Items.Add(tc.tcal.nome_tam(i))
        self.cb_calha.SelectedIndex = tc.tcal.tam(prm)[0]
        if n:
            self.tx_info.Text = u"Este telhado tem {} trecho(s) de calha.".format(n)
        else:
            self.tx_info.Text = u"Este telhado ainda não tem calha."
            self.btn_size.IsEnabled = False
            self.btn_remove.IsEnabled = False
        for nome, acao in (("btn_add", "editar"),
                           ("btn_size", "tamanho"), ("btn_remove", "remover")):
            getattr(self, nome).Click += (lambda a: lambda s, e: self.escolher(a))(acao)
        self.btn_cancel.Click += lambda s, e: self.Close()

    def escolher(self, acao):
        self.acao = acao
        self.tam = max(0, self.cb_calha.SelectedIndex)
        self.Close()


class PecaDoTelhado(UI.Selection.ISelectionFilter):
    def __init__(self, doc):
        self.doc = doc

    def AllowElement(self, el):
        return telhado_botao.roof_of(self.doc, el) is not None

    def AllowReference(self, ref, pt):
        return False


def pegar_telhado(doc, uidoc):
    for i in uidoc.Selection.GetElementIds():
        r = telhado_botao.roof_of(doc, doc.GetElement(i))
        if r is not None:
            return r
    try:
        ref = uidoc.Selection.PickObject(UI.Selection.ObjectType.Element, PecaDoTelhado(doc),
                                         u"Selecione o telhado (telhas, terças ou tesouras)")
    except OperationCanceledException:
        return None
    return telhado_botao.roof_of(doc, doc.GetElement(ref.ElementId))


def main():
    doc = revit.doc
    uidoc = revit.uidoc
    roof = pegar_telhado(doc, uidoc)
    if roof is None:
        return
    prm, _ = telhado_auto.load(roof, tc.Params)
    if prm is None:
        forms.alert(u"Este telhado ainda não foi gerado pelo Telhado Completo. Rode o Telhado Completo primeiro.",
                    title=TITLE)
        return
    tcal = tc.tcal
    existentes = tcal.ler(prm) if prm.calha_on else []
    dlg = CalhaWindow(prm, len(existentes))
    dlg.ShowDialog()
    if dlg.acao is None:
        return
    prm.calha_tam = dlg.tam
    if dlg.acao == "remover":
        prm.calha_on = False
        tcal.gravar(prm, [])
    elif dlg.acao == "tamanho":
        prm.calha_on = True
    else:
        segs = tcal.desenhar_com_aviso(uidoc, roof, tc.footprint(roof)[0], existentes)
        if segs is None:
            return
        prm.calha_on = bool(segs)
        tcal.gravar(prm, segs)
    try:
        r = tc.run(doc, roof, prm)
    except Exception as ex:
        print(traceback.format_exc())
        forms.alert(u"Não consegui refazer o telhado: {}".format(ex), title=TITLE)
        return
    if r.get("calhas"):
        msg = u"Calhas ({}): {} trecho(s), {} m.".format(
            tcal.nome_tam(prm.calha_tam), len(r["calhas"]),
            (u"{:.2f}".format(sum(r["calhas"]) * 0.3048)).replace(u".", u","))
        if r.get("apoios"):
            msg += u"\n{} apoio(s) de madeira nas tesouras embaixo da calha.".format(r["apoios"])
    else:
        msg = u"O telhado ficou sem calha."
    for a in r["avisos"]:
        msg += u"\nAtenção: " + a
    forms.alert(msg + u"\n\nTelhas, terças, tesouras e a tabela de quantitativos foram refeitas. Ctrl+Z desfaz.",
                title=TITLE, warn_icon=False)


main()
