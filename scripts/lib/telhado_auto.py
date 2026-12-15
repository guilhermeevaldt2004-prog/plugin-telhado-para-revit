# -*- coding: utf-8 -*-
"""Atualizacao automatica: quando o perimetro (ou inclinacao, ou deslocamento)
de um telhado gerado pelo plugin muda, telhas, cumeeira, tesouras, rufos e
quantitativos sao refeitos com as mesmas opcoes usadas na primeira vez.

As opcoes ficam gravadas no proprio telhado (Extensible Storage), junto com
uma assinatura da forma. Um IUpdater percebe a mudanca de geometria e agenda
um ExternalEvent; o evento roda o telhado_core.run quando o Revit fica livre.
"""
import json
import traceback

import clr
clr.AddReference("System")
from System import Guid

try:
    from pyrevit import DB, UI
except Exception:
    from Autodesk.Revit import DB, UI

SCHEMA_GUID = Guid("3f6e0c52-8a1d-4b7e-9c33-5d2a7e41b9c6")
UPDATER_GUID = Guid("3f6e0c52-8a1d-4b7e-9c33-5d2a7e41b9c7")
SCHEMA_NAME = "TelhadoCompletoOpcoes"

# Estado do modulo; sobrevive a reload() para nao perder o evento ja registrado.
try:
    _state
except NameError:
    _state = {"busy": False, "pending": [], "event": None, "updater": None}


# ------------------------------------------------------------------ armazenamento
def _schema():
    s = DB.ExtensibleStorage.Schema.Lookup(SCHEMA_GUID)
    if s is not None:
        return s
    sb = DB.ExtensibleStorage.SchemaBuilder(SCHEMA_GUID)
    sb.SetSchemaName(SCHEMA_NAME)
    sb.SetReadAccessLevel(DB.ExtensibleStorage.AccessLevel.Public)
    sb.SetWriteAccessLevel(DB.ExtensibleStorage.AccessLevel.Public)
    sb.AddSimpleField("Opcoes", str)
    sb.AddSimpleField("Assinatura", str)
    return sb.Finish()


def signature(roof):
    """Texto que muda quando muda a forma do telhado (perimetro, inclinacoes, nivel, deslocamento)."""
    parts = [str(roof.LevelId)]
    p = roof.get_Parameter(DB.BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM)
    parts.append("%.4f" % (p.AsDouble() if p else 0.0))
    profs = roof.GetProfiles()
    for i in range(profs.Size):
        for mc in profs[i]:
            c = mc.GeometryCurve
            a, b = c.GetEndPoint(0), c.GetEndPoint(1)
            parts.append("%.4f,%.4f,%.4f,%.4f" % (a.X, a.Y, b.X, b.Y))
            try:
                if roof.get_DefinesSlope(mc):
                    parts.append("s%.5f" % roof.get_SlopeAngle(mc))
            except Exception:
                pass
    return "|".join(parts)


def save(roof, prm):
    """Grava as opcoes e a assinatura atual no telhado. Precisa de transacao aberta."""
    ent = DB.ExtensibleStorage.Entity(_schema())
    data = dict((k, v) for k, v in prm.__dict__.items() if isinstance(v, (bool, int, float, str, unicode)))
    ent.Set[str]("Opcoes", json.dumps(data))
    ent.Set[str]("Assinatura", signature(roof))
    roof.SetEntity(ent)


def load(roof, params_cls):
    """(prm, assinatura) gravados no telhado, ou (None, None)."""
    s = DB.ExtensibleStorage.Schema.Lookup(SCHEMA_GUID)
    if s is None:
        return None, None
    try:
        ent = roof.GetEntity(s)
    except Exception:
        return None, None
    if ent is None or not ent.IsValid():
        return None, None
    prm = params_cls()
    try:
        for k, v in json.loads(ent.Get[str]("Opcoes")).items():
            setattr(prm, k, v)
    except Exception:
        return None, None
    return prm, ent.Get[str]("Assinatura")


# ------------------------------------------------------------------ evento externo
def _core_atual():
    """telhado_core, recarregado do disco se algum arquivo da lib mudou desde a ultima vez
    (o evento foi registrado quando o Revit abriu; sem isso usaria o codigo daquele momento)."""
    import os
    import telhado_core as tc
    pasta = os.path.dirname(os.path.abspath(__file__))
    try:
        mt = max(os.path.getmtime(os.path.join(pasta, f)) for f in os.listdir(pasta) if f.endswith(".py"))
    except Exception:
        mt = 0
    if _state.get("core_mtime") is None:
        _state["core_mtime"] = mt
        try:
            tc = reload(tc)
        except Exception:
            pass
    elif mt > _state["core_mtime"]:
        _state["core_mtime"] = mt
        try:
            tc = reload(tc)
        except Exception:
            pass
    return tc


class _Handler(UI.IExternalEventHandler):
    def Execute(self, uiapp):
        pending = list(_state["pending"])
        del _state["pending"][:]
        if not pending or _state["busy"]:
            return
        try:
            ativo = uiapp.ActiveUIDocument.Document
        except Exception:
            return
        tc = _core_atual()
        msgs = []
        done = set()
        for doc, rid in pending:
            try:
                # so o projeto que esta na tela: outro projeto (escondido, vinculado, em
                # outra operacao) nao pode ser alterado daqui e o Revit da erro
                if not doc.IsValidObject or doc.IsReadOnly or not doc.Equals(ativo) or doc.IsModifiable:
                    continue
            except Exception:
                continue
            key = (doc.GetHashCode(), str(rid))
            if key in done:
                continue
            done.add(key)
            try:
                roof = doc.GetElement(rid)
                if not isinstance(roof, DB.FootPrintRoof):
                    continue
                prm, sig = load(roof, tc.Params)
                if prm is None or not getattr(prm, "auto", True) or sig == signature(roof):
                    continue
                _state["busy"] = True
                try:
                    tc.run(doc, roof, prm)
                finally:
                    _state["busy"] = False
            except Exception as ex:
                msgs.append((u"{}".format(ex), traceback.format_exc()))
        if msgs:
            td = UI.TaskDialog(u"Telhado completo")
            td.MainInstruction = u"Não consegui atualizar o telhado depois da edição."
            td.MainContent = msgs[0][0]
            td.ExpandedContent = msgs[0][1]
            td.Show()

    def GetName(self):
        return "Telhado completo - atualizar"


# ------------------------------------------------------------------ updater
class _Updater(DB.IUpdater):
    def __init__(self, addin_id):
        self._id = DB.UpdaterId(addin_id, UPDATER_GUID)

    def Execute(self, data):
        if _state["busy"]:
            return
        try:
            doc = data.GetDocument()
            if doc.IsFamilyDocument or doc.IsLinked:
                return          # familia ou vinculo
            s = DB.ExtensibleStorage.Schema.Lookup(SCHEMA_GUID)
            if s is None:
                return
            for rid in data.GetModifiedElementIds():
                el = doc.GetElement(rid)
                try:
                    ent = el.GetEntity(s)
                except Exception:
                    continue
                if ent is not None and ent.IsValid():
                    _state["pending"].append((doc, rid))
            if _state["pending"] and _state["event"] is not None:
                _state["event"].Raise()
        except Exception:
            pass

    def GetUpdaterId(self):
        return self._id

    def GetChangePriority(self):
        return DB.ChangePriority.FloorsRoofsStructuralWalls

    def GetUpdaterName(self):
        return "Telhado completo"

    def GetAdditionalInformation(self):
        return "Refaz telhas, tesouras, rufos e quantitativos quando o perimetro do telhado muda."


def register(addin_id):
    """Registra o updater (chamar na inicializacao, com o AddInId ativo)."""
    # sempre um evento novo: o antigo guardaria o codigo da versao anterior
    velho = _state["event"]
    _state["event"] = UI.ExternalEvent.Create(_Handler())
    if velho is not None:
        try:
            velho.Dispose()
        except Exception:
            pass
    uid = DB.UpdaterId(addin_id, UPDATER_GUID)
    if DB.UpdaterRegistry.IsUpdaterRegistered(uid):
        try:
            DB.UpdaterRegistry.UnregisterUpdater(uid)
        except Exception:
            pass
    up = _Updater(addin_id)
    DB.UpdaterRegistry.RegisterUpdater(up, True)
    DB.UpdaterRegistry.AddTrigger(uid, DB.ElementClassFilter(DB.FootPrintRoof), DB.Element.GetChangeTypeGeometry())
    _state["updater"] = up
    return up


def is_busy():
    return _state["busy"]


def set_busy(v):
    _state["busy"] = bool(v)
