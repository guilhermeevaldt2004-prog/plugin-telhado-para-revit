# -*- coding: utf-8 -*-
"""Transforma o telhado por perimetro selecionado em telhado completo: tercas (vidraca inclinada), telhas com ondas e tesouras (familia)."""
import os
import traceback

from pyrevit import revit, DB, UI, forms, script
from Autodesk.Revit.Exceptions import OperationCanceledException

import telhado_core as tc
tc = reload(tc)

# motor persistente: o botao "Editar perimetro" e a atualizacao automatica ligados aqui
# continuam vivos depois que este script termina
__persistentengine__ = True


def ligar_extras():
    """Garante o botao de editar e a atualizacao automatica, mesmo sem recarregar o pyRevit."""
    try:
        import telhado_auto
        telhado_auto = reload(telhado_auto)
        telhado_auto.register(__revit__.ActiveAddInId)  # sempre: usa a versao mais nova do codigo
    except Exception:
        pass
    try:
        import telhado_botao
        telhado_botao = reload(telhado_botao)
        telhado_botao.register(__revit__)  # sempre: usa a versao mais nova do codigo
    except Exception:
        pass

HERE = os.path.dirname(__file__)
TITLE = u"Telhado completo"


def num(text, name, lo, hi):
    try:
        v = float(text.strip().replace(u",", u"."))
    except Exception:
        raise ValueError(u"Valor inv\u00e1lido em \"{}\": {}".format(name, text))
    if v < lo - 1e-9 or v > hi + 1e-9:
        raise ValueError(u"\"{}\" deve estar entre {} e {}.".format(name, lo, hi))
    return v


def section(text, name):
    t = (text or u"").lower().replace(u" ", u"").replace(u",", u".").replace(u"cm", u"")
    parts = t.replace(u"*", u"x").split(u"x")
    try:
        b, h = float(parts[0]), float(parts[1])
    except Exception:
        raise ValueError(u"Se\u00e7\u00e3o inv\u00e1lida em \"{}\": use largura x altura em cm, ex. 6x12.".format(name))
    if not (2 <= b <= 30 and 4 <= h <= 60):
        raise ValueError(u"Se\u00e7\u00e3o fora do comum em \"{}\": {}x{} cm.".format(name, b, h))
    return b * tc.CM, h * tc.CM


def mm(v_ft):
    v = v_ft * 304.8
    return (u"{:.1f}".format(v)).replace(u".", u",").replace(u",0", u"")


def m2(v_ft2):
    return (u"{:.2f}".format(v_ft2 * 0.3048 ** 2)).replace(u".", u",")


class TelhadoWindow(forms.WPFWindow):
    def __init__(self, doc):
        forms.WPFWindow.__init__(self, os.path.join(HERE, "telhado.xaml"))
        self.params = None
        self.cfg = script.get_config()
        for t in tc.TELHAS:
            self.cb_telha.Items.Add(t.nome)
        last = self.cfg.get_option("telha", tc.TELHAS[0].nome)
        labs = [t.nome for t in tc.TELHAS]
        self.cb_telha.SelectedIndex = labs.index(last) if last in labs else 0
        self.cb_telha.SelectionChanged += self.on_telha
        self.on_telha(None, None)
        self.cb_tipo.SelectedIndex = int(self.cfg.get_option("tipo", 0))
        self.cb_tipo.SelectionChanged += self.on_tipo
        # cartoes com desenho no lugar da lista (a lista escondida guarda a escolha)
        self.rb_beiral.IsChecked = self.cb_tipo.SelectedIndex != 1
        self.rb_embutido.IsChecked = self.cb_tipo.SelectedIndex == 1
        self.rb_beiral.Checked += lambda s, a: setattr(self.cb_tipo, "SelectedIndex", 0)
        self.rb_embutido.Checked += lambda s, a: setattr(self.cb_tipo, "SelectedIndex", 1)
        self.chk_laje.IsChecked = self.cfg.get_option("laje", True)
        self.chk_telha.IsChecked = self.cfg.get_option("telha_on", True)
        self.tb_avanco.Text = self.cfg.get_option("avanco", "10")
        self.chk_cumeeira.IsChecked = self.cfg.get_option("cumeeira", True)
        self.cb_terca.Text = self.cfg.get_option("terca", "6x12")
        self.tb_terca_esp.Text = self.cfg.get_option("terca_esp", "1,20")
        self.cb_terca_dist.SelectedIndex = int(self.cfg.get_option("terca_dist", 0))
        self.chk_bordas.IsChecked = self.cfg.get_option("bordas", True)
        self.chk_tes.IsChecked = self.cfg.get_option("tes_on", True)
        self.tb_tes_esp.Text = self.cfg.get_option("tes_esp", "3,00")
        self.cb_tes.Text = self.cfg.get_option("tes_sec", "6x12")
        self.tb_painel.Text = self.cfg.get_option("painel", "1,50")
        self.tb_beiral.Text = self.cfg.get_option("beiral_cm", "60")
        self.chk_ext.IsChecked = self.cfg.get_option("ext", True)
        self.chk_girar.IsChecked = False
        self.chk_rufo.IsChecked = self.cfg.get_option("rufo", True)
        self.tb_rufo_aba.Text = self.cfg.get_option("rufo_aba", "15")
        self.tb_rufo_alt.Text = self.cfg.get_option("rufo_alt", "20")
        self.chk_auto.IsChecked = self.cfg.get_option("auto", True)
        for i in range(len(tc.tcal.CALHAS)):
            self.cb_calha.Items.Add(tc.tcal.nome_tam(i))
        self.cb_calha.SelectedIndex = min(int(self.cfg.get_option("calha_tam", tc.tcal.PADRAO)), len(tc.tcal.CALHAS) - 1)
        self.chk_calha.IsChecked = self.cfg.get_option("calha", False)
        self.chk_calha.Checked += self.on_calha
        self.chk_calha.Unchecked += self.on_calha
        self.on_calha(None, None)
        self.chk_rufo.Checked += self.on_rufo
        self.chk_rufo.Unchecked += self.on_rufo
        self.on_rufo(None, None)
        self.on_tipo(None, None)
        self.btn_ok.Click += self.on_ok
        self.btn_cancel.Click += self.on_cancel

    def on_tipo(self, sender, args):
        emb = self.cb_tipo.SelectedIndex == 1
        from System.Windows import Visibility
        self.pn_beiral.Visibility = Visibility.Collapsed if emb else Visibility.Visible
        if emb:
            self.tx_tipo.Text = (u"Desenhe o per\u00edmetro pela face de dentro da platibanda. "
                                 u"A calha fica entre o telhado e a mureta.")
        else:
            self.tx_tipo.Text = (u"Desenhe o per\u00edmetro pelo limite das paredes. Depois de gerar, voc\u00ea "
                                 u"escolhe em quais bordas vai o beiral (ou em todo o per\u00edmetro).")

    def on_calha(self, sender, args):
        from System.Windows import Visibility
        self.pn_calha.Visibility = Visibility.Visible if self.chk_calha.IsChecked else Visibility.Collapsed

    def on_rufo(self, sender, args):
        on = bool(self.chk_rufo.IsChecked)
        self.tb_rufo_aba.IsEnabled = on
        self.tb_rufo_alt.IsEnabled = on

    def on_telha(self, sender, args):
        t = tc.TELHAS[self.cb_telha.SelectedIndex]
        self.tx_telha.Text = u"Inclina\u00e7\u00e3o m\u00ednima {:.0f}%   \u2022   largura \u00fatil {} mm".format(t.imin, mm(t.util))
        dica = u"Onda {} mm x altura {} mm, largura \u00fatil {} mm.".format(mm(t.passo), mm(t.altura), mm(t.util))
        if t.obs:
            dica += u" Obs.: " + t.obs + u"."
        self.tx_telha.ToolTip = dica
        self.cb_telha.ToolTip = dica

    def on_cancel(self, sender, args):
        self.Close()

    def on_ok(self, sender, args):
        try:
            prm = tc.Params()
            prm.telha = self.cb_telha.SelectedIndex
            prm.telha_on = bool(self.chk_telha.IsChecked)
            prm.embutido = self.cb_tipo.SelectedIndex == 1
            prm.apoiar_laje = bool(self.chk_laje.IsChecked)
            prm.avanco = num(self.tb_avanco.Text, u"avan\u00e7o da telha", 0, 60) * tc.CM
            prm.cumeeira = bool(self.chk_cumeeira.IsChecked)
            prm.terca_b, prm.terca_h = section(self.cb_terca.Text, u"ter\u00e7as")
            prm.terca_esp = num(self.tb_terca_esp.Text, u"espa\u00e7amento das ter\u00e7as", 0.3, 4.0) * tc.M
            prm.terca_max = self.cb_terca_dist.SelectedIndex != 1
            prm.terca_bordas = bool(self.chk_bordas.IsChecked)
            prm.tes_on = bool(self.chk_tes.IsChecked)
            prm.tes_esp = num(self.tb_tes_esp.Text, u"espa\u00e7amento das tesouras", 0.5, 8.0) * tc.M
            prm.tes_b, prm.tes_h = section(self.cb_tes.Text, u"tesouras")
            prm.painel = num(self.tb_painel.Text, u"painel m\u00e1ximo", 0.5, 4.0) * tc.M
            prm.beiral = 0.0 if prm.embutido else num(self.tb_beiral.Text, u"tamanho do beiral (cm)", 0, 300) * tc.CM
            prm.extremidades = bool(self.chk_ext.IsChecked)
            prm.girar = bool(self.chk_girar.IsChecked)
            prm.rufo_on = bool(self.chk_rufo.IsChecked)
            prm.rufo_aba = num(self.tb_rufo_aba.Text, u"aba do rufo", 5, 40) * tc.CM
            prm.rufo_alt = num(self.tb_rufo_alt.Text, u"altura do rufo", 5, 50) * tc.CM
            prm.auto = bool(self.chk_auto.IsChecked)
            prm.calha_on = bool(self.chk_calha.IsChecked)
            prm.calha_tam = max(0, self.cb_calha.SelectedIndex)
        except ValueError as ex:
            forms.alert(ex.args[0], title=TITLE)
            return
        self.cfg.telha = tc.TELHAS[prm.telha].nome
        self.cfg.telha_on = prm.telha_on
        self.cfg.tipo = self.cb_tipo.SelectedIndex
        self.cfg.laje = prm.apoiar_laje
        self.cfg.avanco = self.tb_avanco.Text
        self.cfg.cumeeira = prm.cumeeira
        self.cfg.terca = self.cb_terca.Text
        self.cfg.terca_esp = self.tb_terca_esp.Text
        self.cfg.terca_dist = self.cb_terca_dist.SelectedIndex
        self.cfg.bordas = prm.terca_bordas
        self.cfg.tes_on = prm.tes_on
        self.cfg.tes_esp = self.tb_tes_esp.Text
        self.cfg.tes_sec = self.cb_tes.Text
        self.cfg.painel = self.tb_painel.Text
        self.cfg.beiral_cm = self.tb_beiral.Text
        self.cfg.ext = prm.extremidades
        self.cfg.rufo = prm.rufo_on
        self.cfg.rufo_aba = self.tb_rufo_aba.Text
        self.cfg.rufo_alt = self.tb_rufo_alt.Text
        self.cfg.auto = prm.auto
        self.cfg.calha = prm.calha_on
        self.cfg.calha_tam = prm.calha_tam
        script.save_config()
        self.params = prm
        self.Close()


class RoofFilter(UI.Selection.ISelectionFilter):
    def AllowElement(self, el):
        return isinstance(el, DB.FootPrintRoof)

    def AllowReference(self, ref, pt):
        return False


def get_roofs(doc, uidoc):
    roofs = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
    roofs = [r for r in roofs if isinstance(r, DB.FootPrintRoof)]
    if roofs:
        return roofs
    try:
        ref = uidoc.Selection.PickObject(UI.Selection.ObjectType.Element, RoofFilter(),
                                         u"Selecione o telhado (desenhado por per\u00edmetro)")
    except OperationCanceledException:
        return []
    return [doc.GetElement(ref.ElementId)]


def gerar(doc, uidoc, roof, prm):
    """Gera o telhado; com calha ligada, deixa a pessoa desenhar os trechos e refaz com eles."""
    import copy
    import telhado_auto
    tcal = tc.tcal
    p = copy.copy(prm)
    antigo, _ = telhado_auto.load(roof, tc.Params)
    # beiral: bordas escolhidas como a calha (ou o perimetro todo), ANTES de gerar
    tcal.gravar(p, [], "beirais")
    if not p.embutido and p.beiral >= 1 * tc.CM:
        loops = tc.footprint(roof)[0]
        ja = tcal.ler(antigo, "beirais") if antigo is not None else []
        acao_b = tcal.perguntar_beiral(len(ja)) if ja else "editar"
        if acao_b is None:
            return None
        if acao_b == "manter":
            tcal.gravar(p, ja, "beirais")
        elif acao_b == "editar":
            segs_b = tcal.escolher_beiral(uidoc, roof, loops, ja,
                                          u"{:.0f} cm".format(p.beiral / tc.CM))
            if segs_b is None:
                return None
            tcal.gravar(p, segs_b, "beirais")
    existentes = tcal.ler(antigo) if (antigo is not None and p.calha_on) else []
    tcal.gravar(p, existentes)
    acao = "novo"
    if p.calha_on and existentes:
        acao = tcal.perguntar(len(existentes)) or "manter"
    if acao == "remover":
        tcal.gravar(p, [])
    r = tc.run(doc, roof, p)
    if not p.calha_on or acao in ("manter", "remover"):
        return r
    segs = tcal.desenhar_com_aviso(uidoc, roof, tc.footprint(roof)[0], existentes)
    if segs is None:
        return r
    tcal.gravar(p, segs)
    return tc.run(doc, roof, p)


def main():
    ligar_extras()
    doc = revit.doc
    uidoc = revit.uidoc
    roofs = get_roofs(doc, uidoc)
    if not roofs:
        return
    dlg = TelhadoWindow(doc)
    dlg.ShowDialog()
    prm = dlg.params
    if prm is None:
        return
    lines = []
    schedule = None
    for roof in roofs:
        try:
            r = gerar(doc, uidoc, roof, prm)
        except Exception as ex:
            print(traceback.format_exc())
            lines.append(u"Telhado {}: n\u00e3o alterado ({}).".format(tc.idval(roof.Id), ex))
            continue
        if r is None:
            lines.append(u"Telhado {}: cancelado, nada foi alterado.".format(tc.idval(roof.Id)))
            continue
        lines.append(u"Telhado {}:".format(tc.idval(roof.Id)))
        if r.get("beiral"):
            b, nb = r["beiral"]
            lines.append(u"   Beiral de {} m em {} borda(s): perna, ter\u00e7as e telhas passam do per\u00edmetro.".format(
                (u"{:.2f}".format(b * 0.3048)).replace(u".", u","), nb))
        if r.get("area"):
            lines.append(u"   \u00c1rea do telhado: {} m\u00b2 (em planta {} m\u00b2).".format(
                m2(r["area"]), m2(r["area_planta"])))
        lines.append(u"   Ter\u00e7as: {} ter\u00e7a(s), {} m no total (vidra\u00e7a inclinada \"{}\").".format(
            r.get("n_tercas", 0), (u"{:.1f}".format(r.get("terca_comp", 0.0) * 0.3048)).replace(u".", u","), r["tipo"]))
        if r["telha"]:
            q = u", ".join(u"{} un. de {} m".format(n, (u"{:.2f}".format(L)).replace(u".", u","))
                           for L, n in sorted(r["telhas"].items()))
            lines.append(u"   Telhas: {} (aprox. {}).".format(r["telha"], q))
            if r.get("cumeeira"):
                L, pecas = r["cumeeira"]
                lines.append(u"   Cumeeira/espig\u00e3o: {} m, aprox. {} pe\u00e7a(s).".format(
                    (u"{:.2f}".format(L * 0.3048)).replace(u".", u","), pecas))
            elif prm.cumeeira:
                lines.append(u"   Cumeeira: nenhuma cumeeira encontrada (telhado de 1 \u00e1gua?).")
        if prm.tes_on:
            t = u"   Tesouras: {} colocada(s)".format(r["tesouras"])
            if r.get("madeira"):
                t += u", {} m\u00b3 de madeira".format(
                    (u"{:.2f}".format(r["madeira"] * 0.3048 ** 3)).replace(u".", u","))
            if r["removidas"]:
                t += u", {} antiga(s) trocada(s)".format(r["removidas"])
            lines.append(t + u".")
        if prm.rufo_on:
            if r.get("rufos"):
                lines.append(u"   Rufos metálicos: {} trecho(s), {} m.".format(
                    len(r["rufos"]), (u"{:.2f}".format(sum(r["rufos"]) * 0.3048)).replace(u".", u",")))
            else:
                lines.append(u"   Rufos: nenhuma borda encostada em parede mais alta que o telhado.")
        if prm.calha_on:
            if r.get("calhas"):
                t = u"   Calhas de alumínio ({}): {} trecho(s), {} m".format(
                    tc.tcal.nome_tam(prm.calha_tam), len(r["calhas"]),
                    (u"{:.2f}".format(sum(r["calhas"]) * 0.3048)).replace(u".", u","))
                if r.get("apoios"):
                    t += u"; {} apoio(s) de madeira nas tesouras embaixo da calha".format(r["apoios"])
                lines.append(t + u".")
            else:
                lines.append(u"   Calhas: nenhuma borda escolhida (rode de novo e escolha as bordas para colocar).")
        if r.get("schedule"):
            schedule = r["schedule"]
        if r["subiu"]:
            lines.append(u"   Havia laje embaixo: o telhado subiu {} cm para a tesoura ficar apoiada nela.".format(
                (u"{:.1f}".format(r["subiu"] * 30.48)).replace(u".", u",")))
        if r["familias"]:
            lines.append(u"   Fam\u00edlias criadas: " + u", ".join(r["familias"]))
        for a in r["avisos"]:
            lines.append(u"   Aten\u00e7\u00e3o: " + a)
    lines.append(u"")
    if schedule is not None:
        lines.append(u"A tabela \"Telhado - Quantitativos\" (telhados, telhas, cumeeira, tesouras por tamanho, ter\u00e7as e rufos) "
                     u"ser\u00e1 aberta ao fechar esta mensagem.")
    if prm.auto:
        lines.append(u"Para mudar o telhado: clique nas telhas, use o bot\u00e3o \"Editar per\u00edmetro do telhado\" que aparece perto do mouse e Concluir. "
                     u"Telhas, tesouras, rufos e quantitativos s\u00e3o refeitos sozinhos.")
    lines.append(u"Para refazer com outros valores, selecione o telhado e rode de novo. Ctrl+Z desfaz.")
    forms.alert(u"\n".join(lines), title=TITLE, warn_icon=False)
    if schedule is not None:
        try:
            uidoc.RequestViewChange(doc.GetElement(schedule))
        except Exception:
            pass


main()
