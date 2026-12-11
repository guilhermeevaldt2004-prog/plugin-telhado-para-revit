using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using static TelhadoCompleto.Core.U;

namespace TelhadoCompleto.Core
{
    /// <summary>Geometria pura das tesouras (sem API do Revit).</summary>
    public static class Tesouras
    {
        // ------------------------------------------------------------ polígonos 2D
        /// <summary>Mantém a parte do polígono com A*s + B*z &lt;= C.</summary>
        public static List<P2> Clip(List<P2> poly, double A, double B, double C)
        {
            var outp = new List<P2>();
            int n = poly.Count;
            for (int i = 0; i < n; i++)
            {
                P2 p = poly[i], q = poly[(i + 1) % n];
                double fp = A * p.S + B * p.Z - C;
                double fq = A * q.S + B * q.Z - C;
                if (fp <= 0) outp.Add(p);
                if ((fp < 0 && 0 < fq) || (fq < 0 && 0 < fp))
                {
                    double t = fp / (fp - fq);
                    outp.Add(new P2(p.S + t * (q.S - p.S), p.Z + t * (q.Z - p.Z)));
                }
            }
            return outp;
        }

        public static double Area(List<P2> poly)
        {
            double a = 0.0;
            for (int i = 0; i < poly.Count; i++)
            {
                P2 p = poly[i], q = poly[(i + 1) % poly.Count];
                a += p.S * q.Z - q.S * p.Z;
            }
            return Math.Abs(a) / 2.0;
        }

        public static List<P2> BelowLines(List<P2> poly, List<Reta> lines)
        {
            foreach (var l in lines)
            {
                poly = Clip(poly, -l.B, 1.0, l.A);
                if (poly.Count < 3) return poly;
            }
            return poly;
        }

        // ------------------------------------------------------------ corte vertical
        /// <summary>Corta as faces de baixo pelo plano vertical u = uk. Retorna trechos contínuos de
        /// peças com z = A + B*s (s ao longo de v a partir de O).</summary>
        public static List<List<Piece>> CutPieces(IEnumerable<RoofFace> faces, P3 O, V2 u, V2 v, double uk)
        {
            var pieces = new List<Piece>();
            var d = new double[3];
            foreach (var rf in faces)
            {
                var pts = new List<P2>();
                foreach (var tri in rf.Tris)
                {
                    for (int i = 0; i < 3; i++)
                        d[i] = (tri[i].X - O.X) * u.X + (tri[i].Y - O.Y) * u.Y - uk;
                    for (int i = 0; i < 3; i++)
                    {
                        int j = (i + 1) % 3;
                        if ((d[i] > 0) != (d[j] > 0) && Math.Abs(d[i] - d[j]) > 1e-12)
                        {
                            double t = d[i] / (d[i] - d[j]);
                            P3 p = tri[i] + (tri[j] - tri[i]) * t;
                            pts.Add(new P2((p.X - O.X) * v.X + (p.Y - O.Y) * v.Y, p.Z));
                        }
                    }
                }
                if (pts.Count < 2) continue;
                pts.Sort((a, b) => a.S != b.S ? a.S.CompareTo(b.S) : a.Z.CompareTo(b.Z));
                double s0 = pts[0].S, z0 = pts[0].Z;
                double s1 = pts[pts.Count - 1].S, z1 = pts[pts.Count - 1].Z;
                if (s1 - s0 < 1 * MM) continue;
                double b_ = (z1 - z0) / (s1 - s0);
                pieces.Add(new Piece { S0 = s0, S1 = s1, A = z0 - b_ * s0, B = b_, Nz = rf.Nz });
            }
            pieces = pieces.OrderBy(p => p.S0).ToList();
            var runs = new List<List<Piece>>();
            foreach (var p in pieces)
            {
                if (runs.Count > 0)
                {
                    var last = runs[runs.Count - 1];
                    var q = last[last.Count - 1];
                    if (p.S0 <= q.S1 + 2 * MM)
                    {
                        if (Math.Abs(q.B - p.B) < 1e-5 && Math.Abs((q.A + q.B * p.S0) - (p.A + p.B * p.S0)) < 1 * MM)
                        {
                            q.S1 = Math.Max(q.S1, p.S1);
                            continue;
                        }
                        last.Add(p);
                        continue;
                    }
                }
                runs.Add(new List<Piece> { p });
            }
            return runs;
        }

        /// <summary>Retas consecutivas; vértices (s, z) do contorno formado por elas.</summary>
        public static List<P2> PolyFromLines(List<Reta> lines, double sA, double sB)
        {
            var V = new List<P2> { new P2(sA, lines[0].A + lines[0].B * sA) };
            for (int i = 0; i < lines.Count - 1; i++)
            {
                Reta l1 = lines[i], l2 = lines[i + 1];
                if (Math.Abs(l1.B - l2.B) < 1e-9) continue;
                double s = (l2.A - l1.A) / (l1.B - l2.B);
                V.Add(new P2(s, l1.A + l1.B * s));
            }
            var lastL = lines[lines.Count - 1];
            V.Add(new P2(sB, lastL.A + lastL.B * sB));
            var outp = new List<P2> { V[0] };
            for (int i = 1; i < V.Count; i++)
                if (V[i].S > outp[outp.Count - 1].S + 1 * MM)
                    outp.Add(V[i]);
            return outp;
        }

        public static double Zat(List<P2> V, double s)
        {
            int i;
            if (s <= V[0].S) i = 0;
            else if (s >= V[V.Count - 1].S) i = V.Count - 2;
            else
            {
                i = 0;
                while (i < V.Count - 2 && V[i + 1].S < s) i++;
            }
            P2 a = V[i], b = V[i + 1];
            if (b.S - a.S < 1e-9) return a.Z;
            return a.Z + (b.Z - a.Z) * (s - a.S) / (b.S - a.S);
        }

        // ------------------------------------------------------------ desenho da tesoura
        static List<P2> Bar(P2 p0, P2 p1, double h, double ext)
        {
            double dx = p1.S - p0.S, dz = p1.Z - p0.Z;
            double L = Math.Sqrt(dx * dx + dz * dz);
            double ux = dx / L, uz = dz / L;
            var a = new P2(p0.S - ux * ext, p0.Z - uz * ext);
            var b = new P2(p1.S + ux * ext, p1.Z + uz * ext);
            double nx = -uz * h / 2.0, nz = ux * h / 2.0;
            return new List<P2>
            {
                new P2(a.S + nx, a.Z + nz), new P2(b.S + nx, b.Z + nz),
                new P2(b.S - nx, b.Z - nz), new P2(a.S - nx, a.Z - nz)
            };
        }

        /// <summary>Primeiro s de s0 para s1 em que a face inferior da perna chega à cota z.
        /// s0 se ela já está acima; null se nunca chega.</summary>
        static double? Meet(List<P2> low, double z, double s0, double s1)
        {
            if (Zat(low, s0) >= z) return s0;
            double step = (s1 - s0) / Math.Max(1, (int)(Math.Abs(s1 - s0) / (1 * CM)));
            double a = s0;
            while ((step > 0 && a < s1) || (step < 0 && a > s1))
            {
                double b = a + step;
                if (Zat(low, b) >= z)
                {
                    for (int k = 0; k < 30; k++)
                    {
                        double m = (a + b) / 2.0;
                        if (Zat(low, m) >= z) b = m; else a = m;
                    }
                    return b;
                }
                a = b;
            }
            return null;
        }

        /// <summary>zsup(s): cota do topo da laje embaixo do ponto s (ou null). Com laje, o banzo
        /// inferior fica apoiado nela.</summary>
        public static Truss DesignTruss(List<Piece> run, Params prm, Func<double, double?> zsup)
        {
            double ht = prm.TercaH, h = prm.TesH;
            double sA = run[0].S0, sB = run[run.Count - 1].S1;
            bool leftEave = run[0].B > 1e-3;
            bool rightEave = run[run.Count - 1].B < -1e-3;
            double trim = prm.TesB / 2.0 + 2 * MM;
            if (!leftEave) sA += trim;
            if (!rightEave) sB -= trim;
            double bl = leftEave ? prm.Beiral : 0.0;
            double br = rightEave ? prm.Beiral : 0.0;
            if (sB - sA < bl + br + 0.4 * M) return null;

            var top = run.Select(p => new Reta(p.A - ht / Math.Max(p.Nz, 0.05), p.B)).ToList();
            var lowL = top.Select(t => new Reta(t.A - h * Math.Sqrt(1 + t.B * t.B), t.B)).ToList();
            var up = PolyFromLines(top, sA, sB);
            var low = PolyFromLines(lowL, sA, sB);
            var ctr = PolyFromLines(top.Select(t => new Reta(t.A - 0.5 * h * Math.Sqrt(1 + t.B * t.B), t.B)).ToList(), sA, sB);
            double sL = sA + bl, sR = sB - br;
            double zb = Math.Min(Zat(ctr, sL), Zat(ctr, sR));
            if (zsup != null)
            {
                int n = Math.Max(2, (int)((sR - sL) / (0.25 * M)) + 1);
                var zs = new List<double>();
                for (int k = 0; k < n; k++)
                {
                    double? z = zsup(sL + (sR - sL) * k / (double)(n - 1));
                    if (z.HasValue) zs.Add(z.Value);
                }
                if (zs.Count > 0)
                {
                    double zl = zs.Max() + h / 2.0;
                    if (zl < zb && zb - zl < 3.0 * M) zb = zl;
                }
            }
            double zbt = zb + h / 2.0;

            var nodes = new List<double> { sL };
            for (int i = 1; i < ctr.Count - 1; i++)
                if (sL + 5 * CM < ctr[i].S && ctr[i].S < sR - 5 * CM)
                    nodes.Add(ctr[i].S);
            nodes.Add(sR);
            var full = new List<double> { nodes[0] };
            for (int i = 1; i < nodes.Count; i++)
            {
                double s = nodes[i], s0 = full[full.Count - 1];
                int n = Math.Max(1, (int)Math.Ceiling((s - s0) / prm.Painel - 1e-6));
                for (int k = 1; k <= n; k++)
                    full.Add(s0 + (s - s0) * k / (double)n);
            }
            var hz = full.Select(s => Zat(ctr, s) - zb).ToList();

            var tr = new Truss { SOff = sL, Vao = sR - sL };
            double big = up.Max(p => p.Z) + 1.0;
            var perna = new List<P2>(up);
            for (int i = low.Count - 1; i >= 0; i--) perna.Add(low[i]);
            tr.Polys.Add(perna);

            var bc = new List<P2>
            {
                new P2(sL - h / 2.0, zb - h / 2.0), new P2(sR + h / 2.0, zb - h / 2.0),
                new P2(sR + h / 2.0, zbt), new P2(sL - h / 2.0, zbt)
            };
            bc = Clip(Clip(bc, -1.0, 0.0, -sA), 1.0, 0.0, sB);
            // Na ponta em que a perna desce até o apoio, a linha (banzo inferior) para onde encontra a
            // perna: sem a cunha de madeira horizontal correndo por baixo dela até o final.
            // Só na tesoura inteira (beiral dos dois lados); na meia tesoura a linha vai até o final.
            double? cl = null, cr = null;
            if (leftEave && rightEave)
            {
                cl = Meet(low, zbt, sL, sR);
                cr = Meet(low, zbt, sR, sL);
            }
            if (cl.HasValue && cr.HasValue && cr.Value - cl.Value > h)
                bc = Clip(Clip(bc, -1.0, 0.0, -cl.Value), 1.0, 0.0, cr.Value);
            tr.Polys.Add(BelowLines(bc, lowL));

            var vert = new Dictionary<int, (double s0, double s1)>();
            for (int i = 0; i < full.Count; i++)
            {
                double s = full[i];
                if (Zat(low, s) - zbt < h) continue;
                double s0 = s - h / 2.0, s1 = s + h / 2.0;
                if (i == 0) { s0 = s; s1 = s + h; }
                else if (i == full.Count - 1) { s0 = s - h; s1 = s; }
                var pv = BelowLines(new List<P2> { new P2(s0, zbt), new P2(s1, zbt), new P2(s1, big), new P2(s0, big) }, lowL);
                if (pv.Count >= 3 && Area(pv) > (1 * CM) * (1 * CM))
                {
                    tr.Polys.Add(pv);
                    vert[i] = (s0, s1);
                }
            }
            for (int i = 0; i < full.Count - 1; i++)
            {
                double h0 = hz[i], h1 = hz[i + 1];
                int ib, it;
                if (h1 > h0 + 1 * CM)
                {
                    if (h0 < h) continue;
                    ib = i; it = i + 1;
                }
                else if (h0 > h1 + 1 * CM)
                {
                    if (h1 < h) continue;
                    ib = i + 1; it = i;
                }
                else if (h0 > 2 * h)
                {
                    ib = i; it = i + 1;
                }
                else continue;
                // no último painel, junto ao apoio, não há montante: a perna já faz o papel da
                // diagonal (a peça viraria uma lasca colada embaixo da perna)
                if (!vert.ContainsKey(ib)) continue;
                double sb = full[ib], st = full[it];
                var pd = Bar(new P2(sb, zb), new P2(st, zb + hz[it]), h, h);
                pd = Clip(pd, 0.0, -1.0, -zbt);
                pd = BelowLines(pd, lowL);
                double d = st > sb ? 1.0 : -1.0;
                {
                    double edge = d > 0 ? vert[ib].s1 : vert[ib].s0;
                    pd = Clip(pd, -d, 0.0, -d * edge);
                }
                if (vert.ContainsKey(it))
                {
                    double edge = d > 0 ? vert[it].s0 : vert[it].s1;
                    pd = Clip(pd, d, 0.0, d * edge);
                }
                pd = Clip(Clip(pd, -1.0, 0.0, -sL), 1.0, 0.0, sR);
                if (pd.Count >= 3 && Area(pd) > (1 * CM) * (1 * CM))
                    tr.Polys.Add(pd);
            }
            tr.Polys = tr.Polys.Where(p => p.Count >= 3).ToList();
            tr.Altura = big - 1.0 - (zb - h / 2.0);
            tr.Zmin = tr.Polys.SelectMany(p => p).Min(p => p.Z);

            var key = string.Join("|", tr.Polys.Select(p => string.Join(";",
                p.Select(q => F((q.S - sL) * 304.8, 0) + "," + F(q.Z * 304.8, 0)))));
            key += "|" + F(prm.TesB * 304.8, 0);
            using (var md5 = MD5.Create())
            {
                var hash = md5.ComputeHash(Encoding.UTF8.GetBytes(key));
                var sb = new StringBuilder();
                foreach (var b in hash) sb.Append(b.ToString("x2"));
                tr.Sig = sb.ToString().Substring(0, 5).ToUpperInvariant();
            }
            return tr;
        }

        // ------------------------------------------------------------ posições das tesouras
        /// <summary>Agrupa as águas pela direção da descida (a menos do sentido). Cada grupo recebe
        /// tesouras no plano dessa direção, que apoiam as terças daquelas águas.</summary>
        public static List<(V2 D, List<RoofFace> Fs)> FaceAxes(List<RoofFace> faces, bool girar)
        {
            var groups = new List<(double a, List<RoofFace> fs)>();
            foreach (var rf in faces)
            {
                if (rf.Nz > 0.9999) continue;
                P3 n = rf.Normal;
                if (Math.Sqrt(n.X * n.X + n.Y * n.Y) < 1e-6) continue;
                double a = Math.Atan2(n.Y, n.X) % Math.PI;
                if (a < 0) a += Math.PI;
                bool achou = false;
                foreach (var g in groups)
                {
                    double da = Math.Abs(g.a - a);
                    if (Math.Min(da, Math.PI - da) < Math.PI / 180.0)
                    {
                        g.fs.Add(rf);
                        achou = true;
                        break;
                    }
                }
                if (!achou) groups.Add((a, new List<RoofFace> { rf }));
            }
            var outp = new List<(V2, List<RoofFace>)>();
            foreach (var g in groups)
            {
                double a = g.a + (girar ? Math.PI / 2.0 : 0.0);
                outp.Add((new V2(Math.Cos(a), Math.Sin(a)), g.fs));
            }
            return outp;
        }

        static double CutLen(List<RoofFace> fs, P3 O, V2 P, V2 D, double q)
            => CutPieces(fs, O, P, D, q).Sum(r => r[r.Count - 1].S1 - r[0].S0);

        static List<double> Dedupe(IEnumerable<double> vals, double tol)
        {
            var outp = new List<double>();
            foreach (var v in vals.OrderBy(x => x))
                if (outp.Count == 0 || v - outp[outp.Count - 1] > tol)
                    outp.Add(v);
            return outp;
        }

        /// <summary>Posições das tesouras ao longo de P: uma em cada mudança do contorno (cantos,
        /// recortes, encontro de cumeeira com espigão) e as intermediárias trecho a trecho.</summary>
        public static List<double> Stations(List<RoofFace> fs, P3 O, V2 P, V2 D, Params prm)
        {
            var ps = fs.SelectMany(rf => rf.Loops).SelectMany(lp => lp)
                       .Select(p => (p.X - O.X) * P.X + (p.Y - O.Y) * P.Y);
            var bps = Dedupe(ps, 1 * CM);
            if (bps.Count < 2) return new List<double>();
            double lo = bps[0], hi = bps[bps.Count - 1];
            var pos = new List<double>();
            for (int k = 0; k < bps.Count - 1; k++)
            {
                double a = bps[k], b = bps[k + 1];
                int n = Math.Max(1, (int)Math.Ceiling((b - a) / prm.TesEsp - 1e-6));
                for (int i = 0; i <= n; i++) pos.Add(a + (b - a) * i / (double)n);
            }
            double d = prm.TesB / 2.0 + 2 * MM;
            double ends = Math.Max(prm.Beiral, d);
            var outp = new List<double>();
            foreach (var p in Dedupe(pos, 5 * CM))
            {
                if (Math.Abs(p - lo) < 1 * CM)
                {
                    if (prm.Extremidades) outp.Add(lo + ends);
                }
                else if (Math.Abs(p - hi) < 1 * CM)
                {
                    if (prm.Extremidades) outp.Add(hi - ends);
                }
                else if (bps.Any(bp => Math.Abs(p - bp) < 1 * CM))
                {
                    outp.Add(CutLen(fs, O, P, D, p + d) > CutLen(fs, O, P, D, p - d) ? p + d : p - d);
                }
                else outp.Add(p);
            }
            return Dedupe(outp, 3 * CM);
        }

        /// <summary>tris = triângulos do topo das lajes embaixo (tesouras apoiadas nelas).</summary>
        public static List<TrussPlan> PlanTrusses(List<RoofFace> faces, Params prm, List<P3[]> tris = null)
        {
            var outp = new List<TrussPlan>();
            P3 O = faces[0].Loops[0][0];
            foreach (var (D, fs) in FaceAxes(faces, prm.Girar))
            {
                var P = new V2(-D.Y, D.X);
                foreach (double uk in Stations(fs, O, P, D, prm))
                {
                    Func<double, double?> zsup = null;
                    if (tris != null && tris.Count > 0)
                    {
                        double bx = O.X + uk * P.X, by = O.Y + uk * P.Y;
                        V2 dd = D;
                        zsup = s => ZSlab(tris, bx + s * dd.X, by + s * dd.Y);
                    }
                    foreach (var run in CutPieces(fs, O, P, D, uk))
                    {
                        var tr = DesignTruss(run, prm, zsup);
                        if (tr != null)
                            outp.Add(new TrussPlan { Tr = tr, Uk = uk, P = P, D = D, O = O });
                    }
                }
            }
            return outp;
        }

        // ------------------------------------------------------------ laje embaixo
        public static double? ZSlab(List<P3[]> tris, double x, double y)
        {
            double? best = null;
            foreach (var t in tris)
            {
                P3 a = t[0], b = t[1], c = t[2];
                double d = (b.Y - c.Y) * (a.X - c.X) + (c.X - b.X) * (a.Y - c.Y);
                if (Math.Abs(d) < 1e-12) continue;
                double l1 = ((b.Y - c.Y) * (x - c.X) + (c.X - b.X) * (y - c.Y)) / d;
                double l2 = ((c.Y - a.Y) * (x - c.X) + (a.X - c.X) * (y - c.Y)) / d;
                double l3 = 1 - l1 - l2;
                if (l1 >= -1e-9 && l2 >= -1e-9 && l3 >= -1e-9)
                {
                    double z = l1 * a.Z + l2 * b.Z + l3 * c.Z;
                    if (best == null || z > best.Value) best = z;
                }
            }
            return best;
        }

        /// <summary>Quanto o telhado precisa subir para nenhuma tesoura entrar na laje.</summary>
        public static double NeededLift(List<TrussPlan> plans, List<P3[]> tris)
        {
            if (tris == null || tris.Count == 0) return 0.0;
            double lift = 0.0;
            double step = 0.25 * M;
            foreach (var pl in plans)
            {
                foreach (var poly in pl.Tr.Polys)
                {
                    for (int i = 0; i < poly.Count; i++)
                    {
                        P2 p = poly[i], q = poly[(i + 1) % poly.Count];
                        double len = Math.Sqrt((q.S - p.S) * (q.S - p.S) + (q.Z - p.Z) * (q.Z - p.Z));
                        int n = Math.Max(1, (int)(len / step));
                        for (int k = 0; k <= n; k++)
                        {
                            double s = p.S + (q.S - p.S) * k / (double)n;
                            double z = p.Z + (q.Z - p.Z) * k / (double)n;
                            double x = pl.O.X + pl.Uk * pl.P.X + s * pl.D.X;
                            double y = pl.O.Y + pl.Uk * pl.P.Y + s * pl.D.Y;
                            double? zt = ZSlab(tris, x, y);
                            if (zt.HasValue && z < zt.Value && z > zt.Value - 2.0 * M)
                                lift = Math.Max(lift, zt.Value - z);
                        }
                    }
                }
            }
            return lift;
        }
    }
}
