# -*- coding: utf-8 -*-
"""Tabela de quantitativos do telhado.

Em cada telhado, uma peca de cada grupo (telhas, cumeeira, cada tamanho de
tesoura, tercas, rufos) leva os totais do grupo em 5 parametros de texto
(Quantitativo - Item, Descricao, Qtd., Comprimento total, Area total). A
tabela "Telhado - Quantitativos" lista essas pecas: uma linha por grupo e por
telhado. Texto permite mostrar "-" onde nao ha valor (o Revit mostraria 0).
"""
try:
    from pyrevit import DB
except Exception:
    from Autodesk.Revit import DB

from System import Guid

SCHEDULE_NAME = u"Telhado - Quantitativos"

ITEM_TELHAS = u"Telhas"
ITEM_CUMEEIRA = u"Cumeeira e espig\u00f5es"
ITEM_TESOURAS = u"Tesouras"
ITEM_TERCAS = u"Ter\u00e7as"
ITEM_RUFOS = u"Rufos met\u00e1licos telhas"
ITEM_CALHAS = u"Calhas de alum\u00ednio"

_R = DB.BuiltInCategory.OST_Roofs
_G = DB.BuiltInCategory.OST_GenericModel
_MU = DB.BuiltInCategory.OST_CurtainWallMullions
CATS = (_R, _G, _MU)
PARAMS = [
    ("q_item", u"Quantitativo - Item", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f20"),
    ("q_desc", u"Quantitativo - Descrição", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f21"),
    ("q_qtd", u"Quantitativo - Qtd.", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f25"),
    ("q_comp", u"Quantitativo - Comprimento total", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f26"),
    ("q_area", u"Quantitativo - Área total", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f27"),
]
# versao anterior (numericos, mostravam 0,00): removidos do projeto
OLD_GUIDS = ("6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f22", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f23",
             "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f24")
HEADERS = {"q_item": u"Item", "q_desc": u"Descrição", "q_qtd": u"Quantidade",
           "q_comp": u"Comprimento (m)", "q_area": u"Área (m²)"}
VAZIO = u"-"


def dados_defs():
    """Entradas no formato da lista DADOS do telhado_core."""
    return [(k, n, kind, g, CATS) for k, n, kind, g in PARAMS]


def _num(v, n=2):
    return (u"{:." + str(n) + u"f}").format(v).replace(u".", u",")


def set_q(el, item, desc, qtd=None, comp_ft=None, area_ft2=None):
    """Grava os totais do grupo nesta peca (qtd inteiro, comprimento em pes, area em pes2)."""
    if el is None:
        return
    vals = {
        "q_item": item,
        "q_desc": desc,
        "q_qtd": u"{}".format(int(qtd)) if qtd else VAZIO,
        "q_comp": _num(comp_ft * 0.3048) if comp_ft else VAZIO,
        "q_area": _num(area_ft2 * 0.3048 ** 2) if area_ft2 else VAZIO,
    }
    for key, nome, kind, g in PARAMS:
        p = el.get_Parameter(Guid(g))
        if p is not None and not p.IsReadOnly:
            p.Set(vals[key] or VAZIO)


def clear_q(el):
    """Tira a peca da tabela (sem Item ela nao aparece)."""
    if el is None:
        return
    for key, nome, kind, g in PARAMS:
        p = el.get_Parameter(Guid(g))
        if p is not None and not p.IsReadOnly and p.HasValue:
            try:
                p.ClearValue()
            except Exception:
                p.Set(u"")


def set_group(elements, item, desc, qtd=None, comp_ft=None, area_ft2=None):
    """A primeira peca do grupo leva os totais; as outras ficam fora da tabela."""
    for i, el in enumerate(elements):
        if i == 0:
            set_q(el, item, desc, qtd, comp_ft, area_ft2)
        else:
            clear_q(el)


def _chave(d, p):
    if d.Z < -1e-9 or (abs(d.Z) < 1e-9 and (d.X < -1e-9 or (abs(d.X) < 1e-9 and d.Y < 0))):
        d = d.Negate()
    perp = p - d * p.DotProduct(d)
    return (round(d.X, 3), round(d.Y, 3), round(d.Z, 3),
            int(round(perp.X * 30.48)), int(round(perp.Y * 30.48)), int(round(perp.Z * 30.48)))


def mark_tercas(roof, desc, extras=None):
    """Conta as tercas (montantes alinhados na mesma agua = uma terca) e grava os totais
    num montante. extras = [(elemento, p, q)]: pedacos de terca a parte (beiral), somados na
    mesma terca quando alinhados. Devolve (numero de tercas, comprimento total)."""
    doc = roof.Document
    lines = {}
    mullions = []
    try:
        grids = list(roof.CurtainGrids)
    except Exception:
        grids = []
    for g in grids:
        for mid in g.GetMullionIds():
            m = doc.GetElement(mid)
            try:
                c = m.LocationCurve
            except Exception:
                c = None
            if c is None or not isinstance(c, DB.Line):
                continue
            mullions.append(m)
            key = _chave(c.Direction, c.GetEndPoint(0))
            lines[key] = lines.get(key, 0.0) + c.Length
    for el, p, q in extras or []:
        a, b = DB.XYZ(*p), DB.XYZ(*q)
        L = a.DistanceTo(b)
        if L < 1e-6:
            continue
        key = _chave((b - a).Normalize(), a)
        lines[key] = lines.get(key, 0.0) + L
        if el not in mullions:
            mullions.append(el)
    total = sum(lines.values())
    set_group(mullions, ITEM_TERCAS, desc, len(lines), total, None)
    return len(lines), total


def remove_old_params(doc):
    """Apaga os parametros numericos da versao anterior. Precisa de transacao aberta."""
    for g in OLD_GUIDS:
        spe = DB.SharedParameterElement.Lookup(doc, Guid(g))
        if spe is not None:
            try:
                doc.Delete(spe.Id)
            except Exception:
                pass


# ------------------------------------------------------------------ tabela
def find_schedule(doc):
    for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule):
        if v.Name == SCHEDULE_NAME and not v.IsTemplate:
            return v
    return None


def ensure_schedule(doc):
    """Cria a tabela ou refaz os campos dela (mantendo a mesma vista, que pode estar
    numa folha). Precisa de transacao aberta."""
    vs = find_schedule(doc)
    if vs is None:
        vs = DB.ViewSchedule.CreateSchedule(doc, DB.ElementId.InvalidElementId)
        vs.Name = SCHEDULE_NAME
    sd = vs.Definition
    sd.ClearSortGroupFields()
    sd.ClearFilters()
    for i in reversed(range(sd.GetFieldCount())):
        sd.RemoveField(sd.GetFieldId(i))
    by_pid = {}
    for sf in sd.GetSchedulableFields():
        by_pid[sf.ParameterId.ToString()] = sf
    fields = {}
    for key, nome, kind, g in PARAMS:
        spe = DB.SharedParameterElement.Lookup(doc, Guid(g))
        sf = by_pid.get(spe.Id.ToString()) if spe is not None else None
        if sf is None:
            raise Exception(u"Parâmetro {} não aparece na tabela.".format(nome))
        f = sd.AddField(sf)
        f.ColumnHeading = HEADERS[key]
        if key in ("q_qtd", "q_comp", "q_area"):
            try:
                f.HorizontalAlignment = DB.ScheduleHorizontalAlignment.Center
            except Exception:
                pass
        fields[key] = f
    sd.AddFilter(DB.ScheduleFilter(fields["q_item"].FieldId, DB.ScheduleFilterType.HasValue))
    sd.AddSortGroupField(DB.ScheduleSortGroupField(fields["q_item"].FieldId))
    sd.AddSortGroupField(DB.ScheduleSortGroupField(fields["q_desc"].FieldId))
    sd.IsItemized = True
    sd.ShowGrandTotal = False
    return vs
