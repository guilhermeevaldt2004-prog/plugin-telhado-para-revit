using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.Revit.DB;
using TelhadoCompleto.Core;

namespace TelhadoCompleto.Revit
{
    /// <summary>Leitura da geometria do telhado e das lajes.</summary>
    internal static class Leitura
    {
        /// <summary>Inclinações (tangente) das bordas que definem inclinação.</summary>
        public static List<double> RoofSlopes(FootPrintRoof roof)
        {
            var outp = new List<double>();
            ModelCurveArrArray profs = roof.GetProfiles();
            foreach (ModelCurveArray arr in profs)
                foreach (ModelCurve mc in arr)
                {
                    try
                    {
                        if (roof.get_DefinesSlope(mc))
                            outp.Add(roof.get_SlopeAngle(mc));
                    }
                    catch { }
                }
            return outp;
        }

        static IEnumerable<Solid> Solids(GeometryElement geom)
        {
            foreach (GeometryObject g in geom)
            {
                if (g is Solid s && s.Volume > 1e-9)
                    yield return s;
                else if (g is GeometryInstance gi)
                    foreach (var x in Solids(gi.GetInstanceGeometry()))
                        yield return x;
            }
        }

        static void AddTris(Mesh mesh, List<P3[]> dest)
        {
            for (int k = 0; k < mesh.NumTriangles; k++)
            {
                MeshTriangle t = mesh.get_Triangle(k);
                dest.Add(new[] { RU.P(t.get_Vertex(0)), RU.P(t.get_Vertex(1)), RU.P(t.get_Vertex(2)) });
            }
        }

        /// <summary>Faces de baixo (inclinadas ou planas) do telhado básico.</summary>
        public static List<RoofFace> BottomFaces(Element roof)
        {
            var opt = new Options { ComputeReferences = false, DetailLevel = ViewDetailLevel.Fine };
            var outp = new List<RoofFace>();
            foreach (var s in Solids(roof.get_Geometry(opt)))
            {
                foreach (Face face in s.Faces)
                {
                    if (!(face is PlanarFace f)) continue;
                    XYZ n = f.FaceNormal;
                    if (n.Z > -0.02) continue;
                    var rf = new RoofFace
                    {
                        Nz = Math.Abs(n.Z),
                        Normal = new P3(-n.X, -n.Y, -n.Z),
                        Origin = RU.P(f.Origin),
                        Area = f.Area
                    };
                    AddTris(f.Triangulate(), rf.Tris);
                    foreach (CurveLoop cl in f.GetEdgesAsCurveLoops())
                    {
                        var pts = new List<P3>();
                        foreach (Curve c in cl)
                        {
                            var tess = c.Tessellate();
                            for (int i = 0; i < tess.Count - 1; i++) pts.Add(RU.P(tess[i]));
                        }
                        rf.Loops.Add(pts);
                    }
                    outp.Add(rf);
                }
            }
            return outp;
        }

        static RoofType BasicType(Document doc)
        {
            foreach (RoofType t in new FilteredElementCollector(doc).OfClass(typeof(RoofType)))
                if (!RU.IsGlazing(t) && t.GetCompoundStructure() != null)
                    return t;
            throw new Exception("Não há nenhum tipo de telhado básico no projeto para ler a geometria.");
        }

        /// <summary>Lê as faces de baixo. Se o telhado for vidraça, troca para um tipo básico só para
        /// ler (dentro de transação aberta; o chamador volta para a vidraça depois).</summary>
        public static List<RoofFace> ReadRoofSurface(Document doc, FootPrintRoof roof)
        {
            if (RU.IsGlazing(doc.GetElement(roof.GetTypeId())))
            {
                roof.ChangeTypeId(BasicType(doc).Id);
                doc.Regenerate();
            }
            var faces = BottomFaces(roof);
            if (faces.Count == 0)
                throw new Exception("Não consegui ler a geometria do telhado.");
            return faces;
        }

        /// <summary>Triângulos do topo das lajes/pisos embaixo do telhado.</summary>
        public static List<P3[]> SlabTris(Document doc, List<RoofFace> faces)
        {
            var all = faces.SelectMany(rf => rf.Tris).SelectMany(t => t).ToList();
            double x0 = all.Min(p => p.X), x1 = all.Max(p => p.X);
            double y0 = all.Min(p => p.Y), y1 = all.Max(p => p.Y);
            double z0 = all.Min(p => p.Z), z1 = all.Max(p => p.Z);
            var tris = new List<P3[]>();
            var col = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Floors).WhereElementIsNotElementType();
            foreach (Element e in col)
            {
                if (!(e is Floor fl)) continue;
                BoundingBoxXYZ bb = fl.get_BoundingBox(null);
                if (bb == null || bb.Max.X < x0 || bb.Min.X > x1 || bb.Max.Y < y0 || bb.Min.Y > y1) continue;
                if (bb.Max.Z < z0 - 3.0 * U.M || bb.Max.Z > z1) continue;
                IList<Reference> refs;
                try { refs = HostObjectUtils.GetTopFaces(fl); }
                catch { continue; }
                foreach (Reference r in refs)
                {
                    if (fl.GetGeometryObjectFromReference(r) is Face f)
                        AddTris(f.Triangulate(), tris);
                }
            }
            return tris;
        }
    }
}
