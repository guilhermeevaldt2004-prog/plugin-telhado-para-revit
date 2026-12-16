# -*- coding: utf-8 -*-
"""Calhas de aluminio (retas, secao retangular em U).

A pessoa desenha os trechos clicando 2 pontos perto da borda do telhado; cada trecho e
projetado na borda (perimetro) e a calha vai SEMPRE da borda para dentro do telhado.
Os trechos ficam gravados nas opcoes do telhado (prm.calhas, texto JSON com os pontos)
e sao refeitos junto com o resto quando o telhado e regenerado.

Onde ha calha:
  * a telha termina 'avanco' alem da parede interna da calha, por cima dela;
  * a terca da borda sai de dentro da calha e passa para logo depois dela;
  * a tesoura e cortada embaixo da calha e, se a calha ficar no ar, ganha um apoio de
    madeira embaixo dela (feito na propria familia da tesoura).
"""
import math
import json

try:
    from pyrevit import DB, UI
except Exception:
    from Autodesk.Revit import DB, UI
from System.Collections.Generic import List

M = 1.0 / 0.3048
CM = M / 100.0
MM = M / 1000.0

TAG_CALHA = u"TELHADO_CALHA:"
NOME = u"Calha de alumínio"
MAT_CALHA = u"Telhado - Calha alumínio"
ESP = 1.0 * MM          # espessura da chapa
FOLGA = 1.0 * CM        # da borda de cima da calha ate a telha
DOBRA = 2.0 * CM        # dobra de cada lado (so para calcular a chapa)

# (largura, altura) em cm
CALHAS = [(15, 10), (20, 10), (25, 12), (30, 15), (40, 20), (50, 25)]
PADRAO = 1


def chapa_cm(i):
    w, h = CALHAS[i]
    return w + 2 * h + 2 * DOBRA / CM


def nome_tam(i):
    w, h = CALHAS[i]
    return u"Retangular {} x {} cm (chapa {:.0f} cm)".format(w, h, chapa_cm(i))


def tam(prm):
    i = int(getattr(prm, "calha_tam", PADRAO) or 0)
    if i < 0 or i >= len(CALHAS):
        i = PADRAO
    w, h = CALHAS[i]
    return i, w * CM, h * CM


# ---------------------------------------------------------------- bordas do perimetro
def _inside(loops, x, y):
    """Par-impar em todos os lacos (furos contam)."""
    c = False
    for pts in loops:
        n = len(pts)
        for i in range(n):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
            if (y0 > y) != (y1 > y):
                xc = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                if xc > x:
                    c = not c
    return c


class Borda(object):
    def __init__(self, a, b, n):
        self.a, self.b = a, b
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        self.L = L
        self.d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        self.n = n                      # normal horizontal para DENTRO do telhado

    def proj(self, p):
        """(t ao longo da borda, limitado, distancia ate a borda)."""
        t = (p[0] - self.a[0]) * self.d[0] + (p[1] - self.a[1]) * self.d[1]
        tc = min(max(t, 0.0), self.L)
        q = (self.a[0] + self.d[0] * tc, self.a[1] + self.d[1] * tc)
        return tc, math.hypot(p[0] - q[0], p[1] - q[1])

    def ponto(self, t):
        return (self.a[0] + self.d[0] * t, self.a[1] + self.d[1] * t)


def bordas(loops):
    out = []
    for pts in loops:
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 5 * CM:
                continue
            d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
            nl = (-d[1], d[0])
            m = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            k = 2 * CM
            if _inside(loops, m[0] + nl[0] * k, m[1] + nl[1] * k):
                nv = nl
            else:
                nv = (-nl[0], -nl[1])
            out.append(Borda(a, b, nv))
    return out


def _mais_proxima(bs, p):
    best = None
    for k, b in enumerate(bs):
        t, dist = b.proj(p)
        if best is None or dist < best[2]:
            best = (k, t, dist)
    return best


def _mesmo(p, q, tol=2 * MM):
    return abs(p[0] - q[0]) < tol and abs(p[1] - q[1]) < tol


def trechos_de_cliques(bs, p1, p2):
    """Dois cliques -> trechos [(x0, y0, x1, y1)] sobre o perimetro. Se os cliques caem em
    bordas vizinhas, a calha vira o canto (um trecho em cada borda)."""
    k1, t1, _ = _mais_proxima(bs, p1)
    k2, t2, _ = _mais_proxima(bs, p2)
    out = []
    if k1 != k2:
        A, B = bs[k1], bs[k2]
        if _mesmo(A.b, B.a):          # canto no fim de A
            out = [(A, t1, A.L), (B, 0.0, t2)]
        elif _mesmo(B.b, A.a):        # canto no comeco de A
            out = [(A, 0.0, t1), (B, t2, B.L)]
        else:
            t2, _ = A.proj(p2)
            out = [(A, t1, t2)]
    else:
        out = [(bs[k1], t1, t2)]
    segs = []
    for b, ta, tb in out:
        ta, tb = min(ta, tb), max(ta, tb)
        if tb - ta < 5 * CM:
            continue
        p, q = b.ponto(ta), b.ponto(tb)
        segs.append((p[0], p[1], q[0], q[1]))
    return segs


def ler(prm, campo="calhas"):
    """Trechos gravados [(x0, y0, x1, y1)] em pes. campo = "calhas" ou "beirais"."""
    try:
        return [tuple(s) for s in json.loads(getattr(prm, campo, u"") or u"[]")]
    except Exception:
        return []


def gravar(prm, segs, campo="calhas"):
    setattr(prm, campo, json.dumps([[round(v, 6) for v in s] for s in segs]))


def ajustar(bs, segs):
    """Trechos gravados -> [(borda, t0, t1)] na borda atual (o perimetro pode ter mudado)."""
    out = []
    for x0, y0, x1, y1 in segs:
        m = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
        k, t, dist = _mais_proxima(bs, m)
        if dist > 0.5 * M:
            continue
        b = bs[k]
        ta, _ = b.proj((x0, y0))
        tb, _ = b.proj((x1, y1))
        ta, tb = min(ta, tb), max(ta, tb)
        if tb - ta >= 5 * CM:
            out.append((b, ta, tb))
    return out


# ---------------------------------------------------------------- geometria
def _z_plano(faces, x, y):
    best = None
    for rf in faces:
        for a, b, c in rf.tris:
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(d) < 1e-12:
                continue
            l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
            l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
            l3 = 1 - l1 - l2
            if l1 >= -1e-6 and l2 >= -1e-6 and l3 >= -1e-6:
                z = l1 * a[2] + l2 * b[2] + l3 * c[2]
                if best is None or z > best:
                    best = z
    return best


class Calha(object):
    """Trecho reto de calha: p0 + a*u (u de 0 a L), largura para dentro (n) de 0 a W."""

    def __init__(self, p0, a, n, L, W, H, ztop):
        self.p0, self.a, self.n, self.L, self.W, self.H = p0, a, n, L, W, H
        self.ztop = ztop
        self.zbot = ztop - H
        # pontas: (ponto, direcao, testeira) da linha de corte em planta; None = ponta reta
        self.ponta0 = None
        self.ponta1 = None

    def uw(self, x, y):
        r = (x - self.p0[0], y - self.p0[1])
        return r[0] * self.a[0] + r[1] * self.a[1], r[0] * self.n[0] + r[1] * self.n[1]

    def P(self, u, w, z):
        return DB.XYZ(self.p0[0] + self.a[0] * u + self.n[0] * w,
                      self.p0[1] + self.a[1] * u + self.n[1] * w, z)


def _recuo(paredes, k, b, t0, t1, av):
    """Quanto a parede alta entra no telhado na borda k entre t0 e t1 (perimetro desenhado no
    eixo ou dentro da parede): a calha comeca na face da parede, nunca dentro dela. 0 se nada."""
    if not paredes or t1 - t0 < 2 * CM:
        return 0.0
    best = 0.0
    for polys, ks in paredes:
        if k not in ks:
            continue
        for poly in polys:
            tw = []
            for x, y in poly:
                r = (x - b.a[0], y - b.a[1])
                tw.append((r[0] * b.d[0] + r[1] * b.d[1], r[0] * b.n[0] + r[1] * b.n[1]))
            p = tw
            for eixo, lim, maior in ((0, t0, True), (0, t1, False), (1, -(av + 1.0 * M), True),
                                     (1, RECUO_MAX, False)):
                if not p:
                    break

                def dentro(q, eixo=eixo, lim=lim, maior=maior):
                    return q[eixo] >= lim if maior else q[eixo] <= lim

                def corta(a, c, eixo=eixo, lim=lim):
                    kk = (lim - a[eixo]) / (c[eixo] - a[eixo])
                    return (a[0] + (c[0] - a[0]) * kk, a[1] + (c[1] - a[1]) * kk)
                p = _clip(p, dentro, corta)
            if len(p) < 3 or _area(p) < (1 * CM) ** 2:
                continue
            ts = [q[0] for q in p]
            ws = [q[1] for q in p]
            # so parede AO LONGO da borda (uma parede que cruza a borda nao empurra a calha)
            if max(ts) - min(ts) < 0.5 * (t1 - t0) or min(ws) > 1 * CM:
                continue
            best = max(best, max(ws))
    return best if best > 2 * MM else 0.0


RECUO_MAX = 40 * CM     # parede que entra mais que isso no telhado nao e "parede da borda"


def montar(roof_loops, faces, prm, paredes=None, segs=None):
    """Calhas do telhado (lista de Calha) a partir dos trechos gravados em prm (ou de 'segs',
    trechos ja levados para a ponta do beiral).
    'paredes' = paredes_na_borda(...): onde a parede entra no telhado (perimetro desenhado no
    eixo/dentro da parede) a calha e empurrada para a face de dentro dela."""
    if not getattr(prm, "calha_on", False):
        return []
    if segs is None:
        segs = ler(prm)
    if not segs:
        return []
    _, W, H = tam(prm)
    bs = bordas(roof_loops)
    av = max(0.0, getattr(prm, "avanco", 0.0))
    wt = max(W - av, 0.0)              # onde a telha termina, medido da borda
    rec_b = [_recuo(paredes, k, b, 0.0, b.L, av) for k, b in enumerate(bs)]
    out = []
    trechos = ajustar(bs, segs)
    for b, ta, tb in trechos:
        L = tb - ta
        k = bs.index(b) if b in bs else -1
        rec = _recuo(paredes, k, b, ta, tb, av) if k >= 0 else 0.0
        pb = b.ponto(ta)
        p0 = (pb[0] + b.n[0] * rec, pb[1] + b.n[1] * rec)
        zs = []
        for u in (min(1 * CM, L / 2.0), L / 2.0, max(L - 1 * CM, L / 2.0)):
            x = p0[0] + b.d[0] * u + b.n[0] * (wt + 1 * MM)
            y = p0[1] + b.d[1] * u + b.n[1] * (wt + 1 * MM)
            z = _z_plano(faces, x, y)
            if z is not None:
                zs.append(z)
        if not zs:
            continue
        c = Calha(p0, b.d, b.n, L, W, H, min(zs) - FOLGA)
        c.borda, c.ta, c.tb = b, ta, tb
        c.p0b, c.rec = pb, rec          # ponto na borda (perimetro) e recuo da parede
        out.append(c)
    _pontas(bs, out, dict((id(b), r) for b, r in zip(bs, rec_b)))
    # calhas que se encontram num canto ficam na mesma altura (a mais baixa)
    for _ in range(len(out)):
        for c in out:
            for k in (0, 1):
                p = getattr(c, "ponta%d" % k)
                if p is not None and p[3] is not None:
                    z = min(c.ztop, p[3].ztop)
                    c.ztop, c.zbot = z, z - H
    return out


def _inter(p, u, q, v):
    den = u[0] * v[1] - u[1] * v[0]
    if abs(den) < 1e-9:
        return None
    k = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
    return (p[0] + u[0] * k, p[1] + u[1] * k)


def _pontas(bs, calhas, rec_b=None):
    """Corte das pontas das calhas nos cantos do perimetro: com calha na borda vizinha, junta em
    meia-esquadria (sem testeira); sem calha, a calha vai ate a borda vizinha (com testeira).
    rec_b = {id(borda): recuo da parede}: as linhas de borda vao para a face das paredes."""
    tol = 1 * CM
    rec_b = rec_b or {}
    for c in calhas:
        b = c.borda
        rc = getattr(c, "rec", 0.0)
        for k, t_borda, vert in ((0, c.ta, b.a), (1, c.tb, b.b)):
            no_canto = (t_borda < tol) if k == 0 else (t_borda > b.L - tol)
            if not no_canto:
                continue
            viz = None
            for b2 in bs:
                if b2 is b:
                    continue
                if (k == 0 and _mesmo(b2.b, vert, tol)) or (k == 1 and _mesmo(b2.a, vert, tol)):
                    viz = b2
                    break
            if viz is None:
                continue
            setattr(c, "viz%d" % k, viz)
            outra = None
            for c2 in calhas:
                if c2 is c or c2.borda is not viz:
                    continue
                if (k == 0 and c2.tb > viz.L - tol) or (k == 1 and c2.ta < tol):
                    outra = c2
            if outra is not None:
                ro = getattr(outra, "rec", 0.0)
                V = _inter((vert[0] + b.n[0] * rc, vert[1] + b.n[1] * rc), b.d,
                           (vert[0] + viz.n[0] * ro, vert[1] + viz.n[1] * ro), viz.d)
                X = _inter((vert[0] + b.n[0] * (rc + c.W), vert[1] + b.n[1] * (rc + c.W)), b.d,
                           (vert[0] + viz.n[0] * (ro + outra.W), vert[1] + viz.n[1] * (ro + outra.W)), viz.d)
                if X is None or V is None:
                    continue
                d = (X[0] - V[0], X[1] - V[1])
                Ld = math.hypot(d[0], d[1])
                if Ld < 1e-6:
                    continue
                setattr(c, "ponta%d" % k, (V, (d[0] / Ld, d[1] / Ld), False, outra))
            else:
                # canto CONVEXO: a parede da borda vizinha cobre a ponta -> ponta na face dela;
                # canto para dentro: a parede vizinha nao passa ali -> ponta na propria borda
                dn = viz.d[0] * b.n[0] + viz.d[1] * b.n[1]
                convexo = (dn < -1e-6) if k == 0 else (dn > 1e-6)
                rv = rec_b.get(id(viz), 0.0) if convexo else 0.0
                V = (vert[0] + viz.n[0] * rv, vert[1] + viz.n[1] * rv)
                setattr(c, "ponta%d" % k, (V, viz.d, True, None))


def _corte_lado(c, P, t, manter, zlo, zhi, opts, grande):
    """Prisma vertical do semiplano do lado OPOSTO a 'manter' da reta P + s*t."""
    nx, ny = -t[1], t[0]
    if (manter[0] - P[0]) * nx + (manter[1] - P[1]) * ny > 0:
        nx, ny = -nx, -ny
    A = (P[0] - t[0] * grande, P[1] - t[1] * grande)
    Bp = (P[0] + t[0] * grande, P[1] + t[1] * grande)
    pts = [A, Bp, (Bp[0] + nx * grande, Bp[1] + ny * grande), (A[0] + nx * grande, A[1] + ny * grande)]
    return _extr([DB.XYZ(x, y, zlo) for x, y in pts], DB.XYZ.BasisZ, zhi - zlo, opts)


def _extr(pts_loop, direcao, comp, opts):
    loop = DB.CurveLoop()
    n = len(pts_loop)
    for i in range(n):
        loop.Append(DB.Line.CreateBound(pts_loop[i], pts_loop[(i + 1) % n]))
    loops = List[DB.CurveLoop]()
    loops.Add(loop)
    return DB.GeometryCreationUtilities.CreateExtrusionGeometry(loops, direcao, comp, opts)


SUBCAT = u"Telhado - Calha"
CINZA = (128, 128, 128)


def estilo_cinza(doc):
    """Subcategoria de Modelo generico so da calha, com linha cinza (corte e vista): em corte a
    chapa da calha aparece cinza. Reaplica a cor sempre. Retorna o Id do estilo (ou invalido)."""
    try:
        cat = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_GenericModel)
        sub = None
        for s in cat.SubCategories:
            if s.Name == SUBCAT:
                sub = s
                break
        if sub is None:
            sub = doc.Settings.Categories.NewSubcategory(cat, SUBCAT)
        sub.LineColor = DB.Color(*CINZA)
        gs = sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
        return gs.Id if gs is not None else DB.ElementId.InvalidElementId
    except Exception:
        return DB.ElementId.InvalidElementId


def _pontas_linhas(c):
    """[(P, t, testeira)] das duas pontas (reta = perpendicular a calha)."""
    out = []
    for k, u in ((0, 0.0), (1, c.L)):
        p = getattr(c, "ponta%d" % k, None)
        if p is None:
            P = (c.p0[0] + c.a[0] * u, c.p0[1] + c.a[1] * u)
            out.append((P, c.n, True))
        else:
            out.append((p[0], p[1], p[2]))
    return out


def _alcance(c, P, t):
    """Faixa de u que a linha da ponta ocupa entre w=0 e w=W."""
    us = []
    for w in (0.0, c.W):
        # ponto da linha P + s*t com w(P + s*t) = w
        u0, w0 = c.uw(P[0], P[1])
        tw = t[0] * c.n[0] + t[1] * c.n[1]
        tu = t[0] * c.a[0] + t[1] * c.a[1]
        if abs(tw) < 1e-9:
            us.append(u0)
        else:
            us.append(u0 + tu * (w - w0) / tw)
    return min(us), max(us)


def solidos(c, mat_id, estilo=None):
    """Calha em U (chapa 1 mm) com as pontas cortadas no canto (reta, meia-esquadria ou
    seguindo a borda vizinha) e testeira onde a ponta e fechada."""
    opts = DB.SolidOptions(mat_id, estilo or DB.ElementId.InvalidElementId)
    W, e, zb, zt = c.W, ESP, c.zbot, c.ztop
    u_perfil = [(0, zb), (W, zb), (W, zt), (W - e, zt), (W - e, zb + e), (e, zb + e), (e, zt), (0, zt)]
    dirA = DB.XYZ(c.a[0], c.a[1], 0.0)
    pontas = _pontas_linhas(c)
    retas = all(p[1] is c.n for p in pontas)
    tampa = [(e, zb + e), (W - e, zb + e), (W - e, zt), (e, zt)]
    if retas:
        out = [_extr([c.P(0.0, w, z) for w, z in u_perfil], dirA, c.L, opts)]
        for u0 in (0.0, c.L - e):           # testeiras nas pontas
            out.append(_extr([c.P(u0, w, z) for w, z in tampa], dirA, e, opts))
        return out
    a0 = min(_alcance(c, P, t)[0] for P, t, _ in pontas[:1])
    a1 = max(_alcance(c, P, t)[1] for P, t, _ in pontas[1:])
    u_ini, u_fim = min(a0, 0.0) - 2 * CM, max(a1, c.L) + 2 * CM
    corpo = _extr([c.P(u_ini, w, z) for w, z in u_perfil], dirA, u_fim - u_ini, opts)
    meio = (c.p0[0] + c.a[0] * c.L / 2.0 + c.n[0] * W / 2.0, c.p0[1] + c.a[1] * c.L / 2.0 + c.n[1] * W / 2.0)
    zlo, zhi = zb - 1.0, zt + 1.0
    grande = (u_fim - u_ini) + 2 * W + 1.0 * M
    out = []
    for P, t, testeira in pontas:
        corte = _corte_lado(c, P, t, meio, zlo, zhi, opts, grande)
        corpo = DB.BooleanOperationsUtils.ExecuteBooleanOperation(corpo, corte, DB.BooleanOperationsType.Difference)
        if testeira:
            # chapa de 1 mm encostada na linha da ponta, so dentro do U
            dentro = _extr([c.P(u_ini, w, z) for w, z in tampa], dirA, u_fim - u_ini, opts)
            nx, ny = -t[1], t[0]
            if (meio[0] - P[0]) * nx + (meio[1] - P[1]) * ny < 0:
                nx, ny = -nx, -ny
            A = (P[0] - t[0] * grande, P[1] - t[1] * grande)
            Bp = (P[0] + t[0] * grande, P[1] + t[1] * grande)
            faixa = _extr([DB.XYZ(x, y, zlo) for x, y in
                           (A, Bp, (Bp[0] + nx * e, Bp[1] + ny * e), (A[0] + nx * e, A[1] + ny * e))],
                          DB.XYZ.BasisZ, zhi - zlo, opts)
            try:
                out.append(DB.BooleanOperationsUtils.ExecuteBooleanOperation(dentro, faixa, DB.BooleanOperationsType.Intersect))
            except Exception:
                pass
    out.insert(0, corpo)
    return [s for s in out if s is not None and s.Volume > 1e-12]


def recortes_telha(calhas, av, zlo, zhi):
    """Prismas verticais onde NAO pode haver telha: da borda para fora ate onde a telha
    termina por cima da calha (W - avanco para dentro)."""
    out = []
    opts = DB.SolidOptions(DB.ElementId.InvalidElementId, DB.ElementId.InvalidElementId)
    for c in calhas:
        wt = max(c.W - av, 0.0)
        fora = -(av + 0.5 * M)
        # num canto CONVEXO a faixa passa do canto (senao sobra um caquinho de telha preso por
        # um ponto, que o Revit nao aceita); num canto para dentro (reentrante) nao passa.
        u0, u1 = 0.0, c.L
        b = getattr(c, "borda", None)
        if b is not None:
            for k in (0, 1):
                if (k == 0 and c.ta > 1 * CM) or (k == 1 and c.tb < b.L - 1 * CM):
                    continue
                viz = getattr(c, "viz%d" % k, None)
                if viz is None:
                    continue
                dn = viz.d[0] * b.n[0] + viz.d[1] * b.n[1]
                convexo = (dn < -1e-6) if k == 0 else (dn > 1e-6)
                if convexo:
                    if k == 0:
                        u0 = -(av + 0.5 * M)
                    else:
                        u1 = c.L + av + 0.5 * M
        pts = [c.P(u0, fora, zlo), c.P(u1, fora, zlo), c.P(u1, wt, zlo), c.P(u0, wt, zlo)]
        out.append(_extr(pts, DB.XYZ.BasisZ, zhi - zlo, opts))
    return out


# ---------------------------------------------------------------- paredes no caminho da telha
def _clip(poly, dentro, corta):
    """Sutherland-Hodgman: recorta 'poly' por um semiplano (dentro(p) -> bool, corta(p, q) -> ponto)."""
    out = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        ip, iq = dentro(p), dentro(q)
        if ip:
            out.append(p)
        if ip != iq:
            out.append(corta(p, q))
    return out


def _area(poly):
    n = len(poly)
    return abs(sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))) / 2.0


def _na_faixa(poly_tw, L, w0, w1):
    """Area do contorno [(t, w)] dentro do retangulo t em [0, L], w em [w0, w1]."""
    p = poly_tw
    for eixo, lim, maior in ((0, 0.0, True), (0, L, False), (1, w0, True), (1, w1, False)):
        if not p:
            return 0.0

        def dentro(q, eixo=eixo, lim=lim, maior=maior):
            return q[eixo] >= lim if maior else q[eixo] <= lim

        def corta(a, b, eixo=eixo, lim=lim):
            k = (lim - a[eixo]) / (b[eixo] - a[eixo])
            return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)
        p = _clip(p, dentro, corta)
    return _area(p) if len(p) >= 3 else 0.0


def _planta_parede(w):
    """Contornos em planta [[(x, y)]] da parede (projecao do solido), ou None."""
    sols = []
    try:
        for o in w.get_Geometry(DB.Options()):
            if isinstance(o, DB.Solid) and o.Volume > 1e-9:
                sols.append(o)
    except Exception:
        pass
    out = []
    plano = DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ.Zero)
    for s in sols:
        try:
            ea = DB.ExtrusionAnalyzer.Create(s, plano, DB.XYZ.BasisZ)
            f = ea.GetExtrusionBase()
            for cl in f.GetEdgesAsCurveLoops():
                pts = []
                for c in cl:
                    for q in c.Tessellate()[:-1]:
                        pts.append((q.X, q.Y))
                if len(pts) >= 3:
                    out.append(pts)
        except Exception:
            continue
    if out:
        return out
    # reserva: retangulo pela linha de localizacao (parede reta)
    try:
        c = w.Location.Curve
        if not isinstance(c, DB.Line) or w.Width < 1 * MM:
            return None
        a, b = c.GetEndPoint(0), c.GetEndPoint(1)
        L = math.hypot(b.X - a.X, b.Y - a.Y)
        nx, ny = -(b.Y - a.Y) / L * w.Width / 2.0, (b.X - a.X) / L * w.Width / 2.0
        return [[(a.X + nx, a.Y + ny), (b.X + nx, b.Y + ny), (b.X - nx, b.Y - ny), (a.X - nx, a.Y - ny)]]
    except Exception:
        return None


def paredes_na_borda(doc, roof_loops, faces, av):
    """Paredes que sobem acima da telha junto do perimetro (platibanda, parede de encosto).
    Retorna [(contorno_planta, [indices das bordas que ela encosta])]; bordas = bordas(roof_loops).
    A telha (com o avanco) nunca pode entrar nelas."""
    bs = bordas(roof_loops)
    xs = [p[0] for lp in roof_loops for p in lp]
    ys = [p[1] for lp in roof_loops for p in lp]
    folga = av + 1.0 * M
    caixa = (min(xs) - folga, min(ys) - folga, max(xs) + folga, max(ys) + folga)
    out = []
    for w in DB.FilteredElementCollector(doc).OfClass(DB.Wall).WhereElementIsNotElementType():
        try:
            bb = w.get_BoundingBox(None)
        except Exception:
            bb = None
        if bb is None or bb.Max.X < caixa[0] or bb.Min.X > caixa[2] or bb.Max.Y < caixa[1] or bb.Min.Y > caixa[3]:
            continue
        polys = None
        tocadas = []
        for k, b in enumerate(bs):
            if polys is None:
                polys = _planta_parede(w)
                if not polys:
                    break
            hit = 0.0
            t0, t1 = b.L, 0.0
            for poly in polys:
                tw = []
                for x, y in poly:
                    r = (x - b.a[0], y - b.a[1])
                    tw.append((r[0] * b.d[0] + r[1] * b.d[1], r[0] * b.n[0] + r[1] * b.n[1]))
                # faixa: do avanco para fora ate 30 cm para dentro da borda
                h_ = _na_faixa(tw, b.L, -(av + 1 * CM), 30 * CM)
                if h_ > 0:
                    hit += h_
                    t0 = min(t0, max(0.0, min(q[0] for q in tw)))
                    t1 = max(t1, min(b.L, max(q[0] for q in tw)))
            if hit < (1 * CM) ** 2:
                continue
            if t1 - t0 < min(0.45 * M, 0.5 * b.L):
                continue        # so a ponta de uma parede de outra borda encostando no canto
            # a parede sobe acima do telhado nessa borda? (topo da parede x altura da agua), so no
            # trecho onde a parede esta (a borda pode seguir pelo beiral, mais baixo que ela)
            zt = []
            for u in (0.1, 0.5, 0.9):
                p = b.ponto(t0 + (t1 - t0) * u)
                z = _z_plano(faces, p[0] + b.n[0] * 2 * CM, p[1] + b.n[1] * 2 * CM)
                if z is not None:
                    zt.append(z)
            if zt and bb.Max.Z > min(zt) + 2 * CM:
                tocadas.append(k)
        if tocadas:
            out.append((polys, tocadas))
    return out


def recortes_paredes(paredes, zlo, zhi):
    """Prismas verticais das paredes (para tirar da telha)."""
    opts = DB.SolidOptions(DB.ElementId.InvalidElementId, DB.ElementId.InvalidElementId)
    out = []
    for polys, _ in paredes:
        for poly in polys:
            try:
                out.append(_extr([DB.XYZ(x, y, zlo) for x, y in poly], DB.XYZ.BasisZ, zhi - zlo, opts))
            except Exception:
                pass
    return out


def bordas_baixas_sem_calha(roof_loops, sloped, paredes, calhas):
    """Bordas baixas (beirais) encostadas em parede alta sem calha em quase todo o comprimento:
    a agua vai bater na parede. Retorna [comprimento] para avisar."""
    bs = bordas(roof_loops)
    out = []
    tocadas = set(k for _, ks in paredes for k in ks)
    for k in tocadas:
        b = bs[k]
        baixa = False
        for p, q, _ in sloped:
            if (_mesmo(p, b.a, 2 * CM) and _mesmo(q, b.b, 2 * CM)) or (_mesmo(p, b.b, 2 * CM) and _mesmo(q, b.a, 2 * CM)):
                baixa = True
        if not baixa:
            continue
        coberto = 0.0
        for c in calhas or []:
            if abs(c.a[0] * b.d[1] - c.a[1] * b.d[0]) > 0.03:
                continue
            pb = getattr(c, "p0b", c.p0)
            r = (pb[0] - b.a[0], pb[1] - b.a[1])
            if abs(r[0] * b.n[0] + r[1] * b.n[1]) > 2 * CM:
                continue
            coberto += c.L
        if coberto < 0.9 * b.L:
            out.append(b.L)
    return out


def intervalos_tesoura(calhas, B, D):
    """Trechos [(s0, s1, z_fundo_da_calha)] da linha da tesoura (B + s*D) que passam
    embaixo de calhas. Calhas quase paralelas a tesoura sao ignoradas."""
    out = []
    for c in calhas:
        da = D[0] * c.a[0] + D[1] * c.a[1]
        dn = D[0] * c.n[0] + D[1] * c.n[1]
        if abs(da) > 0.5 or abs(dn) < 1e-6:
            continue
        r = (B[0] - c.p0[0], B[1] - c.p0[1])
        u0 = r[0] * c.a[0] + r[1] * c.a[1]
        w0 = r[0] * c.n[0] + r[1] * c.n[1]
        s_w = sorted(((0.0 - w0) / dn, (c.W - w0) / dn))
        # faixa de u que a calha ocupa de verdade (a meia-esquadria pode passar de 0..L)
        ua, ub = 0.0, c.L
        try:
            pl = _pontas_linhas(c)
            ua = min(ua, _alcance(c, pl[0][0], pl[0][1])[0])
            ub = max(ub, _alcance(c, pl[1][0], pl[1][1])[1])
        except Exception:
            pass
        if abs(da) < 1e-9:
            if u0 < ua - 1 * CM or u0 > ub + 1 * CM:
                continue
            s_u = (-1e9, 1e9)
        else:
            s_u = sorted(((ua - 1 * CM - u0) / da, (ub + 1 * CM - u0) / da))
        s0, s1 = max(s_w[0], s_u[0]), min(s_w[1], s_u[1])
        if s1 - s0 > 1 * MM:
            out.append((s0, s1, c.zbot))
    return out


def _horizontal(faces, c):
    za = _z_plano(faces, c.p0[0] + c.n[0] * c.W / 2.0, c.p0[1] + c.n[1] * c.W / 2.0)
    zb = _z_plano(faces, c.p0[0] + c.a[0] * c.L + c.n[0] * c.W / 2.0, c.p0[1] + c.a[1] * c.L + c.n[1] * c.W / 2.0)
    return za is not None and zb is not None and abs(za - zb) < 1 * CM


def _borda_continua(doc, grids, c, u):
    """True se ha montante na borda da calha passando da ponta u (mais de 5 cm para fora)."""
    for cg in grids:
        for mid in cg.GetMullionIds():
            m = doc.GetElement(mid)
            try:
                lc = m.LocationCurve
                p, q = lc.GetEndPoint(0), lc.GetEndPoint(1)
            except Exception:
                continue
            us, ws = [], []
            for pt in (p, q):
                r = (pt.X - c.p0[0], pt.Y - c.p0[1])
                us.append(r[0] * c.a[0] + r[1] * c.a[1])
                ws.append(r[0] * c.n[0] + r[1] * c.n[1])
            if max(abs(w) for w in ws) > 3 * CM:
                continue
            if min(us) < u - 5 * CM and max(us) > u + 5 * CM:
                return True
    return False


def tercas_fora_da_calha(doc, roof, calhas, faces, prm, mt):
    """Tira a terca da borda de dentro da calha e poe uma logo depois dela."""
    if not calhas or not getattr(prm, "terca_bordas", True):
        return 0
    # so calha em borda horizontal (beiral): numa borda inclinada (oitao) nao ha terca ao longo dela
    calhas = [c for c in calhas if _horizontal(faces, c)]
    if not calhas:
        return 0
    n = 0
    try:
        grids = list(roof.CurtainGrids)
    except Exception:
        return 0
    # 0) calha so num pedaco da borda: linha de grade (sem montante) ao longo da agua em cada
    #    ponta da calha, para a terca da borda ficar dividida ali
    novas = False
    for c in calhas:
        for u in (0.0, c.L):
            mx = c.p0[0] + c.a[0] * u + c.n[0] * c.W / 2.0
            my = c.p0[1] + c.a[1] * u + c.n[1] * c.W / 2.0
            if not _borda_continua(doc, grids, c, u):
                continue
            z = _z_plano(faces, mx, my)
            if z is None:
                continue
            for cg in grids:
                ok = False
                for isU in (False, True):
                    try:
                        gl = cg.AddGridLine(isU, DB.XYZ(mx, my, z), False)
                    except Exception:
                        continue
                    fc = gl.FullCurve
                    d = fc.GetEndPoint(1) - fc.GetEndPoint(0)
                    Lh = math.hypot(d.X, d.Y)
                    if Lh > 1e-6 and abs((d.X * c.a[0] + d.Y * c.a[1]) / Lh) < 0.01:
                        ok = novas = True
                        break
                    try:
                        doc.Delete(gl.Id)
                    except Exception:
                        pass
                if ok:
                    break
    if novas:
        doc.Regenerate()
        grids = list(roof.CurtainGrids)
    for c in calhas:
        # 1) montantes ao longo da borda, dentro do trecho da calha
        for cg in grids:
            for mid in list(cg.GetMullionIds()):
                m = doc.GetElement(mid)
                try:
                    lc = m.LocationCurve
                    p, q = lc.GetEndPoint(0), lc.GetEndPoint(1)
                except Exception:
                    continue
                dx, dy = q.X - p.X, q.Y - p.Y
                L = math.hypot(dx, dy)
                if L < 1e-6 or abs((dx * c.a[0] + dy * c.a[1]) / L) < 0.999:
                    continue
                mx, my = (p.X + q.X) / 2.0, (p.Y + q.Y) / 2.0
                r = (mx - c.p0[0], my - c.p0[1])
                w = r[0] * c.n[0] + r[1] * c.n[1]
                u = r[0] * c.a[0] + r[1] * c.a[1]
                if abs(w) > 3 * CM or u < -1 * CM or u > c.L + 1 * CM:
                    continue
                try:
                    if m.Pinned:
                        m.Pinned = False
                    doc.Delete(mid)
                except Exception:
                    pass
        # 2) linha de grade nova logo depois da calha, com terca so no trecho da calha
        off = c.W + prm.terca_b / 2.0 + 1 * CM
        mx = c.p0[0] + c.a[0] * c.L / 2.0 + c.n[0] * off
        my = c.p0[1] + c.a[1] * c.L / 2.0 + c.n[1] * off
        z = _z_plano(faces, mx, my)
        if z is None:
            continue
        pt = DB.XYZ(mx, my, z)
        for cg in grids:
            gl = None
            for isU in (True, False):
                try:
                    gl = cg.AddGridLine(isU, pt, False)
                except Exception:
                    gl = None
                    continue
                fc = gl.FullCurve
                d = fc.GetEndPoint(1) - fc.GetEndPoint(0)
                Lh = math.hypot(d.X, d.Y)
                if Lh > 1e-6 and abs((d.X * c.a[0] + d.Y * c.a[1]) / Lh) > 0.999:
                    break
                try:
                    doc.Delete(gl.Id)
                except Exception:
                    pass
                gl = None
            if gl is None:
                continue
            for seg in gl.AllSegmentCurves:
                s0, s1 = seg.GetEndPoint(0), seg.GetEndPoint(1)
                r = ((s0.X + s1.X) / 2.0 - c.p0[0], (s0.Y + s1.Y) / 2.0 - c.p0[1])
                u = r[0] * c.a[0] + r[1] * c.a[1]
                if -1 * CM <= u <= c.L + 1 * CM:
                    try:
                        gl.AddMullions(seg, mt, True)
                        n += 1
                    except Exception:
                        pass
            # a vidraca poe terca na linha toda: tira o que ficou fora do trecho da calha
            doc.Regenerate()
            for cg2 in list(roof.CurtainGrids):
                for mid in list(cg2.GetMullionIds()):
                    m = doc.GetElement(mid)
                    try:
                        lc = m.LocationCurve
                        p, q = lc.GetEndPoint(0), lc.GetEndPoint(1)
                    except Exception:
                        continue
                    r = ((p.X + q.X) / 2.0 - c.p0[0], (p.Y + q.Y) / 2.0 - c.p0[1])
                    w = r[0] * c.n[0] + r[1] * c.n[1]
                    u = r[0] * c.a[0] + r[1] * c.a[1]
                    if abs(w - off) > 1 * CM or -1 * CM <= u <= c.L + 1 * CM:
                        continue
                    try:
                        if m.Pinned:
                            m.Pinned = False
                        doc.Delete(mid)
                    except Exception:
                        pass
            break
    return n


# ---------------------------------------------------------------- escolha das bordas (como a calha do Revit)
# As bordas do perimetro aparecem como linhas laranja; a pessoa clica nas bordas onde vai
# calha (ficam selecionadas, destacadas pelo Revit) e termina no botao "Concluir" da barra
# de opcoes do proprio Revit. Clicar de novo numa borda tira a selecao. As linhas sao so
# para escolher: tudo e desfeito no fim.
COR_BORDA = (255, 110, 0)


def _ogs(cor, peso):
    o = DB.OverrideGraphicSettings()
    o.SetProjectionLineColor(DB.Color(cor[0], cor[1], cor[2]))
    o.SetProjectionLineWeight(peso)
    return o


class _SoLinhas(UI.Selection.ISelectionFilter):
    def __init__(self, ids):
        self.ids = ids

    def AllowElement(self, el):
        return str(el.Id) in self.ids

    def AllowReference(self, ref, pt):
        return False


COR_BARRA = (255, 231, 204)         # pastel (pessego claro) no lugar do laranja forte
COR_BARRA_BORDA = (240, 196, 150)
COR_BARRA_TEXTO = (110, 58, 12)


def _wpf():
    import clr
    clr.AddReference("PresentationCore")
    clr.AddReference("PresentationFramework")
    clr.AddReference("WindowsBase")


def _filhos_nativos(hwnd):
    """[(hwnd, classe, texto, (esq, topo, dir, baixo), visivel)] de todas as janelas filhas."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    out = []
    CB = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, lp):
        txt = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(ctypes.c_void_p(h), txt, 256)
        cls = ctypes.create_unicode_buffer(128)
        u.GetClassNameW(ctypes.c_void_p(h), cls, 128)
        r = wintypes.RECT()
        u.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
        out.append((h, cls.value, txt.value, (r.left, r.top, r.right, r.bottom),
                    bool(u.IsWindowVisible(ctypes.c_void_p(h)))))
        return True
    f = CB(cb)
    u.EnumChildWindows(ctypes.c_void_p(hwnd), f, None)
    return out


def _ret(hwnd):
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


class _BarraEscolha(object):
    """Barra de opcoes do Revit (Multiplo, Concluir, Cancelar) durante a escolha das bordas.
    A barra e uma janela nativa: ela fica so do tamanho dos botoes e o resto da faixa vira um
    painel pastel com a observacao do que escolher e, se pedido, o botao "Todo o perimetro"
    (que aperta o Cancelar nativo; quem chamou ve 'usado' e usa todas as bordas).
    Tudo volta ao normal em desligar(); qualquer erro so deixa de mostrar."""
    TEXTO_TODO = u"Todo o perímetro"
    LARGURA0 = 300.0                # largura inicial da parte nativa (ajustada pelos botoes)

    def __init__(self, texto, todo=False):
        self.texto = texto
        self.todo = todo
        self.usado = False
        self._itens = []
        self._painel = None
        self._grid = None
        self._timer = None
        self._host = None

    @staticmethod
    def _achar():
        _wpf()
        from System.Windows.Interop import HwndSource
        from System.Windows.Media import VisualTreeHelper
        from System.Diagnostics import Process
        src = HwndSource.FromHwnd(Process.GetCurrentProcess().MainWindowHandle)
        if src is None:
            return None
        pilha = [src.RootVisual]
        while pilha:
            v = pilha.pop()
            if v is None:
                continue
            if v.GetType().FullName == "UIFramework.DialogBarControl" and v.Name != "statusBar":
                return v
            try:
                for i in range(VisualTreeHelper.GetChildrenCount(v)):
                    pilha.append(VisualTreeHelper.GetChild(v, i))
            except Exception:
                pass
        return None

    def ligar(self):
        try:
            self._ligar()
        except Exception:
            self.desligar()

    def _guardar(self, obj, prop):
        self._itens.append((obj, prop, obj.ReadLocalValue(prop)))

    def _ligar(self):
        _wpf()
        from System import TimeSpan
        from System.Windows import Thickness, HorizontalAlignment, VerticalAlignment, FontWeights
        from System.Windows.Media import VisualTreeHelper, SolidColorBrush, Color
        from System.Windows.Controls import Border, StackPanel, TextBlock, Button, Orientation, Grid, Panel
        from System.Windows.Threading import DispatcherTimer
        d = self._achar()
        if d is None:
            return
        b = VisualTreeHelper.GetChild(d, 0)
        host = None
        pilha = [d]
        while pilha:
            v = pilha.pop()
            if v.GetType().FullName == "UIFramework.ControlHost":
                host = v
                break
            for i in range(VisualTreeHelper.GetChildrenCount(v)):
                pilha.append(VisualTreeHelper.GetChild(v, i))
        cor = SolidColorBrush(Color.FromRgb(*COR_BARRA))
        for obj, prop in ((d, d.HeightProperty), (b, b.BorderThicknessProperty), (b, b.BorderBrushProperty),
                          (b, b.BackgroundProperty)):
            self._guardar(obj, prop)
        h0 = d.ActualHeight
        b.Background = cor
        b.BorderBrush = SolidColorBrush(Color.FromRgb(*COR_BARRA_BORDA))
        b.BorderThickness = Thickness(2)
        d.Height = h0 + 4
        grid = VisualTreeHelper.GetParent(d)
        if host is None or not isinstance(grid, Grid):
            return                      # so a faixa pastel
        self._host = host
        self._guardar(host, host.WidthProperty)
        self._guardar(host, host.HorizontalAlignmentProperty)
        host.HorizontalAlignment = HorizontalAlignment.Left
        host.Width = self.LARGURA0
        # painel pastel no resto da faixa, com a observacao e o botao
        p = Border()
        p.Background = cor
        p.VerticalAlignment = VerticalAlignment.Stretch
        p.HorizontalAlignment = HorizontalAlignment.Stretch
        sp = StackPanel()
        sp.Orientation = Orientation.Horizontal
        sp.VerticalAlignment = VerticalAlignment.Center
        tx = TextBlock()
        tx.Text = self.texto
        tx.FontWeight = FontWeights.Bold
        tx.FontSize = 13
        tx.Foreground = SolidColorBrush(Color.FromRgb(*COR_BARRA_TEXTO))
        tx.VerticalAlignment = VerticalAlignment.Center
        tx.Margin = Thickness(10, 0, 14, 0)
        sp.Children.Add(tx)
        if self.todo:
            bt = Button()
            bt.Content = self.TEXTO_TODO
            bt.Padding = Thickness(10, 1, 10, 1)
            bt.VerticalAlignment = VerticalAlignment.Center
            bt.FontWeight = FontWeights.SemiBold
            bt.Click += self._clicar_todo
            sp.Children.Add(bt)
        p.Child = sp
        for prop in (Grid.RowProperty, Grid.ColumnProperty, Grid.RowSpanProperty, Grid.ColumnSpanProperty):
            p.SetValue(prop, d.GetValue(prop))
        Panel.SetZIndex(p, 1000)
        self._margem(p)
        grid.Children.Add(p)
        self._painel, self._grid = p, grid
        # a parte nativa so e montada quando a escolha comeca: mede os botoes e ajusta
        t = DispatcherTimer()
        t.Interval = TimeSpan.FromMilliseconds(250)
        t.Tick += self._medir
        t.Start()
        self._timer = t

    def _margem(self, p):
        from System.Windows import Thickness
        p.Margin = Thickness(self._host.Width + 2, 2, 2, 2)

    def _medir(self, sender=None, args=None):
        try:
            hw = self._host.Handle.ToInt64()
            esq = _ret(hw)[0]
            dirs = [r[2] for h, cls, txt, r, vis in _filhos_nativos(hw)
                    if vis and cls == "Button" and txt and r[0] >= esq - 1 and r[2] > r[0]]
            if not dirs:
                return
            from System.Windows import PresentationSource
            esc = 1.0
            try:
                esc = PresentationSource.FromVisual(self._host).CompositionTarget.TransformToDevice.M11
            except Exception:
                pass
            w = (max(dirs) - esq + 10) / esc
            if abs(w - self._host.Width) > 2:
                self._host.Width = w
                if self._painel is not None:
                    self._margem(self._painel)
        except Exception:
            pass

    def _clicar_todo(self, sender, args):
        self.usado = True
        try:
            import ctypes
            for h, cls, txt, r, vis in _filhos_nativos(self._host.Handle.ToInt64()):
                if cls == "Button" and txt.replace(u"&", u"").strip().lower() in (u"cancelar", u"cancel"):
                    ctypes.windll.user32.PostMessageW(ctypes.c_void_p(h), 0x00F5, None, None)   # BM_CLICK
                    return
        except Exception:
            pass

    def desligar(self):
        try:
            if self._timer is not None:
                self._timer.Stop()
        except Exception:
            pass
        self._timer = None
        try:
            if self._grid is not None and self._painel is not None:
                self._grid.Children.Remove(self._painel)
        except Exception:
            pass
        self._grid = self._painel = None
        try:
            from System.Windows import DependencyProperty
        except Exception:
            return
        for obj, prop, v in reversed(self._itens):
            try:
                if v == DependencyProperty.UnsetValue:
                    obj.ClearValue(prop)
                else:
                    obj.SetValue(prop, v)
            except Exception:
                pass
        self._itens = []


def desenhar(uidoc, roof, roof_loops, segs_atuais, titulo=None, instrucao=None, todo=False, observacao=None):
    """Escolha das bordas (calha ou beiral). Devolve os trechos (borda inteira) ou None se
    cancelou. todo=True poe o botao "Todo o perimetro" na barra (devolve todas as bordas).
    observacao = texto em destaque na barra de opcoes."""
    doc = uidoc.Document
    view = uidoc.ActiveView
    bs = bordas(roof_loops)
    marcadas = set()
    for b, ta, tb in ajustar(bs, segs_atuais):
        if tb - ta > 0.5 * b.L:
            marcadas.add(bs.index(b))
    lv = doc.GetElement(roof.LevelId)
    off = roof.get_Parameter(DB.BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM)
    z = lv.Elevation + (off.AsDouble() if off is not None else 0.0)
    plano = isinstance(view, DB.ViewPlan)
    if plano and view.GenLevel is not None:
        z = view.GenLevel.Elevation
    escolhidas = None
    titulo = titulo or u"Calha"
    tg = DB.TransactionGroup(doc, titulo + u" - escolher bordas")
    tg.Start()
    try:
        t = DB.Transaction(doc, titulo + u" - bordas")
        t.Start()
        linhas = {}
        sp = None
        if not plano:
            sp = DB.SketchPlane.Create(doc, DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ(0, 0, z)))
        pre = List[DB.Reference]()
        for k, b in enumerate(bs):
            ln = DB.Line.CreateBound(DB.XYZ(b.a[0], b.a[1], z), DB.XYZ(b.b[0], b.b[1], z))
            el = doc.Create.NewDetailCurve(view, ln) if plano else doc.Create.NewModelCurve(ln, sp)
            linhas[str(el.Id)] = k
            view.SetElementOverrides(el.Id, _ogs(COR_BORDA, 6))
            if k in marcadas:
                pre.Add(DB.Reference(el))
        t.Commit()
        try:
            uidoc.Selection.SetElementIds(List[DB.ElementId]())
        except Exception:
            pass
        barra = _BarraEscolha(observacao or u"Selecione as linhas onde vai ter CALHA e clique em Concluir", todo)
        try:
            barra.ligar()
            refs = uidoc.Selection.PickObjects(
                UI.Selection.ObjectType.Element, _SoLinhas(set(linhas.keys())),
                instrucao or (u"Calha: clique nas bordas onde vai calha (clique de novo para tirar) "
                              u"e depois em Concluir, na barra de opções"),
                pre)
            escolhidas = set()
            for r in refs:
                k = linhas.get(str(r.ElementId))
                if k is not None:
                    escolhidas.add(k)
        except Exception:
            escolhidas = None             # Cancelar ou ESC
            if barra.usado:
                escolhidas = set(range(len(bs)))
        finally:
            barra.desligar()
    finally:
        tg.RollBack()                     # tira as linhas e cores da escolha
    if escolhidas is None:
        return None
    out = []
    for k in sorted(escolhidas):
        b = bs[k]
        out.append((b.a[0], b.a[1], b.b[0], b.b[1]))
    return out


# ---------------------------------------------------------------- conversa com a pessoa
def perguntar(n_trechos):
    """Telhado que ja tem calha: 'manter', 'editar', 'remover' ou None (cancelou)."""
    td = UI.TaskDialog(NOME)
    td.MainInstruction = u"Este telhado já tem {} trecho(s) de calha.".format(n_trechos)
    td.MainContent = u"O que fazer com as calhas?"
    td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink1, u"Manter as calhas como estão")
    td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink2, u"Editar as calhas (clicar nas bordas)")
    td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink3, u"Tirar todas as calhas")
    td.CommonButtons = UI.TaskDialogCommonButtons.Cancel
    r = td.Show()
    return {UI.TaskDialogResult.CommandLink1: "manter", UI.TaskDialogResult.CommandLink2: "editar",
            UI.TaskDialogResult.CommandLink3: "remover"}.get(r)


def todas(roof_loops):
    """Todas as bordas do perimetro como trechos (borda inteira)."""
    return [(b.a[0], b.a[1], b.b[0], b.b[1]) for b in bordas(roof_loops)]


def perguntar_beiral(n_bordas):
    """Telhado que ja tem beiral escolhido: 'manter', 'editar', 'remover' ou None."""
    td = UI.TaskDialog(u"Beiral")
    td.MainInstruction = u"Este telhado já tem beiral em {} borda(s).".format(n_bordas)
    td.MainContent = u"O que fazer com o beiral?"
    td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink1, u"Manter o beiral nas mesmas bordas")
    td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink2, u"Escolher de novo as bordas com beiral")
    td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink3, u"Tirar o beiral de todas as bordas")
    td.CommonButtons = UI.TaskDialogCommonButtons.Cancel
    r = td.Show()
    return {UI.TaskDialogResult.CommandLink1: "manter", UI.TaskDialogResult.CommandLink2: "editar",
            UI.TaskDialogResult.CommandLink3: "remover"}.get(r)


def escolher_beiral(uidoc, roof, roof_loops, segs_atuais, tam_txt):
    """Bordas com beiral: escolhidas no desenho (como a calha) ou o perimetro todo.
    Devolve os trechos ou None (cancelou)."""
    td = UI.TaskDialog(u"Beiral")
    td.MainInstruction = u"Onde vai o beiral de {}?".format(tam_txt)
    td.MainContent = (u"O perímetro desenhado é o limite do prédio: a linha da tesoura vai até ele e a "
                      u"perna, as terças e as telhas passam para fora nas bordas com beiral.")
    td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink1, u"Beiral em todo o perímetro")
    pode = isinstance(uidoc.ActiveView, (DB.ViewPlan, DB.View3D))
    if pode:
        td.AddCommandLink(UI.TaskDialogCommandLinkId.CommandLink2, u"Escolher as bordas no desenho",
                          u"As bordas ficam laranja: clique nas que têm beiral e depois em Concluir "
                          u"(ou em \"Todo o perímetro\"), na barra de opções.")
    else:
        td.FooterText = u"Para escolher borda por borda, abra uma planta ou uma vista 3D."
    td.CommonButtons = UI.TaskDialogCommonButtons.Cancel
    r = td.Show()
    if r == UI.TaskDialogResult.CommandLink1:
        return todas(roof_loops)
    if r != UI.TaskDialogResult.CommandLink2:
        return None
    return desenhar(uidoc, roof, roof_loops, segs_atuais, u"Beiral",
                    u"Beiral: clique nas bordas com beiral (clique de novo para tirar) e depois em Concluir "
                    u"(ou em Todo o perímetro), na barra de opções", True,
                    u"Selecione as linhas onde vai ter BEIRAL e clique em Concluir")


def desenhar_com_aviso(uidoc, roof, roof_loops, segs_atuais):
    """Escolha das bordas. None = cancelou ou a vista nao serve."""
    view = uidoc.ActiveView
    if not isinstance(view, (DB.ViewPlan, DB.View3D)):
        UI.TaskDialog.Show(NOME, u"Para escolher as bordas com calha, abra uma planta ou uma vista 3D e rode "
                                 u"o \"Telhado completo\" de novo com \"Colocar calha\" marcado.")
        return None
    UI.TaskDialog.Show(NOME, u"As bordas do telhado vão aparecer em laranja.\n\n"
                             u"• Clique nas bordas onde vai calha (elas ficam selecionadas).\n"
                             u"• Clique de novo numa borda para tirar a calha dela.\n"
                             u"• Para terminar, clique em \"Concluir\" na barra de opções, "
                             u"logo abaixo da faixa, à esquerda (ela fica com uma moldura laranja).")
    return desenhar(uidoc, roof, roof_loops, segs_atuais)
