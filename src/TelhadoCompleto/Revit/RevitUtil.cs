using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.Revit.DB;
using TelhadoCompleto.Core;

namespace TelhadoCompleto.Revit
{
    internal static class RU
    {
        public const string TAG = "TELHADO_TESOURA:";
        public const string TAG_TELHA = "TELHADO_TELHA:";
        public const string FAM_PREFIX = "Tesoura - ";
        public const string FAM_VAZIO = "Telhado - Painel vazio";
        public const string PANEL_OCULTO = "Telhado - painel oculto (terças)";
        public const string MAT_MADEIRA = "Telhado - Madeira";
        public const string MAT_OCULTO = "Telhado - Oculto";

        public static long IdVal(ElementId id)
        {
#if REVIT2024_OR_GREATER
            return id.Value;
#else
            return id.IntegerValue;
#endif
        }

        static Parameter Gravavel(Element el, BuiltInParameter bip)
        {
            var p = el.get_Parameter(bip);
            return (p == null || p.IsReadOnly) ? null : p;
        }

        public static bool SetP(Element el, BuiltInParameter bip, double v) { var p = Gravavel(el, bip); return p != null && p.Set(v); }
        public static bool SetP(Element el, BuiltInParameter bip, int v) { var p = Gravavel(el, bip); return p != null && p.Set(v); }
        public static bool SetP(Element el, BuiltInParameter bip, ElementId v) { var p = Gravavel(el, bip); return p != null && p.Set(v); }
        public static bool SetP(Element el, BuiltInParameter bip, string v) { var p = Gravavel(el, bip); return p != null && p.Set(v); }

        class Quieto : IFailuresPreprocessor
        {
            public FailureProcessingResult PreprocessFailures(FailuresAccessor accessor)
            {
                foreach (var f in accessor.GetFailureMessages())
                    if (f.GetSeverity() == FailureSeverity.Warning)
                        accessor.DeleteWarning(f);
                return FailureProcessingResult.Continue;
            }
        }

        /// <summary>Só apaga avisos. Erros continuam aparecendo (resolver erros sozinho já apagou
        /// elementos alheios do modelo).</summary>
        public static void Quiet(Transaction t)
        {
            var o = t.GetFailureHandlingOptions();
            o.SetFailuresPreprocessor(new Quieto());
            t.SetFailureHandlingOptions(o);
        }

        public static bool IsGlazing(Element rtype)
            => rtype != null && rtype.get_Parameter(BuiltInParameter.AUTO_PANEL) != null;

        public static ElementId Mat(Document d, string name, byte[] rgb, int transp = 0)
        {
            foreach (Material m in new FilteredElementCollector(d).OfClass(typeof(Material)))
                if (m.Name == name) return m.Id;
            ElementId mid = Autodesk.Revit.DB.Material.Create(d, name);
            var mat = (Material)d.GetElement(mid);
            mat.Color = new Color(rgb[0], rgb[1], rgb[2]);
            if (transp > 0) mat.Transparency = transp;
            return mid;
        }

        public static T ByName<T>(Document doc, string name, Func<T, bool> pred = null) where T : Element
        {
            foreach (T e in new FilteredElementCollector(doc).OfClass(typeof(T)))
                if (e.Name == name && (pred == null || pred(e)))
                    return e;
            return null;
        }

        public static Family FindFamily(Document doc, string name)
            => new FilteredElementCollector(doc).OfClass(typeof(Family)).Cast<Family>().FirstOrDefault(f => f.Name == name);

        public static List<ElementId> Tagged(Document doc, string tag)
        {
            var outp = new List<ElementId>();
            foreach (var cls in new[] { typeof(FamilyInstance), typeof(DirectShape) })
                foreach (Element e in new FilteredElementCollector(doc).OfClass(cls))
                {
                    var p = e.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS);
                    if (p != null && p.AsString() == tag) outp.Add(e.Id);
                }
            return outp;
        }

        public static P3 P(XYZ p) => new P3(p.X, p.Y, p.Z);
        public static XYZ X(P3 p) => new XYZ(p.X, p.Y, p.Z);

        /// <summary>Laço fechado de linhas, sem pontos repetidos.</summary>
        public static CurveLoop Loop(IList<XYZ> P)
        {
            var clean = new List<XYZ> { P[0] };
            for (int i = 1; i < P.Count; i++)
                if (P[i].DistanceTo(clean[clean.Count - 1]) > 0.9 * U.MM)
                    clean.Add(P[i]);
            while (clean.Count > 2 && clean[clean.Count - 1].DistanceTo(clean[0]) <= 0.9 * U.MM)
                clean.RemoveAt(clean.Count - 1);
            var loop = new CurveLoop();
            for (int i = 0; i < clean.Count; i++)
                loop.Append(Line.CreateBound(clean[i], clean[(i + 1) % clean.Count]));
            return loop;
        }
    }
}
