using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.Revit.DB;
using TelhadoCompleto.Core;
using static TelhadoCompleto.Core.U;

namespace TelhadoCompleto.Revit
{
    /// <summary>Telhas (ondas do fabricante) e cumeeira, como DirectShape.</summary>
    internal static class TelhasGeo
    {
        /// <summary>Contorno (x, z) da seção da telha de x0 a x1. Vale com face de baixo em z = 0.</summary>
        static List<P2> ProfilePts(Telha tl, double x0, double x1)
        {
            double p = tl.Passo;
            if (tl.Perfil == Perfil.Onda)
            {
                int n = (int)Math.Ceiling((x1 - x0) / p * 12);
                double A = tl.Altura - tl.Esp;
                var bot = new List<P2>();
                for (int k = 0; k <= n; k++)
                {
                    double x = x0 + (x1 - x0) * k / n;
                    bot.Add(new P2(x, A / 2.0 * (1 - Math.Cos(2 * Math.PI * x / p))));
                }
                var res = bot.Select(q => new P2(q.S, q.Z + tl.Esp)).ToList();
                for (int i = bot.Count - 1; i >= 0; i--) res.Add(bot[i]);
                return res;
            }
            double crest = 35 * MM, web = 25 * MM;
            double vale = p - crest - 2 * web;
            double H = tl.Altura;

            double Trap(double x)
            {
                double r = x % p;
                if (r < 0) r += p;   // como o % do Python
                if (r < vale / 2.0) return 0.0;
                r -= vale / 2.0;
                if (r < web) return H * r / web;
                r -= web;
                if (r < crest) return H;
                r -= crest;
                if (r < web) return H * (1 - r / web);
                return 0.0;
            }

            double[] keys = { 0.0, vale / 2.0, vale / 2.0 + web, vale / 2.0 + web + crest, vale / 2.0 + 2 * web + crest };
            var xs = new List<double> { x0 };
            int k0 = (int)Math.Floor(x0 / p) - 1;
            int k1 = (int)Math.Ceiling(x1 / p) + 1;
            for (int k = k0; k <= k1; k++)
                foreach (double kx in keys)
                {
                    double x = k * p + kx;
                    if (x0 < x && x < x1) xs.Add(x);
                }
            xs.Add(x1);
            xs = xs.Select(x => Math.Round(x, 9)).Distinct().OrderBy(x => x).ToList();
            if (tl.Perfil == Perfil.Sanduiche)
            {
                var topS = xs.Select(x => new P2(x, tl.Esp + Trap(x))).ToList();
                topS.Add(new P2(x1, 0.0));
                topS.Add(new P2(x0, 0.0));
                return topS;
            }
            var b2 = xs.Select(x => new P2(x, Trap(x))).ToList();
            var outp = b2.Select(q => new P2(q.S, q.Z + tl.Esp)).ToList();
            for (int i = b2.Count - 1; i >= 0; i--) outp.Add(b2[i]);
            return outp;
        }

        static (P3 n, P3 e, P3 d) FaceFrame(RoofFace rf)
        {
            P3 n = rf.Normal;
            var dh = new P3(n.X, n.Y, 0.0);
            if (Math.Sqrt(dh.X * dh.X + dh.Y * dh.Y) < 1e-6)
            {
                var e0 = new P3(1, 0, 0);
                return (n, e0, n.Cross(e0).Norm());
            }
            dh = dh.Norm();
            double k = dh.Dot(n);
            P3 d = (dh - n * k).Norm();
            P3 e = n.Cross(d).Norm();
            return (n, e, d);
        }

        static P2 Local(RoofFace rf, P3 e, P3 d, P3 p)
        {
            P3 r = p - rf.Origin;
            return new P2(r.Dot(e), r.Dot(d));
        }

        /// <summary>Toda borda horizontal com a água acima dela (beiral principal e beirais de recortes,
        /// mais altos que o principal) avança 'av' no sentido da descida; os vértices seguem as bordas
        /// vizinhas (oitão, espigão). Pontos: S = x, Z = t.</summary>
        static List<P2> ExtendEave(List<P2> poly, double av)
        {
            if (av <= 0) return poly;
            int n = poly.Count;
            double sa = 0;
            for (int i = 0; i < n; i++)
                sa += poly[i].S * poly[(i + 1) % n].Z - poly[(i + 1) % n].S * poly[i].Z;
            bool ccw = sa > 0;
            var off = new double[n];
            for (int i = 0; i < n; i++)
            {
                P2 p = poly[i], q = poly[(i + 1) % n];
                double dx = q.S - p.S;
                bool eave = Math.Abs(q.Z - p.Z) < 1 * MM && Math.Abs(dx) > 1 * MM && (ccw ? dx < 0 : dx > 0);
                off[i] = eave ? av : 0.0;
            }
            var outp = new List<P2>();
            for (int i = 0; i < n; i++)
            {
                int j = (i - 1 + n) % n;
                P2 a0 = poly[j], a1 = poly[i];
                P2 b0 = poly[i], b1 = poly[(i + 1) % n];
                double oa = off[j], ob = off[i];
                if (oa == 0.0 && ob == 0.0)
                {
                    outp.Add(poly[i]);
                    continue;
                }
                double ax = a1.S - a0.S, at = a1.Z - a0.Z;
                double bx = b1.S - b0.S, bt = b1.Z - b0.Z;
                double den = ax * bt - at * bx;
                if (Math.Abs(den) < 1e-9)
                {
                    outp.Add(new P2(poly[i].S, poly[i].Z + Math.Max(oa, ob)));
                    continue;
                }
                double px = a0.S, pt = a0.Z + oa;
                double qx = b0.S, qt = b0.Z + ob;
                double k = ((qx - px) * bt - (qt - pt) * bx) / den;
                outp.Add(new P2(px + ax * k, pt + at * k));
            }
            return outp;
        }

        /// <summary>Sólido da telha de uma água: extrusão do perfil ao longo da descida, recortada no
        /// contorno. 'av' = avanço da telha além da borda baixa da água.</summary>
        static Solid TileSolid(RoofFace rf, Telha tl, ElementId matId, double av)
        {
            var (n, e, d) = FaceFrame(rf);
            P3 O = rf.Origin;
            var pts = rf.Loops.SelectMany(lp => lp).ToList();
            var loc = rf.Loops.Select(lp => lp.Select(p => Local(rf, e, d, p)).ToList()).ToList();
            loc[0] = ExtendEave(loc[0], av);
            var allLoc = loc.SelectMany(l => l).ToList();
            double x0 = allLoc.Min(p => p.S), x1 = allLoc.Max(p => p.S);
            double t0 = allLoc.Min(p => p.Z), t1 = allLoc.Max(p => p.Z);
            var outer = loc[0];
            bool rect = loc.Count == 1 && outer.Count == 4 && outer.All(p =>
                Math.Min(Math.Abs(p.S - x0), Math.Abs(p.S - x1)) < 1 * MM &&
                Math.Min(Math.Abs(p.Z - t0), Math.Abs(p.Z - t1)) < 1 * MM);
            double m = rect ? 0.0 : 0.05 * M;
            var prof = ProfilePts(tl, x0 - m, x1 + m);

            XYZ W(double x, double z, double t) => new XYZ(
                O.X + e.X * x + n.X * z + d.X * t,
                O.Y + e.Y * x + n.Y * z + d.Y * t,
                O.Z + e.Z * x + n.Z * z + d.Z * t);

            var P = prof.Select(q => W(q.S, q.Z, t0 - m)).ToList();
            var clean = new List<XYZ> { P[0] };
            foreach (var p in P.Skip(1))
                if (p.DistanceTo(clean[clean.Count - 1]) > 0.9 * MM)
                    clean.Add(p);
            while (clean[clean.Count - 1].DistanceTo(clean[0]) <= 0.9 * MM)
                clean.RemoveAt(clean.Count - 1);
            var loop = new CurveLoop();
            for (int i = 0; i < clean.Count; i++)
                loop.Append(Line.CreateBound(clean[i], clean[(i + 1) % clean.Count]));
            var opts = new SolidOptions(matId, ElementId.InvalidElementId);
            Solid sol = GeometryCreationUtilities.CreateExtrusionGeometry(
                new List<CurveLoop> { loop }, new XYZ(d.X, d.Y, d.Z), (t1 - t0) + 2 * m, opts);
            if (rect) return sol;
            double zlo = pts.Min(p => p.Z) - 2.0, zhi = pts.Max(p => p.Z) + 1.0;
            var pl = new List<CurveLoop>();
            foreach (var lp in loc)
                pl.Add(RU.Loop(lp.Select(q => { XYZ w = W(q.S, 0.0, q.Z); return new XYZ(w.X, w.Y, zlo); }).ToList()));
            Solid prism = GeometryCreationUtilities.CreateExtrusionGeometry(pl, XYZ.BasisZ, zhi - zlo, opts);
            try { return BooleanOperationsUtils.ExecuteBooleanOperation(sol, prism, BooleanOperationsType.Intersect); }
            catch { return sol; }
        }

        /// <summary>(comprimento da telha, quantidade) aproximada para a água.</summary>
        static (double comp, int qtd)? TileCount(RoofFace rf, Telha tl)
        {
            var (n, e, d) = FaceFrame(rf);
            var ts = rf.Loops.SelectMany(lp => lp).Select(p => (p - rf.Origin).Dot(d)).ToList();
            double Ls = ts.Max() - ts.Min();
            if (Ls <= 0) return null;
            int rows = 1;
            double? comp = null;
            if (tl.Comps == null) comp = Ls;
            else
            {
                while (comp == null && rows < 50)
                {
                    double need = (Ls + (rows - 1) * tl.Recob) / rows;
                    var ok = tl.Comps.Where(c => c >= need - 1 * MM).ToList();
                    if (ok.Count > 0) comp = ok.Min();
                    else rows++;
                }
                if (comp == null) return null;
            }
            int cols = (int)Math.Ceiling(rf.Area / (Ls * tl.Util) - 1e-6);
            return (comp.Value, rows * cols);
        }

        static DirectShape Shape(Document doc, IList<GeometryObject> sols, string name, string tag)
        {
            var cat = new ElementId(BuiltInCategory.OST_Roofs);
            if (!DirectShape.IsValidCategoryId(cat, doc))
                cat = new ElementId(BuiltInCategory.OST_GenericModel);
            var ds = DirectShape.CreateElement(doc, cat);
            ds.SetShape(sols);
            ds.SetName(name);
            RU.SetP(ds, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS, tag);
            return ds;
        }

        public static (DirectShape ds, SortedDictionary<double, int> qtd) BuildTiles(Document doc, List<RoofFace> faces, Telha tl, string tag, double av)
        {
            ElementId mat = RU.Mat(doc, "Telha - " + tl.Nome, tl.Cor);
            var sols = new List<GeometryObject>();
            var qty = new SortedDictionary<double, int>();
            foreach (var rf in faces)
            {
                if (rf.Nz > 0.9999) continue;
                Solid s;
                try { s = TileSolid(rf, tl, mat, av); }
                catch
                {
                    try { s = TileSolid(rf, tl, mat, 0.0); }
                    catch { s = null; }
                }
                if (s != null && s.Volume > 1e-9) sols.Add(s);
                var c = TileCount(rf, tl);
                if (c.HasValue)
                {
                    double key = Math.Round(c.Value.comp * 0.3048, 2);
                    qty.TryGetValue(key, out int prev);
                    qty[key] = prev + c.Value.qtd;
                }
            }
            if (sols.Count == 0) return (null, qty);
            return (Shape(doc, sols, "Telha " + tl.Nome, tag), qty);
        }

        // ------------------------------------------------------------ cumeeira e espigões
        static IEnumerable<(P3, P3)> Segs(RoofFace rf)
        {
            foreach (var lp in rf.Loops)
                for (int i = 0; i < lp.Count; i++)
                    yield return (lp[i], lp[(i + 1) % lp.Count]);
        }

        static bool Close(P3 p, P3 q, double tol)
            => Math.Abs(p.X - q.X) < tol && Math.Abs(p.Y - q.Y) < tol && Math.Abs(p.Z - q.Z) < tol;

        static P3 Centroid(RoofFace rf)
        {
            var pts = rf.Loops[0];
            double x = 0, y = 0, z = 0;
            foreach (var p in pts) { x += p.X; y += p.Y; z += p.Z; }
            return new P3(x / pts.Count, y / pts.Count, z / pts.Count);
        }

        /// <summary>Direção no plano da água, perpendicular à aresta, apontando para dentro da água.</summary>
        static P3 Into(RoofFace rf, P3 p0, P3 p1)
        {
            P3 ed = (p1 - p0).Norm();
            P3 w = ed.Cross(rf.Normal).Norm();
            if (w.Dot(Centroid(rf) - p0) < 0) w = -w;
            return w;
        }

        /// <summary>Cumeeiras e espigões: arestas comuns a duas águas que ficam acima das duas.</summary>
        static List<(P3 p0, P3 p1, RoofFace A, RoofFace B)> RidgeEdges(List<RoofFace> faces)
        {
            var sl = faces.Where(rf => rf.Nz < 0.9999).ToList();
            var outp = new List<(P3, P3, RoofFace, RoofFace)>();
            double tol = 2 * MM;
            for (int i = 0; i < sl.Count; i++)
                for (int j = i + 1; j < sl.Count; j++)
                {
                    RoofFace A = sl[i], B = sl[j];
                    foreach (var (a0, a1) in Segs(A))
                        foreach (var (b0, b1) in Segs(B))
                        {
                            if (!((Close(a0, b1, tol) && Close(a1, b0, tol)) || (Close(a0, b0, tol) && Close(a1, b1, tol))))
                                continue;
                            if ((a1 - a0).Len < 5 * CM) continue;
                            if (Into(A, a0, a1).Z < -1e-3 && Into(B, a0, a1).Z < -1e-3)
                                outp.Add((a0, a1, A, B));
                        }
                }
            return outp;
        }

        /// <summary>Peça de cumeeira (duas abas sobre as ondas) ao longo da aresta p0-p1.</summary>
        static (Solid, double) CapSolid(P3 p0, P3 p1, RoofFace A, RoofFace B, Telha tl, double H, ElementId matId)
        {
            P3 nA = A.Normal, nB = B.Normal;
            P3 wA = Into(A, p0, p1), wB = Into(B, p0, p1);
            double c = 1.0 + nA.Dot(nB);
            P3 bis = (nA + nB) * (1.0 / c);
            double t = tl.CapEsp;
            XYZ Pt(double h, P3 w, double s) => RU.X(p0 + bis * h + w * s);
            var pts = new[]
            {
                Pt(H, wA, tl.CapAba), Pt(H, wA, 0), Pt(H, wB, tl.CapAba),
                Pt(H + t, wB, tl.CapAba), Pt(H + t, wB, 0), Pt(H + t, wA, tl.CapAba)
            };
            var loop = new CurveLoop();
            for (int i = 0; i < pts.Length; i++)
                loop.Append(Line.CreateBound(pts[i], pts[(i + 1) % pts.Length]));
            P3 ed = p1 - p0;
            double L = ed.Len;
            var opts = new SolidOptions(matId, ElementId.InvalidElementId);
            var s = GeometryCreationUtilities.CreateExtrusionGeometry(new List<CurveLoop> { loop }, RU.X(ed * (1.0 / L)), L, opts);
            return (s, L);
        }

        public static (DirectShape ds, double total, int pecas) BuildCaps(Document doc, List<RoofFace> faces, Telha tl, string tag)
        {
            ElementId mat = RU.Mat(doc, "Telha - " + tl.Nome, tl.Cor);
            var sols = new List<GeometryObject>();
            double total = 0.0;
            int pecas = 0;
            foreach (var (p0, p1, A, B) in RidgeEdges(faces))
            {
                Solid s;
                double L;
                try { (s, L) = CapSolid(p0, p1, A, B, tl, tl.Topo(), mat); }
                catch { continue; }
                sols.Add(s);
                total += L;
                pecas += (int)Math.Ceiling(L / tl.CapUtil - 1e-6);
            }
            if (sols.Count == 0) return (null, 0.0, 0);
            return (Shape(doc, sols, "Cumeeira " + tl.Nome, tag), total, pecas);
        }
    }
}
