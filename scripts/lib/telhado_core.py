# -*- coding: utf-8 -*-
"""Telhado completo a partir de um telhado por perimetro desenhado no Revit.

O usuario desenha o telhado (perimetro + inclinacoes) como sempre. O plugin gera
tres itens separados:
  * TERCAS: o telhado desenhado vira uma Vidraca inclinada so com montantes
    (grade 2 = tercas); os paineis ficam vazios;
  * TELHAS: um elemento proprio (categoria Telhados) com as ondas do perfil do
    fabricante, apoiado no topo das tercas;
  * TESOURAS: familias proprias (Modelo generico), uma por perfil diferente,
    com as pecas cortadas nas faces umas das outras (sem sobreposicao).

Se houver laje/piso embaixo e a tesoura entrar nela, o telhado inteiro sobe
ate a tesoura ficar so encostada na laje.

Unidades internas em pes. Plano de referencia = face inferior do telhado
desenhado = plano da vidraca = topo das tercas = apoio das telhas.
"""
import hashlib
import math
import os
import tempfile

import clr
clr.AddReference("System")
from System import Int64
from System.Collections.Generic import List

try:
    from pyrevit import DB
except Exception:
    from Autodesk.Revit import DB

import telhado_quant as tq
tq = reload(tq)
import telhado_rufos as trf
trf = reload(trf)
import telhado_auto as tauto   # sem reload: guarda o evento do atualizador automatico


M = 1.0 / 0.3048
CM = M / 100.0
MM = M / 1000.0
TAG = u"TELHADO_TESOURA:"
TAG_TELHA = u"TELHADO_TELHA:"
TAG_RUFO = u"TELHADO_RUFO:"
FAM_PREFIX = u"Tesoura - "
FAM_VAZIO = u"Telhado - Painel vazio"
PANEL_OCULTO = u"Telhado - painel oculto (ter\u00e7as)"
MAT_MADEIRA = u"Telhado - Madeira"
MAT_OCULTO = u"Telhado - Oculto"


class Telha(object):
    def __init__(self, nome, perfil, passo, altura, esp, util, larg, comps, recob, cor, imin, obs=u""):
        self.nome = nome
        self.perfil = perfil        # "onda", "trap" ou "sand"
        self.passo = passo * MM
        self.altura = altura * MM   # altura total da onda (externa)
        self.esp = esp * MM
        self.util = util * MM       # largura util
        self.larg = larg * MM
        self.comps = [c * M for c in comps] if comps else None  # comprimentos comerciais; None = sob medida
        self.recob = recob * M      # recobrimento longitudinal
        self.cor = cor
        self.imin = imin
        self.obs = obs
        self.cap_aba = 0.30 * M     # aba da cumeeira para cada lado
        self.cap_esp = max(esp, 1.5) * MM
        self.cap_util = util * MM   # comprimento util de cada peca de cumeeira

    def topo(self):
        """Altura do topo da onda acima do apoio (topo das tercas)."""
        if self.perfil == "onda":
            return self.altura
        if self.perfil == "sand":
            return self.esp + self.altura
        return self.altura + self.esp

    def cap(self, aba, esp, util):
        self.cap_aba = aba * M
        self.cap_esp = esp * MM
        self.cap_util = util * M
        return self


TELHAS = [
    Telha(u"Fibrocimento ondulada 6 mm", "onda", 177, 51, 6, 1050, 1100,
          [1.22, 1.53, 1.83, 2.13, 2.44, 3.05, 3.66], 0.14, (175, 177, 172), 15.0).cap(0.30, 6, 1.05),
    Telha(u"Met\u00e1lica trapezoidal TP40", "trap", 245, 40, 1.5, 980, 1035, None, 0.20, (196, 202, 208), 5.0,
          u"chapa de 0,5 mm desenhada com 1,5 mm").cap(0.25, 1.5, 1.00),
    Telha(u"Termoac\u00fastica TP40 + 30 mm", "sand", 245, 40, 30, 980, 1035, None, 0.20, (226, 226, 222), 5.0
          ).cap(0.25, 1.5, 1.00),
    Telha(u"Cer\u00e2mica colonial", "onda", 180, 70, 15, 180, 180, None, 0.0, (176, 92, 56), 25.0,
          u"perfil aproximado; a telha cer\u00e2mica apoia em ripas e caibros (n\u00e3o gerados)").cap(0.13, 15, 0.33),
    Telha(u"Cer\u00e2mica portuguesa / romana", "onda", 200, 60, 12, 200, 200, None, 0.0, (180, 86, 50), 30.0,
          u"perfil aproximado; a telha cer\u00e2mica apoia em ripas e caibros (n\u00e3o gerados)").cap(0.13, 15, 0.33),
    Telha(u"Concreto", "onda", 300, 50, 12, 300, 300, None, 0.0, (128, 128, 124), 30.0,
          u"perfil aproximado; a telha de concreto apoia em ripas e caibros (n\u00e3o gerados)").cap(0.15, 12, 0.33),
]


class Params(object):
    def __init__(self):
        self.telha = 0                  # indice em TELHAS
        self.telha_on = True
        self.terca_b = 6 * CM
        self.terca_h = 12 * CM
        self.terca_esp = 1.20 * M       # medido ao longo da inclinacao
        self.terca_max = True           # True: espacamento maximo (distribui igual); False: distancia fixa
        self.terca_bordas = True        # terca no beiral e na cumeeira
        self.tes_on = True
        self.tes_esp = 3.00 * M
        self.tes_b = 6 * CM
        self.tes_h = 12 * CM
        self.painel = 1.50 * M          # comprimento maximo de painel da tesoura
        self.embutido = False           # telhado embutido em platibanda (sem beiral)
        self.beiral = 0.0               # da borda do telhado ate o apoio da tesoura
        self.extremidades = True
        self.girar = False
        self.apoiar_laje = True
        self.avanco = 0.10 * M          # quanto a telha passa da borda baixa (para cair na calha)
        self.cumeeira = True            # pecas de cumeeira na cumeeira e nos espigoes
        self.rufo_on = True             # rufos onde a borda encosta em parede mais alta
        self.rufo_aba = 0.15 * M        # aba do rufo sobre a telha
        self.rufo_alt = 0.20 * M        # altura do rufo na parede
        self.auto = True                # refazer sozinho quando o perimetro for editado


# ---------------------------------------------------------------- utilidades
def eid(i):
    return DB.ElementId(Int64(int(i)))


def idval(elid):
    try:
        return elid.Value
    except Exception:
        return elid.IntegerValue


def fmt(v_ft, n=2):
    return (u"{:." + str(n) + u"f}").format(v_ft * 0.3048).replace(u".", u",")


def fmt_cm(v_ft):
    v = v_ft * 30.48
    if abs(v - round(v)) < 0.05:
        return u"{}".format(int(round(v)))
    return (u"{:.1f}".format(v)).replace(u".", u",")


def name_of(el):
    try:
        return DB.Element.Name.GetValue(el)
    except Exception:
        return el.Name


def set_p(el, bip, val):
    p = el.get_Parameter(bip)
    if p is None or p.IsReadOnly:
        return False
    p.Set(val)
    return True


class _Quiet(DB.IFailuresPreprocessor):
    def PreprocessFailures(self, accessor):
        for f in accessor.GetFailureMessages():
            if f.GetSeverity() == DB.FailureSeverity.Warning:
                accessor.DeleteWarning(f)
        return DB.FailureProcessingResult.Continue


def quiet(t):
    o = t.GetFailureHandlingOptions()
    o.SetFailuresPreprocessor(_Quiet())
    t.SetFailureHandlingOptions(o)


def is_glazing(rtype):
    return rtype is not None and rtype.get_Parameter(DB.BuiltInParameter.AUTO_PANEL) is not None


def material(d, name, rgb, transp=0):
    for m in DB.FilteredElementCollector(d).OfClass(DB.Material):
        if name_of(m) == name:
            return m.Id
    mid = DB.Material.Create(d, name)
    m = d.GetElement(mid)
    m.Color = DB.Color(*rgb)
    if transp:
        m.Transparency = transp
    return mid


def by_name(doc, cls, name, pred=None):
    for e in DB.FilteredElementCollector(doc).OfClass(cls):
        if name_of(e) == name and (pred is None or pred(e)):
            return e
    return None


def find_family(doc, name):
    for f in DB.FilteredElementCollector(doc).OfClass(DB.Family):
        if f.Name == name:
            return f
    return None


def tagged(doc, tag):
    out = []
    for cls in (DB.FamilyInstance, DB.DirectShape):
        for e in DB.FilteredElementCollector(doc).OfClass(cls):
            p = e.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            if p and p.AsString() == tag:
                out.append(e.Id)
    return out


def old_trusses(doc, roof):
    return tagged(doc, TAG + str(idval(roof.Id)))


def old_tiles(doc, roof):
    return tagged(doc, TAG_TELHA + str(idval(roof.Id)))


# ---------------------------------------------------------------- poligonos 2D
def clip(poly, A, B, C):
    """Mantem a parte do poligono [(s, z)] com A*s + B*z <= C."""
    out = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        fp = A * p[0] + B * p[1] - C
        fq = A * q[0] + B * q[1] - C
        if fp <= 0:
            out.append(p)
        if (fp < 0 < fq) or (fq < 0 < fp):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def area(poly):
    a = 0.0
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        a += p[0] * q[1] - q[0] * p[1]
    return abs(a) / 2.0


def below_lines(poly, lines):
    for a, b in lines:
        poly = clip(poly, -b, 1.0, a)
        if len(poly) < 3:
            return poly
    return poly


# ---------------------------------------------------------------- leitura do telhado
def footprint(roof):
    """Vertices (x, y) de cada laco do perimetro e as bordas com inclinacao [(p0, p1, inclinacao)]."""
    loops = []
    sloped = []
    profs = roof.GetProfiles()
    for i in range(profs.Size):
        pts = []
        for mc in profs[i]:
            c = mc.GeometryCurve
            tess = list(c.Tessellate())
            pts.extend([(p.X, p.Y) for p in tess[:-1]])
            try:
                if roof.get_DefinesSlope(mc):
                    a, b = c.GetEndPoint(0), c.GetEndPoint(1)
                    sloped.append(((a.X, a.Y), (b.X, b.Y), roof.get_SlopeAngle(mc)))
            except Exception:
                pass
        loops.append(pts)
    return loops, sloped


def _solids(geom):
    for g in geom:
        if isinstance(g, DB.Solid) and g.Volume > 1e-9:
            yield g
        elif isinstance(g, DB.GeometryInstance):
            for s in _solids(g.GetInstanceGeometry()):
                yield s


class RoofFace(object):
    def __init__(self):
        self.nz = 1.0
        self.tris = []
        self.loops = []     # [[(x, y, z)]]
        self.normal = None  # normal para cima (x, y, z)
        self.origin = None
        self.area = 0.0


def bottom_faces(roof):
    """Faces de baixo (inclinadas ou planas) do telhado basico."""
    opt = DB.Options()
    opt.ComputeReferences = False
    opt.DetailLevel = DB.ViewDetailLevel.Fine
    out = []
    for s in _solids(roof.get_Geometry(opt)):
        for f in s.Faces:
            if not isinstance(f, DB.PlanarFace):
                continue
            n = f.FaceNormal
            if n.Z > -0.02:
                continue
            rf = RoofFace()
            rf.nz = abs(n.Z)
            rf.normal = (-n.X, -n.Y, -n.Z)
            rf.origin = (f.Origin.X, f.Origin.Y, f.Origin.Z)
            rf.area = f.Area
            mesh = f.Triangulate()
            for k in range(mesh.NumTriangles):
                t = mesh.get_Triangle(k)
                rf.tris.append(tuple((t.get_Vertex(j).X, t.get_Vertex(j).Y, t.get_Vertex(j).Z) for j in range(3)))
            for cl in f.GetEdgesAsCurveLoops():
                pts = []
                for c in cl:
                    tess = list(c.Tessellate())
                    pts.extend([(p.X, p.Y, p.Z) for p in tess[:-1]])
                rf.loops.append(pts)
            out.append(rf)
    return out


def basic_type(doc):
    for t in DB.FilteredElementCollector(doc).OfClass(DB.RoofType):
        if not is_glazing(t) and t.GetCompoundStructure() is not None:
            return t
    raise Exception(u"N\u00e3o h\u00e1 nenhum tipo de telhado b\u00e1sico no projeto para ler a geometria.")


def read_roof_surface(doc, roof):
    """Le as faces de baixo. Se o telhado for vidraca, troca para um tipo basico so para ler
    (dentro de transacao aberta; o chamador volta para a vidraca depois)."""
    if is_glazing(doc.GetElement(roof.GetTypeId())):
        roof.ChangeTypeId(basic_type(doc).Id)
        doc.Regenerate()
    faces = bottom_faces(roof)
    if not faces:
        raise Exception(u"N\u00e3o consegui ler a geometria do telhado.")
    return faces


# ---------------------------------------------------------------- direcao das tesouras
def directions(loops, sloped, girar):
    """u = direcao da cumeeira (tesouras se repetem ao longo de u); v = plano da tesoura."""
    best = None
    for a, b, sl in sloped:
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if best is None or L > best[0]:
            best = (L, (b[0] - a[0]) / L, (b[1] - a[1]) / L)
    if best is None:
        pts = loops[0]
        best = (0, 1.0, 0.0)
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L > best[0]:
                best = (L, (b[0] - a[0]) / L, (b[1] - a[1]) / L)
    u = (best[1], best[2])
    if girar:
        u = (-u[1], u[0])
    v = (-u[1], u[0])
    return u, v


# ---------------------------------------------------------------- corte vertical
def cut_pieces(faces, O, u, v, uk):
    """Corta as faces de baixo pelo plano vertical u = uk. Retorna trechos continuos de
    pecas [s0, s1, a, b, nz] com z = a + b*s (s ao longo de v a partir de O)."""
    pieces = []
    for rf in faces:
        pts = []
        for tri in rf.tris:
            d = [(p[0] - O[0]) * u[0] + (p[1] - O[1]) * u[1] - uk for p in tri]
            for i in range(3):
                j = (i + 1) % 3
                if (d[i] > 0) != (d[j] > 0) and abs(d[i] - d[j]) > 1e-12:
                    t = d[i] / (d[i] - d[j])
                    p = tuple(tri[i][k] + t * (tri[j][k] - tri[i][k]) for k in range(3))
                    pts.append(((p[0] - O[0]) * v[0] + (p[1] - O[1]) * v[1], p[2]))
        if len(pts) < 2:
            continue
        pts.sort()
        s0, z0 = pts[0]
        s1, z1 = pts[-1]
        if s1 - s0 < 1 * MM:
            continue
        b = (z1 - z0) / (s1 - s0)
        pieces.append([s0, s1, z0 - b * s0, b, rf.nz])
    pieces.sort(key=lambda p: p[0])
    runs = []
    for p in pieces:
        if runs and p[0] <= runs[-1][-1][1] + 2 * MM:
            q = runs[-1][-1]
            if abs(q[3] - p[3]) < 1e-5 and abs((q[2] + q[3] * p[0]) - (p[2] + p[3] * p[0])) < 1 * MM:
                q[1] = max(q[1], p[1])
                continue
            runs[-1].append(p)
        else:
            runs.append([p])
    return runs


def poly_from_lines(lines, sA, sB):
    """lines = [(a, b)] consecutivas; vertices (s, z) do contorno formado pelas retas."""
    V = [(sA, lines[0][0] + lines[0][1] * sA)]
    for i in range(len(lines) - 1):
        a1, b1 = lines[i]
        a2, b2 = lines[i + 1]
        if abs(b1 - b2) < 1e-9:
            continue
        s = (a2 - a1) / (b1 - b2)
        V.append((s, a1 + b1 * s))
    V.append((sB, lines[-1][0] + lines[-1][1] * sB))
    out = [V[0]]
    for p in V[1:]:
        if p[0] > out[-1][0] + 1 * MM:
            out.append(p)
    return out


def zat(V, s):
    if s <= V[0][0]:
        i = 0
    elif s >= V[-1][0]:
        i = len(V) - 2
    else:
        i = 0
        while i < len(V) - 2 and V[i + 1][0] < s:
            i += 1
    (s0, z0), (s1, z1) = V[i], V[i + 1]
    if s1 - s0 < 1e-9:
        return z0
    return z0 + (z1 - z0) * (s - s0) / (s1 - s0)


# ---------------------------------------------------------------- desenho da tesoura
class Truss(object):
    """Pecas de uma tesoura no plano (s, z), ja cortadas umas nas outras."""

    def __init__(self):
        self.polys = []
        self.vao = 0.0
        self.altura = 0.0
        self.s_off = 0.0
        self.zmin = 0.0
        self.sig = u""


def _bar(p0, p1, h, ext):
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dz)
    ux, uz = dx / L, dz / L
    a = (p0[0] - ux * ext, p0[1] - uz * ext)
    b = (p1[0] + ux * ext, p1[1] + uz * ext)
    nx, nz = -uz * h / 2.0, ux * h / 2.0
    return [(a[0] + nx, a[1] + nz), (b[0] + nx, b[1] + nz), (b[0] - nx, b[1] - nz), (a[0] - nx, a[1] - nz)]


def _meet(low, z, s0, s1):
    """Primeiro s de s0 para s1 em que a face inferior da perna chega a cota z. s0 se ela ja
    esta acima; None se nunca chega."""
    if zat(low, s0) >= z:
        return s0
    step = (s1 - s0) / max(1, int(abs(s1 - s0) / (1 * CM)))
    a = s0
    while (step > 0 and a < s1) or (step < 0 and a > s1):
        b = a + step
        if zat(low, b) >= z:
            for _ in range(30):
                m = (a + b) / 2.0
                if zat(low, m) >= z:
                    b = m
                else:
                    a = m
            return b
        a = b
    return None


def design_truss(run, prm, zsup=None):
    """zsup(s): cota do topo da laje embaixo do ponto s (ou None). Com laje, o banzo inferior
    fica apoiado nela."""
    ht, h = prm.terca_h, prm.tes_h
    sA, sB = run[0][0], run[-1][1]
    left_eave = run[0][3] > 1e-3
    right_eave = run[-1][3] < -1e-3
    trim = prm.tes_b / 2.0 + 2 * MM
    if not left_eave:
        sA += trim
    if not right_eave:
        sB -= trim
    bl = prm.beiral if left_eave else 0.0
    br = prm.beiral if right_eave else 0.0
    if sB - sA < bl + br + 0.4 * M:
        return None
    top = [(p[2] - ht / max(p[4], 0.05), p[3]) for p in run]
    low_l = [(a - h * math.sqrt(1 + b * b), b) for a, b in top]
    up = poly_from_lines(top, sA, sB)
    low = poly_from_lines(low_l, sA, sB)
    ctr = poly_from_lines([(a - 0.5 * h * math.sqrt(1 + b * b), b) for a, b in top], sA, sB)
    sL, sR = sA + bl, sB - br
    zb = min(zat(ctr, sL), zat(ctr, sR))
    if zsup is not None:
        n = max(2, int((sR - sL) / (0.25 * M)) + 1)
        zs = [zsup(sL + (sR - sL) * k / float(n - 1)) for k in range(n)]
        zs = [z for z in zs if z is not None]
        if zs:
            zl = max(zs) + h / 2.0
            if zl < zb and zb - zl < 3.0 * M:
                zb = zl
    zbt = zb + h / 2.0
    nodes = [sL] + [p[0] for p in ctr[1:-1] if sL + 5 * CM < p[0] < sR - 5 * CM] + [sR]
    full = [nodes[0]]
    for s in nodes[1:]:
        n = max(1, int(math.ceil((s - full[-1]) / prm.painel - 1e-6)))
        s0 = full[-1]
        for k in range(1, n + 1):
            full.append(s0 + (s - s0) * k / float(n))
    hz = [zat(ctr, s) - zb for s in full]
    tr = Truss()
    tr.s_off = sL
    tr.vao = sR - sL
    big = max(z for s, z in up) + 1.0
    perna = [(s, z) for s, z in up] + [(s, z) for s, z in reversed(low)]
    bc = [(sL - h / 2.0, zb - h / 2.0), (sR + h / 2.0, zb - h / 2.0), (sR + h / 2.0, zbt), (sL - h / 2.0, zbt)]
    bc = clip(clip(bc, -1.0, 0.0, -sA), 1.0, 0.0, sB)
    if prm.embutido:
        # Telhado embutido (sem beiral): a linha (banzo inferior) vai inteira ate o final e a
        # perna e que e cortada, apoiada em cima da linha.
        perna = clip(perna, 0.0, -1.0, -zbt)
        if len(perna) >= 3:
            tr.polys.append(perna)
        tr.polys.append(bc)
        cl = cr = None
        bc = None
    else:
        tr.polys.append(perna)
    # Na ponta em que a perna desce ate o apoio, a linha (banzo inferior) para onde encontra a
    # perna: sem a cunha de madeira horizontal correndo por baixo dela ate o final.
    # So na tesoura inteira (beiral dos dois lados); na meia tesoura a linha vai ate o final.
    if bc is not None:
        cl = _meet(low, zbt, sL, sR) if (left_eave and right_eave) else None
        cr = _meet(low, zbt, sR, sL) if (left_eave and right_eave) else None
        if cl is not None and cr is not None and cr - cl > h:
            bc = clip(clip(bc, -1.0, 0.0, -cl), 1.0, 0.0, cr)
        tr.polys.append(below_lines(bc, low_l))
    vert = {}
    for i, s in enumerate(full):
        if zat(low, s) - zbt < h:
            continue
        s0, s1 = s - h / 2.0, s + h / 2.0
        if i == 0:
            s0, s1 = s, s + h
        elif i == len(full) - 1:
            s0, s1 = s - h, s
        pv = below_lines([(s0, zbt), (s1, zbt), (s1, big), (s0, big)], low_l)
        if len(pv) >= 3 and area(pv) > (1 * CM) ** 2:
            tr.polys.append(pv)
            vert[i] = (s0, s1)
    for i in range(len(full) - 1):
        h0, h1 = hz[i], hz[i + 1]
        if h1 > h0 + 1 * CM:
            if h0 < h:
                continue
            ib, it = i, i + 1
        elif h0 > h1 + 1 * CM:
            if h1 < h:
                continue
            ib, it = i + 1, i
        elif h0 > 2 * h:
            ib, it = i, i + 1
        else:
            continue
        if ib not in vert:
            # no ultimo painel, junto ao apoio, nao ha montante: a perna ja faz o papel da
            # diagonal (a peca viraria uma lasca colada embaixo da perna)
            continue
        sb, st = full[ib], full[it]
        pd = _bar((sb, zb), (st, zb + hz[it]), h, h)
        pd = clip(pd, 0.0, -1.0, -zbt)
        pd = below_lines(pd, low_l)
        d = 1.0 if st > sb else -1.0
        if ib in vert:
            edge = vert[ib][1] if d > 0 else vert[ib][0]
            pd = clip(pd, -d, 0.0, -d * edge)
        if it in vert:
            edge = vert[it][0] if d > 0 else vert[it][1]
            pd = clip(pd, d, 0.0, d * edge)
        pd = clip(clip(pd, -1.0, 0.0, -sL), 1.0, 0.0, sR)
        if len(pd) >= 3 and area(pd) > (1 * CM) ** 2:
            tr.polys.append(pd)
    tr.polys = [p for p in tr.polys if len(p) >= 3]
    tr.altura = big - 1.0 - (zb - h / 2.0)
    tr.zmin = min(z for p in tr.polys for s, z in p)
    key = u"|".join(u";".join(u"{:.0f},{:.0f}".format((s - sL) * 304.8, z * 304.8) for s, z in p) for p in tr.polys)
    key += u"|{:.0f}".format(prm.tes_b * 304.8)
    tr.sig = hashlib.md5(key.encode("utf-8")).hexdigest()[:5].upper()
    return tr


def face_axes(faces, girar):
    """Agrupa as aguas pela direcao da descida (a menos do sentido). Cada grupo recebe tesouras
    no plano dessa direcao, que apoiam as tercas daquelas aguas. Retorna [(D, [faces])]."""
    groups = []
    for rf in faces:
        if rf.nz > 0.9999:
            continue
        n = rf.normal
        if math.hypot(n[0], n[1]) < 1e-6:
            continue
        a = math.atan2(n[1], n[0]) % math.pi
        for g in groups:
            da = abs(g[0] - a)
            if min(da, math.pi - da) < math.radians(1.0):
                g[1].append(rf)
                break
        else:
            groups.append([a, [rf]])
    out = []
    for a, fs in groups:
        if girar:
            a += math.pi / 2.0
        out.append(((math.cos(a), math.sin(a)), fs))
    return out


def _cut_len(fs, O, P, D, q):
    return sum(r[-1][1] - r[0][0] for r in cut_pieces(fs, O, P, D, q))


def _dedupe(vals, tol):
    out = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def stations(fs, O, P, D, prm):
    """Posicoes das tesouras ao longo de P: uma em cada mudanca do contorno (cantos, recortes,
    encontro de cumeeira com espigao) e as intermediarias distribuidas trecho a trecho."""
    ps = [(p[0] - O[0]) * P[0] + (p[1] - O[1]) * P[1] for rf in fs for lp in rf.loops for p in lp]
    bps = _dedupe(ps, 1 * CM)
    if len(bps) < 2:
        return []
    lo, hi = bps[0], bps[-1]
    pos = []
    for a, b in zip(bps[:-1], bps[1:]):
        n = max(1, int(math.ceil((b - a) / prm.tes_esp - 1e-6)))
        pos += [a + (b - a) * i / float(n) for i in range(n + 1)]
    d = prm.tes_b / 2.0 + 2 * MM
    ends = max(prm.beiral, d)
    out = []
    for p in _dedupe(pos, 5 * CM):
        if abs(p - lo) < 1 * CM:
            if prm.extremidades:
                out.append(lo + ends)
        elif abs(p - hi) < 1 * CM:
            if prm.extremidades:
                out.append(hi - ends)
        elif any(abs(p - bp) < 1 * CM for bp in bps):
            out.append(max((p - d, p + d), key=lambda q: _cut_len(fs, O, P, D, q)))
        else:
            out.append(p)
    return _dedupe(out, 3 * CM)


def plan_trusses(faces, prm, tris=None):
    """Lista [(Truss, uk, P, D, O)]: P = direcao em que as tesouras se repetem, D = plano da tesoura.
    tris = triangulos do topo das lajes embaixo (tesouras apoiadas nelas)."""
    out = []
    O = faces[0].loops[0][0]
    for D, fs in face_axes(faces, prm.girar):
        P = (-D[1], D[0])
        for uk in stations(fs, O, P, D, prm):
            zsup = None
            if tris:
                bx, by = O[0] + uk * P[0], O[1] + uk * P[1]
                zsup = (lambda bx, by, D: lambda s: z_slab(tris, bx + s * D[0], by + s * D[1]))(bx, by, D)
            for run in cut_pieces(fs, O, P, D, uk):
                tr = design_truss(run, prm, zsup)
                if tr is not None:
                    out.append((tr, uk, P, D, O))
    return out


# ---------------------------------------------------------------- laje embaixo
def slab_tris(doc, roof, faces):
    xs = [p[0] for rf in faces for t in rf.tris for p in t]
    ys = [p[1] for rf in faces for t in rf.tris for p in t]
    zs = [p[2] for rf in faces for t in rf.tris for p in t]
    x0, x1, y0, y1, z0 = min(xs), max(xs), min(ys), max(ys), min(zs)
    tris = []
    for fl in DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_Floors).WhereElementIsNotElementType():
        if not isinstance(fl, DB.Floor):
            continue
        bb = fl.get_BoundingBox(None)
        if bb is None or bb.Max.X < x0 or bb.Min.X > x1 or bb.Max.Y < y0 or bb.Min.Y > y1:
            continue
        if bb.Max.Z < z0 - 3.0 * M or bb.Max.Z > max(zs):
            continue
        try:
            refs = DB.HostObjectUtils.GetTopFaces(fl)
        except Exception:
            continue
        for r in refs:
            f = fl.GetGeometryObjectFromReference(r)
            if f is None:
                continue
            mesh = f.Triangulate()
            for k in range(mesh.NumTriangles):
                t = mesh.get_Triangle(k)
                tris.append(tuple((t.get_Vertex(j).X, t.get_Vertex(j).Y, t.get_Vertex(j).Z) for j in range(3)))
    return tris


def z_slab(tris, x, y):
    best = None
    for a, b, c in tris:
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
        l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
        l3 = 1 - l1 - l2
        if l1 >= -1e-9 and l2 >= -1e-9 and l3 >= -1e-9:
            z = l1 * a[2] + l2 * b[2] + l3 * c[2]
            if best is None or z > best:
                best = z
    return best


def needed_lift(plans, tris):
    """Quanto o telhado precisa subir para nenhuma tesoura entrar na laje."""
    if not tris:
        return 0.0
    lift = 0.0
    step = 0.25 * M
    for tr, uk, u, v, O in plans:
        for poly in tr.polys:
            for i in range(len(poly)):
                p, q = poly[i], poly[(i + 1) % len(poly)]
                n = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / step))
                for k in range(n + 1):
                    s = p[0] + (q[0] - p[0]) * k / float(n)
                    z = p[1] + (q[1] - p[1]) * k / float(n)
                    x = O[0] + uk * u[0] + s * v[0]
                    y = O[1] + uk * u[1] + s * v[1]
                    zt = z_slab(tris, x, y)
                    if zt is not None and z < zt and z > zt - 2.0 * M:
                        lift = max(lift, zt - z)
    return lift


# ---------------------------------------------------------------- familias (tesoura e painel vazio)
def find_template(app, names):
    base = app.FamilyTemplatePath or u""
    dirs = [base]
    parent = os.path.dirname(base.rstrip(u"\\/"))
    if os.path.isdir(parent):
        dirs += [os.path.join(parent, d) for d in os.listdir(parent)]
    for nm in names:
        for d in dirs:
            p = os.path.join(d, nm)
            if os.path.isfile(p):
                return p
    raise Exception(u"N\u00e3o achei o template de fam\u00edlia '{}' em {}".format(names[0], base))


def _loop(pts):
    loop = DB.CurveLoop()
    P = [DB.XYZ(x, y, z) for x, y, z in pts]
    clean = [P[0]]
    for p in P[1:]:
        if p.DistanceTo(clean[-1]) > 0.9 * MM:
            clean.append(p)
    while len(clean) > 2 and clean[-1].DistanceTo(clean[0]) <= 0.9 * MM:
        clean.pop()
    for i in range(len(clean)):
        loop.Append(DB.Line.CreateBound(clean[i], clean[(i + 1) % len(clean)]))
    return loop


def _extrude(poly_sz, b):
    loops = List[DB.CurveLoop]()
    loops.Add(_loop([(s, -b / 2.0, z) for s, z in poly_sz]))
    return DB.GeometryCreationUtilities.CreateExtrusionGeometry(loops, DB.XYZ.BasisY, b)


def truss_solids(tr, b, zref):
    out = []
    for poly in tr.polys:
        try:
            out.append(_extrude([(s - tr.s_off, z - zref) for s, z in poly], b))
        except Exception:
            pass
    return out


class _LoadOpts(DB.IFamilyLoadOptions):
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = True
        return True

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source.Value = DB.FamilySource.Family
        overwriteParameterValues.Value = True
        return True


def _save_load(doc, fdoc, name):
    folder = os.path.join(tempfile.gettempdir(), u"Telhado_familias")
    if not os.path.isdir(folder):
        os.makedirs(folder)
    so = DB.SaveAsOptions()
    so.OverwriteExistingFile = True
    try:
        fdoc.SaveAs(os.path.join(folder, name + u".rfa"), so)
    except Exception:
        pass
    fam = fdoc.LoadFamily(doc, _LoadOpts())
    return fam


def _rename(doc, fam, name, tname=None):
    if fam is None:
        return
    if fam.Name == name and tname is None:
        return
    t = DB.Transaction(doc, u"Renomear fam\u00edlia")
    t.Start()
    if fam.Name != name:
        fam.Name = name
    if tname:
        for sid in fam.GetFamilySymbolIds():
            s = doc.GetElement(sid)
            if name_of(s) != tname:
                s.Name = tname
    t.Commit()


def truss_family_name(tr, prm):
    return u"{}v\u00e3o {} m - {}x{} - {}".format(FAM_PREFIX, fmt(tr.vao), fmt_cm(prm.tes_b), fmt_cm(prm.tes_h), tr.sig)


def build_truss_family(doc, tr, prm, zref):
    """Gera a familia da tesoura e carrega no projeto. Nao pode haver transacao aberta em doc."""
    name = truss_family_name(tr, prm)
    app = doc.Application
    fdoc = app.NewFamilyDocument(find_template(app, [u"Modelo gen\u00e9rico m\u00e9trico.rft", u"Metric Generic Model.rft"]))
    try:
        t = DB.Transaction(fdoc, u"Tesoura")
        t.Start()
        mid = material(fdoc, MAT_MADEIRA, (170, 122, 74))
        for s in truss_solids(tr, prm.tes_b, zref):
            ff = DB.FreeFormElement.Create(fdoc, s)
            p = ff.get_Parameter(DB.BuiltInParameter.MATERIAL_ID_PARAM)
            if p and not p.IsReadOnly:
                p.Set(mid)
        fm = fdoc.FamilyManager
        tname = u"{}x{} cm".format(fmt_cm(prm.tes_b), fmt_cm(prm.tes_h))
        if fm.CurrentType is None:
            fm.NewType(tname)
        else:
            fm.RenameCurrentType(tname)
        fp = fm.get_Parameter(DB.BuiltInParameter.ALL_MODEL_DESCRIPTION)
        if fp:
            fm.Set(fp, u"Tesoura de madeira - v\u00e3o {} m, altura {} m, se\u00e7\u00e3o {}x{} cm".format(
                fmt(tr.vao), fmt(tr.altura), fmt_cm(prm.tes_b), fmt_cm(prm.tes_h)))
        t.Commit()
        fam = _save_load(doc, fdoc, name)
    finally:
        fdoc.Close(False)
    _rename(doc, fam, name)
    return fam


def empty_panel_symbol(doc):
    """Familia de painel de parede cortina sem geometria (painel vazio). Sem transacao aberta."""
    fam = find_family(doc, FAM_VAZIO)
    if fam is None:
        app = doc.Application
        fdoc = app.NewFamilyDocument(find_template(app, [u"Painel de parede cortina m\u00e9trico.rft",
                                                         u"Metric Curtain Wall Panel.rft"]))
        try:
            fam = _save_load(doc, fdoc, FAM_VAZIO)
        finally:
            fdoc.Close(False)
        _rename(doc, fam, FAM_VAZIO, u"Vazio")
    sym = doc.GetElement(list(fam.GetFamilySymbolIds())[0])
    if not sym.IsActive:
        t = DB.Transaction(doc, u"Ativar painel vazio")
        t.Start()
        sym.Activate()
        t.Commit()
    return sym


# ---------------------------------------------------------------- tercas (vidraca inclinada)
def rect_mullion_base(doc):
    for m in DB.FilteredElementCollector(doc).OfClass(DB.MullionType):
        if m.get_Parameter(DB.BuiltInParameter.RECT_MULLION_THICK) is not None:
            return m
    raise Exception(u"O projeto n\u00e3o tem nenhum tipo de 'Montante retangular' para gerar as ter\u00e7as.")


def terca_type(doc, prm):
    name = u"Ter\u00e7a {}x{} cm".format(fmt_cm(prm.terca_b), fmt_cm(prm.terca_h))
    mt = by_name(doc, DB.MullionType, name, lambda e: e.get_Parameter(DB.BuiltInParameter.RECT_MULLION_THICK) is not None)
    if mt is None:
        mt = rect_mullion_base(doc).Duplicate(name)
    set_p(mt, DB.BuiltInParameter.RECT_MULLION_THICK, prm.terca_h)
    set_p(mt, DB.BuiltInParameter.RECT_MULLION_WIDTH1, prm.terca_b / 2.0)
    set_p(mt, DB.BuiltInParameter.RECT_MULLION_WIDTH2, prm.terca_b / 2.0)
    set_p(mt, DB.BuiltInParameter.MULLION_OFFSET, -prm.terca_h / 2.0)
    set_p(mt, DB.BuiltInParameter.MATERIAL_ID_PARAM, material(doc, MAT_MADEIRA, (170, 122, 74)))
    return mt


def hidden_panel(doc, prm):
    """Painel de sistema fino e transparente, escondido no meio das tercas (so nas celulas nao
    retangulares, onde o Revit nao aceita a familia de painel vazio)."""
    pt = by_name(doc, DB.PanelType, PANEL_OCULTO)
    if pt is None:
        base = None
        for p in DB.FilteredElementCollector(doc).OfClass(DB.PanelType):
            if p.get_Parameter(DB.BuiltInParameter.CURTAIN_WALL_SYSPANEL_THICKNESS) is not None:
                base = p
                break
        if base is None:
            raise Exception(u"O projeto n\u00e3o tem nenhum 'Painel do sistema'.")
        pt = base.Duplicate(PANEL_OCULTO)
    set_p(pt, DB.BuiltInParameter.CURTAIN_WALL_SYSPANEL_THICKNESS, 0.0)
    set_p(pt, DB.BuiltInParameter.CURTAIN_WALL_SYSPANEL_OFFSET, -1 * MM)
    set_p(pt, DB.BuiltInParameter.MATERIAL_ID_PARAM, material(doc, MAT_OCULTO, (200, 200, 200), 100))
    return pt


def glazing_type(doc, prm, panel_id):
    base = None
    for t in DB.FilteredElementCollector(doc).OfClass(DB.RoofType):
        if is_glazing(t):
            base = t
            break
    if base is None:
        raise Exception(u"O projeto n\u00e3o tem o tipo de sistema 'Vidra\u00e7a inclinada'.")
    name = u"Ter\u00e7as {}x{} a cada {} m{}".format(
        fmt_cm(prm.terca_b), fmt_cm(prm.terca_h), fmt(prm.terca_esp), u"" if prm.terca_max else u" (fixo)")
    gt = by_name(doc, DB.RoofType, name, is_glazing)
    if gt is None:
        gt = base.Duplicate(name)
    mt = terca_type(doc, prm)
    nada = DB.ElementId.InvalidElementId
    B = DB.BuiltInParameter
    set_p(gt, B.AUTO_PANEL, panel_id)
    set_p(gt, B.SPACING_LAYOUT_1, 0)
    set_p(gt, B.SPACING_LAYOUT_2, 3 if prm.terca_max else 1)
    set_p(gt, B.SPACING_LENGTH_2, prm.terca_esp)
    for bip in (B.AUTO_MULLION_INTERIOR_GRID1, B.AUTO_MULLION_BORDER1_GRID1, B.AUTO_MULLION_BORDER2_GRID1):
        set_p(gt, bip, nada)
    set_p(gt, B.AUTO_MULLION_INTERIOR_GRID2, mt.Id)
    for bip in (B.AUTO_MULLION_BORDER1_GRID2, B.AUTO_MULLION_BORDER2_GRID2):
        set_p(gt, bip, mt.Id if prm.terca_bordas else nada)
    return gt


def _cell_pts(cell):
    pts = []
    for arr in cell.CurveLoops:
        for c in arr:
            pts.append(c.GetEndPoint(0))
    return pts


def _is_rect(pts):
    if len(pts) != 4:
        return False
    for i in range(4):
        a = pts[i - 1] - pts[i]
        b = pts[(i + 1) % 4] - pts[i]
        if a.GetLength() < 1e-6 or b.GetLength() < 1e-6:
            return False
        if abs(a.Normalize().DotProduct(b.Normalize())) > 1e-3:
            return False
    return True


def split_cells(doc, roof):
    """Passa linhas de grade (sem montante) ao longo da agua pelos cantos das celulas nao
    retangulares (recortes do perimetro, espigoes), para sobrar o minimo de celula nao retangular."""
    n = 0
    for cg in roof.CurtainGrids:
        pts = []
        for cell in cg.GetCurtainCells():
            cp = _cell_pts(cell)
            if len(cp) >= 3 and not _is_rect(cp):
                nv = (cp[1] - cp[0]).CrossProduct(cp[2] - cp[0])
                h = DB.XYZ(nv.X, nv.Y, 0)
                h = h.Normalize() if h.GetLength() > 1e-9 else DB.XYZ.BasisX
                pts.extend([(p, h) for p in cp])
        done = []
        for p, h in pts:
            if any(p.DistanceTo(q) < 1 * CM for q in done):
                continue
            done.append(p)
            for k in (0.0, 2 * CM, -2 * CM):
                try:
                    cg.AddGridLine(False, p + h * k, False)
                    n += 1
                    break
                except Exception:
                    pass
    if n:
        doc.Regenerate()
    return n


def empty_rect_panels(doc, roof, sym):
    """Troca os paineis retangulares pela familia de painel vazio."""
    n = 0
    for cg in roof.CurtainGrids:
        for pid in cg.GetPanelIds():
            p = doc.GetElement(pid)
            if not isinstance(p, DB.Panel):
                continue
            w = p.get_Parameter(DB.BuiltInParameter.CURTAIN_WALL_PANELS_WIDTH)
            h = p.get_Parameter(DB.BuiltInParameter.CURTAIN_WALL_PANELS_HEIGHT)
            a = p.get_Parameter(DB.BuiltInParameter.HOST_AREA_COMPUTED)
            if not (w and h and a) or a.AsDouble() <= 0:
                continue
            if abs(w.AsDouble() * h.AsDouble() - a.AsDouble()) > 0.01 * a.AsDouble():
                continue
            try:
                if p.Pinned:
                    p.Pinned = False
                p.ChangeTypeId(sym.Id)
                n += 1
            except Exception:
                pass
    return n


# ---------------------------------------------------------------- telhas (ondas do fabricante)
def wave_bottom(tl, x):
    """Altura da face de baixo da telha na posicao x (0 = vale)."""
    p = tl.passo
    if tl.perfil == "onda":
        A = tl.altura - tl.esp
        return A / 2.0 * (1 - math.cos(2 * math.pi * x / p))
    return 0.0


def profile_pts(tl, x0, x1):
    """Contorno (x, z) da secao da telha de x0 a x1. Vale com face de baixo em z = 0."""
    p = tl.passo
    if tl.perfil == "onda":
        n = int(math.ceil((x1 - x0) / p * 12))
        xs = [x0 + (x1 - x0) * k / float(n) for k in range(n + 1)]
        A = tl.altura - tl.esp
        bot = [(x, A / 2.0 * (1 - math.cos(2 * math.pi * x / p))) for x in xs]
        top = [(x, z + tl.esp) for x, z in bot]
        return top + list(reversed(bot))
    crest, web = 35 * MM, 25 * MM
    vale = p - crest - 2 * web
    H = tl.altura

    def trap(x):
        r = x % p
        if r < vale / 2.0:
            return 0.0
        r -= vale / 2.0
        if r < web:
            return H * r / web
        r -= web
        if r < crest:
            return H
        r -= crest
        if r < web:
            return H * (1 - r / web)
        return 0.0
    keys = [0.0, vale / 2.0, vale / 2.0 + web, vale / 2.0 + web + crest, vale / 2.0 + 2 * web + crest]
    xs = [x0]
    k0 = int(math.floor(x0 / p)) - 1
    k1 = int(math.ceil(x1 / p)) + 1
    for k in range(k0, k1 + 1):
        for kx in keys:
            x = k * p + kx
            if x0 < x < x1:
                xs.append(x)
    xs.append(x1)
    xs = sorted(set(round(x, 9) for x in xs))
    if tl.perfil == "sand":
        top = [(x, tl.esp + trap(x)) for x in xs]
        return top + [(x1, 0.0), (x0, 0.0)]
    bot = [(x, trap(x)) for x in xs]
    top = [(x, z + tl.esp) for x, z in bot]
    return top + list(reversed(bot))


def _norm(v):
    L = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return (v[0] / L, v[1] / L, v[2] / L)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def face_frame(rf):
    n = rf.normal
    dh = (n[0], n[1], 0.0)
    if math.hypot(dh[0], dh[1]) < 1e-6:
        e = (1.0, 0.0, 0.0)
        d = _norm(_cross(n, e))
        return n, e, d
    dh = _norm(dh)
    k = _dot(dh, n)
    d = _norm((dh[0] - n[0] * k, dh[1] - n[1] * k, dh[2] - n[2] * k))
    e = _norm(_cross(n, d))
    return n, e, d


def _local(rf, e, d, p):
    O = rf.origin
    r = (p[0] - O[0], p[1] - O[1], p[2] - O[2])
    return _dot(r, e), _dot(r, d)


def extend_eave(poly, t1, av):
    """Empurra a borda baixa (t = t1) do contorno local [(x, t)] em 'av' no sentido da descida,
    seguindo a direcao das bordas vizinhas (oitao, espigao)."""
    # Toda borda horizontal com a agua acima dela (beiral principal e beirais de recortes, mais
    # altos que o principal) avanca 'av'; os vertices seguem as bordas vizinhas.
    if av <= 0:
        return poly
    n = len(poly)
    sa = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
    ccw = sa > 0
    off = []
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        dx = q[0] - p[0]
        eave = abs(q[1] - p[1]) < 1 * MM and abs(dx) > 1 * MM and ((dx < 0) if ccw else (dx > 0))
        off.append(av if eave else 0.0)
    out = []
    for i in range(n):
        j = i - 1
        a0, a1 = poly[j], poly[i]
        b0, b1 = poly[i], poly[(i + 1) % n]
        oa, ob = off[j], off[i]
        if oa == 0.0 and ob == 0.0:
            out.append(poly[i])
            continue
        # reta A: a0->a1 deslocada oa em t; reta B: b0->b1 deslocada ob em t
        ax, at = a1[0] - a0[0], a1[1] - a0[1]
        bx, bt = b1[0] - b0[0], b1[1] - b0[1]
        den = ax * bt - at * bx
        if abs(den) < 1e-9:
            out.append((poly[i][0], poly[i][1] + max(oa, ob)))
            continue
        px, pt = a0[0], a0[1] + oa
        qx, qt = b0[0], b0[1] + ob
        k = ((qx - px) * bt - (qt - pt) * bx) / den
        out.append((px + ax * k, pt + at * k))
    return out


def _wave_extrusion(tl, x0, x1, W, d, comp, opts):
    """Extrusao da telha ondulada com as faces de cima e de baixo em spline (uma face cada)."""
    p = tl.passo
    A = tl.altura - tl.esp
    n = max(4, int(math.ceil((x1 - x0) / p * 8)))
    xs = [x0 + (x1 - x0) * k / float(n) for k in range(n + 1)]
    bot = [W(x, A / 2.0 * (1 - math.cos(2 * math.pi * x / p))) for x in xs]
    top = [W(x, A / 2.0 * (1 - math.cos(2 * math.pi * x / p)) + tl.esp) for x in xs]
    lt = List[DB.XYZ]()
    for q in top:
        lt.Add(q)
    lb = List[DB.XYZ]()
    for q in reversed(bot):
        lb.Add(q)
    loop = DB.CurveLoop()
    loop.Append(DB.HermiteSpline.Create(lt, False))
    loop.Append(DB.Line.CreateBound(top[-1], bot[-1]))
    loop.Append(DB.HermiteSpline.Create(lb, False))
    loop.Append(DB.Line.CreateBound(bot[0], top[0]))
    loops = List[DB.CurveLoop]()
    loops.Add(loop)
    return DB.GeometryCreationUtilities.CreateExtrusionGeometry(loops, DB.XYZ(d[0], d[1], d[2]), comp, opts)


def tile_solid(rf, tl, mat_id, av=0.0):
    """Solido da telha de uma agua: extrusao do perfil ao longo da descida, recortada no contorno.
    'av' = avanco da telha alem da borda baixa da agua."""
    n, e, d = face_frame(rf)
    O = rf.origin
    pts = [p for lp in rf.loops for p in lp]
    loc = [[_local(rf, e, d, p) for p in lp] for lp in rf.loops]
    t1 = max(t for lp in loc for x, t in lp)
    loc[0] = extend_eave(loc[0], t1, av)
    xs = [x for lp in loc for x, t in lp]
    ts = [t for lp in loc for x, t in lp]
    x0, x1, t0, t1 = min(xs), max(xs), min(ts), max(ts)
    outer = loc[0]
    rect = len(loc) == 1 and len(outer) == 4 and all(
        min(abs(x - xv) for xv in (x0, x1)) < 1 * MM and min(abs(t - tv) for tv in (t0, t1)) < 1 * MM
        for x, t in outer)
    m = 0.0 if rect else 0.05 * M
    prof = profile_pts(tl, x0 - m, x1 + m)

    def W(x, z, t):
        return DB.XYZ(O[0] + e[0] * x + n[0] * z + d[0] * t,
                      O[1] + e[1] * x + n[1] * z + d[1] * t,
                      O[2] + e[2] * x + n[2] * z + d[2] * t)
    opts = DB.SolidOptions(mat_id, DB.ElementId.InvalidElementId)
    comp = (t1 - t0) + 2 * m
    largura = (x1 - x0) + 2 * m

    def onda_spline():
        # Onda como UMA curva suave (spline): a face de cima vira uma superficie so, sem as
        # dezenas de arestas de cada onda que deixavam a planta baixa toda preta.
        return _wave_extrusion(tl, x0 - m, x1 + m, lambda x, z: W(x, z, t0 - m), d, comp, opts)

    def onda_linhas():
        loop = DB.CurveLoop()
        P = [W(x, z, t0 - m) for x, z in prof]
        clean = [P[0]]
        for p in P[1:]:
            if p.DistanceTo(clean[-1]) > 0.9 * MM:
                clean.append(p)
        while clean[-1].DistanceTo(clean[0]) <= 0.9 * MM:
            clean.pop()
        for i in range(len(clean)):
            loop.Append(DB.Line.CreateBound(clean[i], clean[(i + 1) % len(clean)]))
        loops = List[DB.CurveLoop]()
        loops.Add(loop)
        return DB.GeometryCreationUtilities.CreateExtrusionGeometry(loops, DB.XYZ(d[0], d[1], d[2]), comp, opts)

    metodos = ([onda_spline] if tl.perfil == "onda" else []) + [onda_linhas]
    if rect:
        for f in metodos:
            try:
                return f()
            except Exception:
                pass
        return None

    # Agua com recorte: a telha e cortada no contorno. O corte (booleana do Revit) as vezes
    # falha ou devolve lixo; por isso o resultado e CONFERIDO pela area do contorno e, se nao
    # bater, tenta outro jeito. A telha nunca pode sair do perimetro do telhado.
    a_loc = abs(_area2(loc[0])) - sum(abs(_area2(lp)) for lp in loc[1:])
    def prisma_normal():
        # corte perpendicular a agua: o mais confiavel com a onda em spline
        pl = List[DB.CurveLoop]()
        for lp in loc:
            pl.Add(_loop([(q.X, q.Y, q.Z) for q in [W(x, -1.0, t) for x, t in lp]]))
        return DB.GeometryCreationUtilities.CreateExtrusionGeometry(pl, DB.XYZ(n[0], n[1], n[2]), 2.0, opts)

    def prisma_vertical():
        zs = [p[2] for p in pts]
        zlo, zhi = min(zs) - 2.0, max(zs) + 1.0
        pl = List[DB.CurveLoop]()
        for lp in loc:
            P3 = [W(x, 0.0, t) for x, t in lp]
            pl.Add(_loop([(p.X, p.Y, zlo) for p in P3]))
        return DB.GeometryCreationUtilities.CreateExtrusionGeometry(pl, DB.XYZ.BasisZ, zhi - zlo, opts)

    for f in metodos:
        try:
            sol = f()
        except Exception:
            continue
        esperado = sol.Volume * a_loc / (largura * comp)
        for prisma in (prisma_normal, prisma_vertical):
            try:
                res = _intersect(sol, prisma())
                if res is not None and abs(res.Volume - esperado) <= 0.03 * esperado:
                    return res
            except Exception:
                pass
    # Ultimo recurso: placa lisa exatamente no contorno da agua (sem ondas), nunca fora dele.
    try:
        A = tl.altura - tl.esp
        fl = List[DB.CurveLoop]()
        for lp in loc:
            fl.Add(_loop([(q.X, q.Y, q.Z) for q in [W(x, A / 2.0, t) for x, t in lp]]))
        return DB.GeometryCreationUtilities.CreateExtrusionGeometry(fl, DB.XYZ(n[0], n[1], n[2]), tl.esp, opts)
    except Exception:
        return None


def _intersect(a, b):
    return DB.BooleanOperationsUtils.ExecuteBooleanOperation(a, b, DB.BooleanOperationsType.Intersect)


def _area2(lp):
    """Area com sinal de um contorno [(x, t)]."""
    k = len(lp)
    return sum(lp[i][0] * lp[(i + 1) % k][1] - lp[(i + 1) % k][0] * lp[i][1] for i in range(k)) / 2.0


def tile_count(rf, tl):
    """(comprimento da telha, quantidade) aproximada para a agua."""
    n, e, d = face_frame(rf)
    O = rf.origin
    pts = [p for lp in rf.loops for p in lp]
    ts = [_dot((p[0] - O[0], p[1] - O[1], p[2] - O[2]), d) for p in pts]
    Ls = max(ts) - min(ts)
    if Ls <= 0:
        return None
    if tl.comps is None:
        rows, comp = 1, Ls
    else:
        rows, comp = 1, None
        while comp is None and rows < 50:
            need = (Ls + (rows - 1) * tl.recob) / rows
            ok = [c for c in tl.comps if c >= need - 1 * MM]
            if ok:
                comp = min(ok)
            else:
                rows += 1
    cols = int(math.ceil(rf.area / (Ls * tl.util) - 1e-6))
    return comp, rows * cols


def _shape(doc, sols, name, tag):
    cat = DB.ElementId(DB.BuiltInCategory.OST_Roofs)
    if not DB.DirectShape.IsValidCategoryId(cat, doc):
        cat = DB.ElementId(DB.BuiltInCategory.OST_GenericModel)
    ds = DB.DirectShape.CreateElement(doc, cat)
    ds.SetShape(sols)
    ds.SetName(name)
    set_p(ds, DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS, tag)
    return ds


def build_tiles(doc, roof, faces, tl, tag, av=0.0):
    mat = material(doc, u"Telha - " + tl.nome, tl.cor)
    sols = List[DB.GeometryObject]()
    qty = {}
    for rf in faces:
        if rf.nz > 0.9999:
            continue
        try:
            s = tile_solid(rf, tl, mat, av)
        except Exception:
            try:
                s = tile_solid(rf, tl, mat, 0.0)
            except Exception:
                s = None
        if s is not None and s.Volume > 1e-9:
            sols.Add(s)
        c = tile_count(rf, tl)
        if c:
            key = round(c[0] * 0.3048, 2)
            qty[key] = qty.get(key, 0) + c[1]
    if sols.Count == 0:
        return None, qty
    return _shape(doc, sols, u"Telha " + tl.nome, tag), qty


def _segs(rf):
    out = []
    for lp in rf.loops:
        for i in range(len(lp)):
            out.append((lp[i], lp[(i + 1) % len(lp)]))
    return out


def _close(p, q, tol):
    return abs(p[0] - q[0]) < tol and abs(p[1] - q[1]) < tol and abs(p[2] - q[2]) < tol


def _centroid(rf):
    pts = [p for p in rf.loops[0]]
    return tuple(sum(p[k] for p in pts) / len(pts) for k in range(3))


def ridge_edges(faces):
    """Cumeeiras e espigoes: arestas comuns a duas aguas que ficam acima das duas.
    Retorna [(p0, p1, faceA, faceB)]."""
    sl = [rf for rf in faces if rf.nz < 0.9999]
    out = []
    tol = 2 * MM
    for i in range(len(sl)):
        for j in range(i + 1, len(sl)):
            A, B = sl[i], sl[j]
            for a0, a1 in _segs(A):
                for b0, b1 in _segs(B):
                    if not ((_close(a0, b1, tol) and _close(a1, b0, tol)) or (_close(a0, b0, tol) and _close(a1, b1, tol))):
                        continue
                    L = math.sqrt(sum((a1[k] - a0[k]) ** 2 for k in range(3)))
                    if L < 5 * CM:
                        continue
                    if all(_into(F, a0, a1)[2] < -1e-3 for F in (A, B)):
                        out.append((a0, a1, A, B))
    return out


def _into(rf, p0, p1):
    """Direcao no plano da agua, perpendicular a aresta, apontando para dentro da agua."""
    ed = _norm(tuple(p1[k] - p0[k] for k in range(3)))
    w = _norm(_cross(ed, rf.normal))
    c = _centroid(rf)
    if _dot(w, tuple(c[k] - p0[k] for k in range(3))) < 0:
        w = (-w[0], -w[1], -w[2])
    return w


def cap_solid(p0, p1, A, B, tl, H, mat_id):
    """Peca de cumeeira (duas abas sobre as ondas) ao longo da aresta p0-p1."""
    nA, nB = A.normal, B.normal
    wA, wB = _into(A, p0, p1), _into(B, p0, p1)
    c = 1.0 + _dot(nA, nB)
    bis = tuple((nA[k] + nB[k]) / c for k in range(3))
    t = tl.cap_esp

    def P(h, w, s):
        return DB.XYZ(p0[0] + bis[0] * h + w[0] * s, p0[1] + bis[1] * h + w[1] * s, p0[2] + bis[2] * h + w[2] * s)
    pts = [P(H, wA, tl.cap_aba), P(H, wA, 0), P(H, wB, tl.cap_aba),
           P(H + t, wB, tl.cap_aba), P(H + t, wB, 0), P(H + t, wA, tl.cap_aba)]
    pts = [pts[0], pts[1], pts[2], pts[3], pts[4], pts[5]]
    loop = DB.CurveLoop()
    for i in range(len(pts)):
        loop.Append(DB.Line.CreateBound(pts[i], pts[(i + 1) % len(pts)]))
    loops = List[DB.CurveLoop]()
    loops.Add(loop)
    ed = tuple(p1[k] - p0[k] for k in range(3))
    L = math.sqrt(sum(v * v for v in ed))
    opts = DB.SolidOptions(mat_id, DB.ElementId.InvalidElementId)
    return DB.GeometryCreationUtilities.CreateExtrusionGeometry(loops, DB.XYZ(ed[0] / L, ed[1] / L, ed[2] / L), L, opts), L


def build_caps(doc, faces, tl, tag):
    mat = material(doc, u"Telha - " + tl.nome, tl.cor)
    sols = List[DB.GeometryObject]()
    total = 0.0
    pecas = 0
    for p0, p1, A, B in ridge_edges(faces):
        try:
            s, L = cap_solid(p0, p1, A, B, tl, tl.topo(), mat)
        except Exception:
            continue
        sols.Add(s)
        total += L
        pecas += int(math.ceil(L / tl.cap_util - 1e-6))
    if sols.Count == 0:
        return None, 0.0, 0
    return _shape(doc, sols, u"Cumeeira " + tl.nome, tag), total, pecas


# ---------------------------------------------------------------- dados (parametros)
# Parametros compartilhados com GUID fixo: o mesmo parametro em qualquer projeto, pronto para
# tabela. (chave, nome, tipo, guid, categorias)
_R = DB.BuiltInCategory.OST_Roofs
_G = DB.BuiltInCategory.OST_GenericModel
DADOS = [
    ("area", u"\u00c1rea do telhado", "area", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f01", (_R,)),
    ("area_planta", u"\u00c1rea em planta", "area", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f02", (_R,)),
    ("inclinacao", u"Inclina\u00e7\u00e3o do telhado", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f03", (_R,)),
    ("telha", u"Tipo de telha", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f04", (_R,)),
    ("qtd_telhas", u"Quantidade de telhas", "int", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f05", (_R,)),
    ("telhas_comp", u"Telhas por comprimento", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f06", (_R,)),
    ("cumeeira", u"Comprimento da cumeeira", "length", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f07", (_R,)),
    ("pecas_cumeeira", u"Pe\u00e7as de cumeeira", "int", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f08", (_R,)),
    ("terca_sec", u"Se\u00e7\u00e3o das ter\u00e7as", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f09", (_R,)),
    ("terca_comp", u"Comprimento das ter\u00e7as", "length", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0a", (_R,)),
    ("qtd_tesouras", u"Quantidade de tesouras", "int", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0b", (_R,)),
    ("tes_vao", u"V\u00e3o da tesoura", "length", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0c", (_G,)),
    ("tes_altura", u"Altura da tesoura", "length", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0d", (_G,)),
    ("tes_sec", u"Se\u00e7\u00e3o da tesoura", "text", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0e", (_G,)),
    ("tes_volume", u"Volume de madeira", "volume", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0f", (_G,)),
    ("rufo_comp", u"Comprimento dos rufos", "length", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f10", (_R,)),
    ("rufo_metragem", u"Metragem do rufo", "length", "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f11", (_G,)),
] + tq.dados_defs()


def _spec(kind):
    return {"area": DB.SpecTypeId.Area, "length": DB.SpecTypeId.Length, "volume": DB.SpecTypeId.Volume,
            "int": DB.SpecTypeId.Int.Integer, "text": DB.SpecTypeId.String.Text}[kind]


def _guid(g):
    from System import Guid
    return Guid(g)


def ensure_params(doc):
    """Cria/vincula os parametros de dados. Precisa de transacao aberta."""
    app = doc.Application
    falta = [d for d in DADOS if DB.SharedParameterElement.Lookup(doc, _guid(d[3])) is None]
    if falta:
        old = app.SharedParametersFilename
        path = os.path.join(tempfile.gettempdir(), u"Telhado_parametros.txt")
        with open(path, "w"):
            pass
        try:
            app.SharedParametersFilename = path
            grp = app.OpenSharedParameterFile().Groups.Create(u"Telhado")
            for key, nome, kind, g, cats in falta:
                op = DB.ExternalDefinitionCreationOptions(nome, _spec(kind))
                op.GUID = _guid(g)
                df = grp.Definitions.Create(op)
                cs = app.Create.NewCategorySet()
                for c in cats:
                    cs.Insert(DB.Category.GetCategory(doc, c))
                doc.ParameterBindings.Insert(df, app.Create.NewInstanceBinding(cs), DB.GroupTypeId.Data)
        finally:
            try:
                app.SharedParametersFilename = old or u""
            except Exception:
                pass
    # parametro ja existente mas sem a categoria (ex.: alguem tirou do vinculo)
    for key, nome, kind, g, cats in DADOS:
        spe = DB.SharedParameterElement.Lookup(doc, _guid(g))
        if spe is None:
            continue
        df = spe.GetDefinition()
        b = doc.ParameterBindings.get_Item(df)
        if b is None:
            cs = app.Create.NewCategorySet()
            for c in cats:
                cs.Insert(DB.Category.GetCategory(doc, c))
            doc.ParameterBindings.Insert(df, app.Create.NewInstanceBinding(cs), DB.GroupTypeId.Data)
            continue
        cs = b.Categories
        add = [c for c in cats if not cs.Contains(DB.Category.GetCategory(doc, c))]
        if add:
            for c in add:
                cs.Insert(DB.Category.GetCategory(doc, c))
            doc.ParameterBindings.ReInsert(df, b, DB.GroupTypeId.Data)


def set_dados(el, valores):
    """valores = {chave: valor}; valores em unidades internas (pes, pes2, pes3)."""
    if el is None:
        return
    for key, nome, kind, g, cats in DADOS:
        if key not in valores or valores[key] is None:
            continue
        p = el.get_Parameter(_guid(g))
        if p is None or p.IsReadOnly:
            continue
        v = valores[key]
        if kind == "int":
            p.Set(int(v))
        elif kind == "text":
            p.Set(u"{}".format(v))
        else:
            p.Set(float(v))


def terca_length(roof):
    total = 0.0
    try:
        grids = roof.CurtainGrids
    except Exception:
        return 0.0
    if grids is None:
        return 0.0
    for g in grids:
        for mid in g.GetMullionIds():
            m = roof.Document.GetElement(mid)
            try:
                total += m.LocationCurve.Length
            except Exception:
                pass
    return total


def truss_volume(tr, b):
    return sum(abs(area(p)) for p in tr.polys) * b


# ---------------------------------------------------------------- execucao
def roof_slopes(roof):
    return [sl for _, _, sl in footprint(roof)[1]]


def slope_text(roof):
    vals = []
    for s in roof_slopes(roof):
        t = (u"{:.1f}".format(s * 100.0)).replace(u".", u",").replace(u",0", u"") + u"%"
        if t not in vals:
            vals.append(t)
    return u" / ".join(vals)


def run(doc, roof, prm):
    """Faz tudo. Nao pode haver transacao aberta. Retorna dicionario com o resumo."""
    res = {"tesouras": 0, "familias": [], "avisos": [], "tipo": u"", "removidas": 0,
           "subiu": 0.0, "telhas": {}, "telha": u"", "cumeeira": None}
    if prm.embutido:
        prm.beiral = 0.0
    level = doc.GetElement(roof.LevelId)
    zref = level.Elevation
    rid = str(idval(roof.Id))
    tl = TELHAS[prm.telha]
    tg = DB.TransactionGroup(doc, u"Telhado completo")
    tg.Start()
    try:
        empty = empty_panel_symbol(doc)
        t = DB.Transaction(doc, u"Telhado - telhas e ter\u00e7as")
        t.Start()
        quiet(t)
        faces = read_roof_surface(doc, roof)
        plans = plan_trusses(faces, prm) if prm.tes_on else []
        if prm.tes_on and prm.apoiar_laje and plans:
            tris = slab_tris(doc, roof, faces)
            lift = needed_lift(plans, tris)
            if lift > 1 * MM:
                lift = math.ceil(lift / (5 * MM)) * 5 * MM
                p = roof.get_Parameter(DB.BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM)
                p.Set(p.AsDouble() + lift)
                doc.Regenerate()
                faces = read_roof_surface(doc, roof)
                res["subiu"] = lift
                tris = slab_tris(doc, roof, faces)
            plans = plan_trusses(faces, prm, tris)
        gt = glazing_type(doc, prm, hidden_panel(doc, prm).Id)
        roof.ChangeTypeId(gt.Id)
        doc.Regenerate()
        split_cells(doc, roof)
        empty_rect_panels(doc, roof, empty)
        res["tipo"] = name_of(gt)
        old = old_tiles(doc, roof) + tagged(doc, TAG_RUFO + rid)
        if old:
            doc.Delete(List[DB.ElementId](old))
        try:
            tq.remove_old_params(doc)
            ensure_params(doc)
        except Exception as ex:
            res["avisos"].append(u"N\u00e3o consegui criar os par\u00e2metros de dados ({}).".format(ex))
        A = sum(rf.area for rf in faces)
        Ap = sum(rf.area * rf.nz for rf in faces)
        incl = slope_text(roof)
        res["area"], res["area_planta"] = A, Ap
        dados = {"area": A, "area_planta": Ap, "inclinacao": incl,
                 "terca_sec": u"{}x{} cm".format(fmt_cm(prm.terca_b), fmt_cm(prm.terca_h)),
                 "terca_comp": terca_length(roof)}
        res["terca_comp"] = dados["terca_comp"]
        ds = cs = None
        if prm.telha_on:
            ds, qty = build_tiles(doc, roof, faces, tl, TAG_TELHA + rid, prm.avanco)
            res["telha"] = tl.nome
            res["telhas"] = qty
            dados["telha"] = tl.nome
            dados["qtd_telhas"] = sum(qty.values())
            dados["telhas_comp"] = u", ".join(u"{} un. de {} m".format(n, (u"{:.2f}".format(L)).replace(u".", u","))
                                              for L, n in sorted(qty.items()))
            if ds is None:
                res["avisos"].append(u"N\u00e3o consegui gerar as telhas.")
            if prm.cumeeira:
                cs, L, pecas = build_caps(doc, faces, tl, TAG_TELHA + rid)
                res["cumeeira"] = (L, pecas) if cs is not None else None
                if cs is not None:
                    dados["cumeeira"], dados["pecas_cumeeira"] = L, pecas
        rufos = []
        if prm.rufo_on:
            try:
                loops, sloped = footprint(roof)
                topo = tl.topo() if prm.telha_on else 0.0
                rufos = trf.build(doc, loops, sloped, faces, topo, prm.rufo_aba, prm.rufo_alt, TAG_RUFO + rid)
            except Exception as ex:
                res["avisos"].append(u"Não consegui gerar os rufos ({}).".format(ex))
        res["rufos"] = [L for _, L in rufos]
        if rufos:
            dados["rufo_comp"] = sum(res["rufos"])
        if prm.tes_on:
            dados["qtd_tesouras"] = len(plans)
        set_dados(roof, dados)
        set_dados(ds, dict((k, dados.get(k)) for k in ("area", "area_planta", "inclinacao", "telha",
                                                         "qtd_telhas", "telhas_comp")))
        set_dados(cs, dict((k, dados.get(k)) for k in ("telha", "cumeeira", "pecas_cumeeira")))
        # quantitativos
        tq.clear_q(roof)
        if ds is not None:
            tq.set_q(ds, tq.ITEM_TELHAS, u"{} - {}: {}".format(tl.nome, incl, dados.get("telhas_comp", u"")),
                     dados.get("qtd_telhas"), None, A)
        if cs is not None:
            tq.set_q(cs, tq.ITEM_CUMEEIRA, u"{} (peças)".format(tl.nome),
                     dados.get("pecas_cumeeira"), dados.get("cumeeira"), None)
        for el, L in rufos:
            set_dados(el, {"rufo_metragem": L})
        tq.set_group([el for el, _ in rufos], tq.ITEM_RUFOS,
                     u"Chapa galvanizada, aba {} cm + {} cm na parede".format(fmt_cm(prm.rufo_aba), fmt_cm(prm.rufo_alt)),
                     len(rufos), sum(L for _, L in rufos), None)
        n_tercas, _ = tq.mark_tercas(roof, u"Seção {}".format(dados["terca_sec"]))
        res["n_tercas"] = n_tercas
        tauto.save(roof, prm)
        sl = [s * 100.0 for s in roof_slopes(roof)]
        if prm.telha_on and sl and min(sl) < tl.imin - 1e-6:
            res["avisos"].append(u"Inclina\u00e7\u00e3o {:.0f}% abaixo da m\u00ednima recomendada para {} ({:.0f}%).".format(
                min(sl), tl.nome, tl.imin))
        if prm.telha_on and tl.obs:
            res["avisos"].append(u"{}: {}.".format(tl.nome, tl.obs))
        t.Commit()

        if prm.tes_on:
            syms = {}
            for tr, uk, u, v, O in plans:
                name = truss_family_name(tr, prm)
                if name in syms:
                    continue
                fam = find_family(doc, name)
                if fam is None:
                    fam = build_truss_family(doc, tr, prm, zref)
                    res["familias"].append(name)
                syms[name] = doc.GetElement(list(fam.GetFamilySymbolIds())[0])
            t = DB.Transaction(doc, u"Telhado - tesouras")
            t.Start()
            quiet(t)
            old = old_trusses(doc, roof)
            if old:
                doc.Delete(List[DB.ElementId](old))
                res["removidas"] = len(old)
            grupos = {}
            for tr, uk, u, v, O in plans:
                ang = math.atan2(v[1], v[0])
                sym = syms[truss_family_name(tr, prm)]
                if not sym.IsActive:
                    sym.Activate()
                pt = DB.XYZ(O[0] + uk * u[0] + tr.s_off * v[0], O[1] + uk * u[1] + tr.s_off * v[1], zref)
                fi = doc.Create.NewFamilyInstance(pt, sym, level, DB.Structure.StructuralType.NonStructural)
                if abs(ang) > 1e-9:
                    DB.ElementTransformUtils.RotateElement(doc, fi.Id, DB.Line.CreateBound(pt, pt + DB.XYZ.BasisZ), ang)
                set_p(fi, DB.BuiltInParameter.INSTANCE_ELEVATION_PARAM, 0.0)
                set_p(fi, DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS, TAG + rid)
                set_dados(fi, {"tes_vao": tr.vao, "tes_altura": tr.altura,
                               "tes_sec": u"{}x{} cm".format(fmt_cm(prm.tes_b), fmt_cm(prm.tes_h)),
                               "tes_volume": truss_volume(tr, prm.tes_b)})
                desc = u"Vão {} m x altura {} m - peças {}x{} cm".format(
                    fmt(tr.vao), fmt(tr.altura), fmt_cm(prm.tes_b), fmt_cm(prm.tes_h))
                grupos.setdefault(desc, []).append(fi)
                res["tesouras"] += 1
                res["madeira"] = res.get("madeira", 0.0) + truss_volume(tr, prm.tes_b)
            for desc, fis in grupos.items():
                tq.set_group(fis, tq.ITEM_TESOURAS, desc, len(fis), None, None)
            t.Commit()
        elif tagged(doc, TAG + rid):
            t = DB.Transaction(doc, u"Telhado - tirar tesouras")
            t.Start()
            doc.Delete(List[DB.ElementId](tagged(doc, TAG + rid)))
            t.Commit()

        t = DB.Transaction(doc, u"Telhado - quantitativos")
        t.Start()
        quiet(t)
        try:
            res["schedule"] = tq.ensure_schedule(doc).Id
        except Exception as ex:
            res["avisos"].append(u"Não consegui criar a tabela de quantitativos ({}).".format(ex))
        t.Commit()
        tg.Assimilate()
    except Exception:
        if tg.HasStarted() and not tg.HasEnded():
            tg.RollBack()
        raise
    return res
