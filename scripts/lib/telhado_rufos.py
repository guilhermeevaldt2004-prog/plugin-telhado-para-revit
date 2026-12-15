# -*- coding: utf-8 -*-
"""Rufos metalicos onde a borda do telhado encosta numa parede que sobe acima dele.

Perfil do rufo externo (secao): aba deitada sobre a crista das telhas, sobe
encostada na face da parede e termina com uma dobra entrando na parede.
So bordas que NAO sao beiral (as bordas que definem inclinacao descarregam
a agua na calha): encosto do telhado de 1 agua na parede mais alta e bordas
laterais (oitao) junto a paredes/platibandas.

Quinas: dois rufos que se encontram vao ate o ponto onde as faces das
paredes se cruzam. Na quina externa (parede formando um canto saliente
para dentro do telhado) a aba e completada com uma chapa no canto.
"""
import math

import clr
clr.AddReference("System")
from System.Collections.Generic import List

try:
    from pyrevit import DB
except Exception:
    from Autodesk.Revit import DB

M = 1.0 / 0.3048
CM = M / 100.0
MM = M / 1000.0

NOME = u"Rufos metálicos telhas"
MAT_RUFO = u"Telhado - Rufo metálico"
COR_RUFO = (188, 194, 200)
ESP = 1.5 * MM          # chapa desenhada com 1,5 mm
DOBRA = 3 * CM          # dobra que entra na parede
FOLGA = 2 * MM          # rufo apoiado um pouco acima da crista
QUINA = 40 * CM         # distancia maxima entre pontas de rufos para virar quina


# ------------------------------------------------------------------ 2D
def _inside(pt, poly):
    x, y = pt
    c = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if xi > x:
                c = not c
    return c


def _seg_inter_t(p, r, a, b):
    """Parametro t em p + t*r onde a reta cruza o segmento a-b (ou None)."""
    s = (b[0] - a[0], b[1] - a[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-12:
        return None
    qp = (a[0] - p[0], a[1] - p[1])
    t = (qp[0] * s[1] - qp[1] * s[0]) / den
    w = (qp[0] * r[1] - qp[1] * r[0]) / den
    if -1e-9 <= w <= 1 + 1e-9:
        return t
    return None


def clip_segment(p, q, poly):
    """Intervalos [t0, t1] (0..1) do segmento p-q que ficam dentro do poligono."""
    r = (q[0] - p[0], q[1] - p[1])
    ts = [0.0, 1.0]
    n = len(poly)
    for i in range(n):
        t = _seg_inter_t(p, r, poly[i], poly[(i + 1) % n])
        if t is not None and 0.0 < t < 1.0:
            ts.append(t)
    ts = sorted(set(round(t, 9) for t in ts))
    out = []
    for i in range(len(ts) - 1):
        t0, t1 = ts[i], ts[i + 1]
        if t1 - t0 < 1e-6:
            continue
        tm = (t0 + t1) / 2.0
        if _inside((p[0] + r[0] * tm, p[1] + r[1] * tm), poly):
            if out and abs(out[-1][1] - t0) < 1e-6:
                out[-1][1] = t1
            else:
                out.append([t0, t1])
    return out


def _line_inter(p, u, q, w):
    """Cruzamento das retas p + s*u e q + t*w (2D), ou None se paralelas."""
    den = u[0] * w[1] - u[1] * w[0]
    if abs(den) < 1e-9:
        return None
    s = ((q[0] - p[0]) * w[1] - (q[1] - p[1]) * w[0]) / den
    return (p[0] + u[0] * s, p[1] + u[1] * s)


def _d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ------------------------------------------------------------------ 3D
def _norm(v):
    L = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return (v[0] / L, v[1] / L, v[2] / L)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _add(p, v, k=1.0):
    return (p[0] + v[0] * k, p[1] + v[1] * k, p[2] + v[2] * k)


def z_top(rf, x, y, topo):
    """Altura da crista da telha sobre a agua rf no ponto (x, y) em planta."""
    n, o = rf.normal, rf.origin
    z = o[2] - (n[0] * (x - o[0]) + n[1] * (y - o[1])) / n[2]
    return z + topo / n[2]


def _offset_polyline(pts, t):
    """Desloca a polilinha 2D para a direita de cada trecho (esquadria nos cantos)."""
    segs = []
    for i in range(len(pts) - 1):
        dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        L = math.hypot(dx, dy)
        segs.append((dy / L, -dx / L))
    out = []
    for i in range(len(pts)):
        if i == 0:
            nx, ny = segs[0]
        elif i == len(pts) - 1:
            nx, ny = segs[-1]
        else:
            ax, ay = segs[i - 1]
            bx, by = segs[i]
            mx, my = ax + bx, ay + by
            k = mx * ax + my * ay
            nx, ny = (mx / k, my / k) if abs(k) > 1e-6 else (ax, ay)
        out.append((pts[i][0] + nx * t, pts[i][1] + ny * t))
    return out


def _solid(pts, direction, length, mat_id):
    loop = DB.CurveLoop()
    P = [DB.XYZ(*p) for p in pts]
    for i in range(len(P)):
        loop.Append(DB.Line.CreateBound(P[i], P[(i + 1) % len(P)]))
    loops = List[DB.CurveLoop]()
    loops.Add(loop)
    opts = DB.SolidOptions(mat_id, DB.ElementId.InvalidElementId)
    return DB.GeometryCreationUtilities.CreateExtrusionGeometry(loops, DB.XYZ(*direction), length, opts)


def plate_solid(pts, rf, mat_id):
    """Chapa deitada sobre a telha (pontos 3D no plano da crista)."""
    n = rf.normal
    lifted = [_add(p, n, FOLGA) for p in pts]
    return _solid(lifted, n, ESP, mat_id)


def leg_solids(P0, P1, to_wall, alt, mat_id):
    """Parte que sobe na vertical encostada na face da parede e a dobra no alto que entra
    nela. Vertical tambem nos rufos inclinados (laterais), para as quinas baterem."""
    L = math.sqrt(sum((P1[k] - P0[k]) ** 2 for k in range(3)))
    out = (-to_wall[0], -to_wall[1], 0.0)          # horizontal, para fora da parede
    wall = (to_wall[0], to_wall[1], 0.0)
    Z = (0.0, 0.0, 1.0)
    A0, A1 = _add(P0, Z, alt), _add(P1, Z, alt)
    leg = _solid([P0, P1, A1, A0], out, ESP, mat_id)
    top0, top1 = _add(A0, out, ESP), _add(A1, out, ESP)
    fold = _solid([top0, top1, _add(A1, wall, DOBRA), _add(A0, wall, DOBRA)], (0.0, 0.0, -1.0), ESP, mat_id)
    return [leg, fold], L


def aba_pts(P0, P1, rf, to_wall, aba):
    """Quatro cantos da aba sobre a telha entre P0 e P1."""
    e = _norm((P1[0] - P0[0], P1[1] - P0[1], P1[2] - P0[2]))
    d_in = _norm(_cross(rf.normal, e))
    if d_in[0] * -to_wall[0] + d_in[1] * -to_wall[1] < 0:
        d_in = (-d_in[0], -d_in[1], -d_in[2])
    return [P0, P1, _add(P1, d_in, aba), _add(P0, d_in, aba)]


# ------------------------------------------------------------------ deteccao
class WallInfo(object):
    def __init__(self, w):
        c = w.Location.Curve
        self.id = w.Id
        self.p0 = (c.GetEndPoint(0).X, c.GetEndPoint(0).Y)
        self.p1 = (c.GetEndPoint(1).X, c.GetEndPoint(1).Y)
        self.width = w.Width
        bb = w.get_BoundingBox(None)
        self.zmin, self.zmax = bb.Min.Z, bb.Max.Z


def straight_walls(doc):
    out = []
    for w in DB.FilteredElementCollector(doc).OfClass(DB.Wall).WhereElementIsNotElementType():
        try:
            if isinstance(w.Location, DB.LocationCurve) and isinstance(w.Location.Curve, DB.Line) \
                    and w.get_BoundingBox(None) is not None:
                out.append(WallInfo(w))
        except Exception:
            pass
    return out


def _is_eave(a, b, sloped, tol):
    for p, q, _ in sloped:
        if (abs(p[0] - a[0]) < tol and abs(p[1] - a[1]) < tol and abs(q[0] - b[0]) < tol and abs(q[1] - b[1]) < tol) or \
           (abs(p[0] - b[0]) < tol and abs(p[1] - b[1]) < tol and abs(q[0] - a[0]) < tol and abs(q[1] - a[1]) < tol):
            return True
    return False


class Run(object):
    """Rufo ao longo da face de uma parede: ends[0] -> ends[1] em planta, nrm = para dentro do telhado."""
    def __init__(self, wall, pa, pb, nrm):
        self.wall = wall
        self.ends = [pa, pb]
        self.nrm = nrm
        self.joined = [False, False]

    def u(self):
        a, b = self.ends
        L = _d2(a, b)
        return ((b[0] - a[0]) / L, (b[1] - a[1]) / L)


def _tira_calhas(a, u, L, lo, hi, calhas):
    """Trechos [(lo, hi)] da borda a + u*t que NAO ficam junto de calha (onde tem calha nao
    vai rufo)."""
    livres = [(lo, hi)]
    for c in calhas or []:
        if abs(u[0] * c.a[1] - u[1] * c.a[0]) > math.sin(math.radians(2)):
            continue                                    # calha em outra direcao
        pb = getattr(c, "p0b", c.p0)               # ponto da calha NA borda do telhado
        r = (pb[0] - a[0], pb[1] - a[1])
        if abs(r[0] * -u[1] + r[1] * u[0]) > 2 * CM:
            continue                                    # calha em outra borda (paralela)
        s0 = r[0] * u[0] + r[1] * u[1]
        s1 = s0 + c.L * (c.a[0] * u[0] + c.a[1] * u[1])
        c0, c1 = min(s0, s1), max(s0, s1)
        novos = []
        for p, q in livres:
            if c1 <= p or c0 >= q:
                novos.append((p, q))
                continue
            if c0 - p >= 10 * CM:
                novos.append((p, c0))
            if q - c1 >= 10 * CM:
                novos.append((c1, q))
        livres = novos
    return livres


def candidate_runs(loops, sloped, fpolys, walls, calhas=None):
    runs = []
    for lp in loops:
        n = len(lp)
        for i in range(n):
            a, b = lp[i], lp[(i + 1) % n]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 10 * CM or _is_eave(a, b, sloped, 2 * MM):
                continue
            u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
            nrm = (-u[1], u[0])
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            tp = (mid[0] + nrm[0] * 5 * CM, mid[1] + nrm[1] * 5 * CM)
            if not any(_inside(tp, poly) for _, poly in fpolys):
                nrm = (-nrm[0], -nrm[1])
            for w in walls:
                wd = (w.p1[0] - w.p0[0], w.p1[1] - w.p0[1])
                wl = math.hypot(wd[0], wd[1])
                if wl < 1e-6 or abs(u[0] * wd[1] - u[1] * wd[0]) / wl > math.sin(math.radians(2)):
                    continue
                sc = (w.p0[0] - a[0]) * nrm[0] + (w.p0[1] - a[1]) * nrm[1]
                sf = sc + w.width / 2.0             # face da parede voltada para o telhado
                if sc - w.width / 2.0 > 2 * CM or sf < -15 * CM:
                    continue
                t0 = (w.p0[0] - a[0]) * u[0] + (w.p0[1] - a[1]) * u[1]
                t1 = (w.p1[0] - a[0]) * u[0] + (w.p1[1] - a[1]) * u[1]
                lo = max(0.0, min(t0, t1))
                hi = min(L, max(t0, t1))
                if hi - lo < 10 * CM:
                    continue
                for lo2, hi2 in _tira_calhas(a, u, L, lo, hi, calhas):
                    pa = (a[0] + u[0] * lo2 + nrm[0] * sf, a[1] + u[1] * lo2 + nrm[1] * sf)
                    pb = (a[0] + u[0] * hi2 + nrm[0] * sf, a[1] + u[1] * hi2 + nrm[1] * sf)
                    runs.append(Run(w, pa, pb, nrm))
    return runs


def join_corners(runs):
    """Leva as pontas de rufos que se encontram ate o cruzamento das faces das paredes.
    Devolve as quinas externas [(C, nrm_a, nrm_b)] que precisam de chapa no canto."""
    corners = []
    for i in range(len(runs)):
        for j in range(i + 1, len(runs)):
            A, B = runs[i], runs[j]
            ua, ub = A.u(), B.u()
            if abs(ua[0] * ub[1] - ua[1] * ub[0]) < 0.3:
                continue                         # quase paralelos: nao e quina
            X = _line_inter(A.ends[0], ua, B.ends[0], ub)
            if X is None:
                continue
            best = None
            for ea in (0, 1):
                for eb in (0, 1):
                    if A.joined[ea] or B.joined[eb]:
                        continue
                    da, db = _d2(A.ends[ea], X), _d2(B.ends[eb], X)
                    if da < QUINA and db < QUINA and (best is None or da + db < best[0]):
                        best = (da + db, ea, eb)
            if best is None:
                continue
            _, ea, eb = best
            # direcao "para fora" de cada rufo nessa ponta (antes de mover a ponta)
            oa = (X[0] - A.ends[1 - ea][0], X[1] - A.ends[1 - ea][1])
            ob = (X[0] - B.ends[1 - eb][0], X[1] - B.ends[1 - eb][1])
            la, lb = math.hypot(*oa), math.hypot(*ob)
            oa, ob = (oa[0] / la, oa[1] / la), (ob[0] / lb, ob[1] / lb)
            A.ends[ea] = X
            B.ends[eb] = X
            A.joined[ea] = B.joined[eb] = True
            if B.nrm[0] * oa[0] + B.nrm[1] * oa[1] > 0.3 and A.nrm[0] * ob[0] + A.nrm[1] * ob[1] > 0.3:
                corners.append((X, A.nrm, B.nrm))
    return corners


def _face_at(fpolys, pt):
    for rf, poly in fpolys:
        if _inside(pt, poly):
            return rf
    return None


def run_pieces(run, fpolys, topo):
    """Divide o rufo por agua: [(P0, P1, rf)] com as alturas na crista da telha."""
    pa, pb = run.ends
    nrm = run.nrm
    ka = (pa[0] + nrm[0] * CM, pa[1] + nrm[1] * CM)   # 1 cm para dentro: a face pode cair na borda
    kb = (pb[0] + nrm[0] * CM, pb[1] + nrm[1] * CM)
    pieces = []
    for rf, poly in fpolys:
        for s0, s1 in clip_segment(ka, kb, poly):
            x0, y0 = pa[0] + (pb[0] - pa[0]) * s0, pa[1] + (pb[1] - pa[1]) * s0
            x1, y1 = pa[0] + (pb[0] - pa[0]) * s1, pa[1] + (pb[1] - pa[1]) * s1
            pieces.append((s0, (x0, y0, z_top(rf, x0, y0, topo)), (x1, y1, z_top(rf, x1, y1, topo)), rf))
    pieces.sort(key=lambda p: p[0])
    return [(P0, P1, rf) for _, P0, P1, rf in pieces]


def material(doc):
    for m in DB.FilteredElementCollector(doc).OfClass(DB.Material):
        if m.Name == MAT_RUFO:
            return m.Id
    mid = DB.Material.Create(doc, MAT_RUFO)
    m = doc.GetElement(mid)
    m.Color = DB.Color(*COR_RUFO)
    try:
        m.Shininess = 90
        m.Smoothness = 70
    except Exception:
        pass
    return mid


def build(doc, roof_loops, sloped, faces, topo, aba, alt, tag, calhas=None):
    """Cria um DirectShape (Modelo generico) por trecho de parede. Precisa de transacao aberta.
    Onde tem calha (lista de telhado_calha.Calha) nao vai rufo.
    Retorna [(DirectShape, comprimento)]."""
    sl = [rf for rf in faces if rf.nz < 0.9999]
    fpolys = [(rf, [(p[0], p[1]) for p in rf.loops[0]]) for rf in sl]
    if not fpolys:
        return []
    runs = candidate_runs(roof_loops, sloped, fpolys, straight_walls(doc), calhas)
    corners = join_corners(runs)
    mat = material(doc)
    cat = DB.ElementId(DB.BuiltInCategory.OST_GenericModel)
    out = []
    shapes = {}
    for run in runs:
        pieces = run_pieces(run, fpolys, topo)
        if not pieces:
            continue
        zs = [p[2] for P0, P1, _ in pieces for p in (P0, P1)]
        if run.wall.zmax < max(zs) + 5 * CM or run.wall.zmin > min(zs):
            continue        # a parede nao sobe acima do telhado (ou nao chega ate ele)
        to_wall = (-run.nrm[0], -run.nrm[1])
        sols = List[DB.GeometryObject]()
        total = 0.0
        for P0, P1, rf in pieces:
            try:
                legs, L = leg_solids(P0, P1, to_wall, alt, mat)
                for s in legs:
                    sols.Add(s)
                sols.Add(plate_solid(aba_pts(P0, P1, rf, to_wall, aba), rf, mat))
                total += L
            except Exception:
                continue
        if sols.Count == 0:
            continue
        shapes[id(run)] = (run, sols, total)
    # chapa no canto das quinas externas (fica no rufo que chega nela primeiro)
    for C, na, nb in corners:
        sq = [C, (C[0] + na[0] * aba, C[1] + na[1] * aba),
              (C[0] + (na[0] + nb[0]) * aba, C[1] + (na[1] + nb[1]) * aba), (C[0] + nb[0] * aba, C[1] + nb[1] * aba)]
        mid = (sum(p[0] for p in sq) / 4.0, sum(p[1] for p in sq) / 4.0)
        rf = _face_at(fpolys, mid)
        owner = None
        for run, sols, total in shapes.values():
            if any(_d2(e, C) < 1 * MM for e in run.ends):
                owner = sols
                break
        if rf is None or owner is None:
            continue
        try:
            owner.Add(plate_solid([(x, y, z_top(rf, x, y, topo)) for x, y in sq], rf, mat))
        except Exception:
            pass
    for run, sols, total in shapes.values():
        ds = DB.DirectShape.CreateElement(doc, cat)
        ok = List[DB.GeometryObject]()
        for s in sols:
            try:
                if not isinstance(s, DB.Solid) or (s.Volume > 1e-9 and ds.IsValidGeometry(s)):
                    ok.Add(s)
            except Exception:
                pass
        if ok.Count == 0:
            doc.Delete(ds.Id)
            continue
        ds.SetShape(ok)
        ds.SetName(NOME)
        p = ds.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        if p is not None and not p.IsReadOnly:
            p.Set(tag)
        out.append((ds, total))
    return out
