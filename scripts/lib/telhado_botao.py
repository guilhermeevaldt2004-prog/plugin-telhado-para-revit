# -*- coding: utf-8 -*-
"""Botao flutuante "Editar perimetro do telhado".

Quando a pessoa clica numa peca gerada pelo plugin (telhas, cumeeira, rufo,
tesoura ou a propria vidraca das tercas), aparece um botao perto do mouse.
Clicando nele, o telhado certo e selecionado e o "Editar contorno" do Revit
e aberto. Ao concluir a edicao, o telhado_auto refaz tudo sozinho.
"""
import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")

import System
from System import IntPtr
from System.Windows import (Window, WindowStyle, SizeToContent, ResizeMode, Thickness,
                            FontWeights, CornerRadius)
from System.Windows.Controls import Button, Border, StackPanel, TextBlock, Orientation
from System.Windows.Media import SolidColorBrush, Color
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Input import Cursors

try:
    from pyrevit import DB, UI
except Exception:
    from Autodesk.Revit import DB, UI

TAGS = (u"TELHADO_TELHA:", u"TELHADO_RUFO:", u"TELHADO_TESOURA:", u"TELHADO_CALHA:", u"TELHADO_TERCA:")
EDIT_COMMANDS = ("ID_EDIT_ROOF_SKETCH", "ID_EDIT_SKETCH")

try:
    _st
except NameError:
    _st = {"win": None, "event": None, "doc": None, "roof": None, "ignore": 0, "hwnd": IntPtr.Zero}


def _eid(v):
    try:
        return DB.ElementId(System.Int64(int(v)))
    except Exception:
        return DB.ElementId(int(v))


def roof_of(doc, el):
    """Telhado (FootPrintRoof) dono da peca clicada, ou None."""
    if el is None:
        return None
    if isinstance(el, DB.FootPrintRoof):
        import telhado_auto
        s = DB.ExtensibleStorage.Schema.Lookup(telhado_auto.SCHEMA_GUID)
        if s is not None:
            try:
                ent = el.GetEntity(s)
                if ent is not None and ent.IsValid():
                    return el
            except Exception:
                pass
        return None
    if isinstance(el, (DB.Panel, DB.Mullion)):
        # painel ou terca da vidraca: o dono e o telhado que os hospeda
        try:
            return roof_of(doc, el.Host)
        except Exception:
            return None
    p = el.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    txt = p.AsString() if p is not None else None
    if not txt:
        return None
    for tag in TAGS:
        if txt.startswith(tag):
            r = doc.GetElement(_eid(txt[len(tag):]))
            return r if isinstance(r, DB.FootPrintRoof) else None
    return None


# ------------------------------------------------------------------ janela
def _cursor_dip():
    from System.Windows.Forms import Cursor
    from System.Drawing import Graphics
    pos = Cursor.Position
    g = Graphics.FromHwnd(IntPtr.Zero)
    try:
        k = g.DpiX / 96.0
    finally:
        g.Dispose()
    return pos.X / k, pos.Y / k


def _make_window():
    w = Window()
    w.WindowStyle = getattr(WindowStyle, "None")
    w.AllowsTransparency = True
    w.Background = SolidColorBrush(Color.FromArgb(0, 0, 0, 0))
    w.ResizeMode = ResizeMode.NoResize
    w.SizeToContent = SizeToContent.WidthAndHeight
    w.ShowInTaskbar = False
    w.ShowActivated = False
    w.Topmost = False
    border = Border()
    border.CornerRadius = CornerRadius(4)
    border.Background = SolidColorBrush(Color.FromRgb(255, 255, 255))
    border.BorderBrush = SolidColorBrush(Color.FromRgb(0, 120, 215))
    border.BorderThickness = Thickness(1)
    border.Padding = Thickness(2)
    row = StackPanel()
    row.Orientation = Orientation.Horizontal
    btn = Button()
    btn.Content = u"✎  Editar perímetro do telhado"
    btn.Padding = Thickness(10, 4, 10, 4)
    btn.FontWeight = FontWeights.SemiBold
    btn.Cursor = Cursors.Hand
    btn.Click += _on_click
    close = Button()
    close.Content = u"✕"
    close.Padding = Thickness(6, 4, 6, 4)
    close.Margin = Thickness(2, 0, 0, 0)
    close.ToolTip = u"Fechar"
    close.Click += lambda s, a: hide()
    row.Children.Add(btn)
    row.Children.Add(close)
    border.Child = row
    w.Content = border
    try:
        if _st["hwnd"] != IntPtr.Zero:
            WindowInteropHelper(w).Owner = _st["hwnd"]
    except Exception:
        pass
    return w


def show(doc, roof):
    _st["doc"], _st["roof"] = doc, roof.Id
    w = _st["win"]
    if w is None:
        w = _make_window()
        _st["win"] = w
    x, y = _cursor_dip()
    w.Left = x + 16
    w.Top = y + 16
    if not w.IsVisible:
        w.Show()


def hide():
    w = _st["win"]
    if w is not None and w.IsVisible:
        w.Hide()


# ------------------------------------------------------------------ clique -> editar contorno
def _on_click(sender, args):
    hide()
    if _st["event"] is not None:
        _st["event"].Raise()


class _EditHandler(UI.IExternalEventHandler):
    def Execute(self, uiapp):
        doc, rid = _st["doc"], _st["roof"]
        if doc is None or rid is None:
            return
        uidoc = uiapp.ActiveUIDocument
        if uidoc is None or not uidoc.Document.Equals(doc):
            return
        from System.Collections.Generic import List
        _st["ignore"] = 2
        uidoc.Selection.SetElementIds(List[DB.ElementId]([rid]))
        # O "Editar perimetro" do telhado nao pode ser postado pela API (CanPostCommand = False).
        # Entao, quando o Revit mostrar a aba Modificar | Telhados, acionamos o proprio
        # botao da faixa de opcoes, como se a pessoa tivesse clicado nele.
        _st["tentativas"] = 0
        _agendar_clique_faixa()

    def GetName(self):
        return "Telhado completo - editar contorno"


def _botao_faixa():
    try:
        clr.AddReference("AdWindows")
        from Autodesk.Windows import ComponentManager
    except Exception:
        return None, None
    for tab in ComponentManager.Ribbon.Tabs:
        if tab.Id != "Modify":
            continue
        for p in tab.Panels:
            if not p.IsVisible:
                continue
            for it in p.Source.Items:
                if str(it.Id or "") in EDIT_COMMANDS:
                    return ComponentManager.CommandHandler, it
    return None, None


def _agendar_clique_faixa():
    from System.Windows.Threading import DispatcherTimer
    t = DispatcherTimer()
    t.Interval = System.TimeSpan.FromMilliseconds(150)

    def tick(s, a):
        _st["tentativas"] += 1
        ok = False
        try:
            h, b = _botao_faixa()
            if h is not None and b is not None and b.IsEnabled and h.CanExecute(b):
                h.Execute(b)
                ok = True
        except Exception:
            pass
        if ok or _st["tentativas"] >= 20:
            t.Stop()
            if not ok:
                UI.TaskDialog.Show(u"Telhado completo",
                                   u"O telhado ficou selecionado. Clique em \"Editar perímetro\" na faixa Modificar.")

    t.Tick += tick
    t.Start()


# ------------------------------------------------------------------ selecao
def _on_selection(sender, args):
    try:
        if _st["ignore"] > 0:
            _st["ignore"] -= 1
            hide()
            return
        doc = args.GetDocument()
        ids = list(args.GetSelectedElements())
        roof = None
        if doc is not None and 0 < len(ids) <= 50:
            for i in ids:
                roof = roof_of(doc, doc.GetElement(i))
                if roof is not None:
                    break
        if roof is None:
            hide()
        else:
            show(doc, roof)
    except Exception:
        hide()


_KEY = "TelhadoCompleto.botao"


def _dispatch(sender, args):
    """Unico assinante do SelectionChanged na sessao: chama a versao mais nova do codigo
    (guardada no AppDomain), mesmo que o pyRevit tenha recarregado em outro motor."""
    f = System.AppDomain.CurrentDomain.GetData(_KEY + ".impl")
    if f is not None:
        f(sender, args)


def is_registered():
    return System.AppDomain.CurrentDomain.GetData(_KEY + ".assinado") is not None


def register(app):
    """Liga o botao. app = UIApplication (pyRevit) ou UIControlledApplication (add-in).
    Pode ser chamado varias vezes: assina o evento uma vez so por sessao do Revit."""
    # sempre um evento novo: o antigo guardaria o codigo da versao anterior
    velho = _st["event"]
    _st["event"] = UI.ExternalEvent.Create(_EditHandler())
    if velho is not None:
        try:
            velho.Dispose()
        except Exception:
            pass
    try:
        _st["hwnd"] = app.MainWindowHandle
    except Exception:
        pass
    dom = System.AppDomain.CurrentDomain
    antigo = dom.GetData(_KEY + ".hide")
    if antigo is not None and antigo is not hide:
        try:
            antigo()
        except Exception:
            pass
    dom.SetData(_KEY + ".hide", hide)
    dom.SetData(_KEY + ".impl", _on_selection)
    if dom.GetData(_KEY + ".assinado") is None:
        app.SelectionChanged += _dispatch
        dom.SetData(_KEY + ".assinado", True)
