using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Autodesk.Revit.DB;
using TelhadoCompleto.Core;

namespace TelhadoCompleto.Revit
{
    /// <summary>Parâmetros de dados (área, telhas, terças, tesouras) gravados nos elementos gerados.
    /// Compartilhados com GUID fixo: o mesmo parâmetro em qualquer projeto, pronto para tabela.
    /// Os GUIDs são os mesmos da versão pyRevit.</summary>
    internal static class Dados
    {
        public enum Tipo { Area, Comprimento, Volume, Inteiro, Texto }

        public class Def
        {
            public string Chave, Nome;
            public Tipo Tipo;
            public Guid Guid;
            public BuiltInCategory Cat;
            public Def(string chave, string nome, Tipo tipo, string guid, BuiltInCategory cat)
            {
                Chave = chave; Nome = nome; Tipo = tipo; Guid = new Guid(guid); Cat = cat;
            }
        }

        const BuiltInCategory R = BuiltInCategory.OST_Roofs;
        const BuiltInCategory G = BuiltInCategory.OST_GenericModel;

        public static readonly Def[] Todos =
        {
            new Def("area", "Área do telhado", Tipo.Area, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f01", R),
            new Def("area_planta", "Área em planta", Tipo.Area, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f02", R),
            new Def("inclinacao", "Inclinação do telhado", Tipo.Texto, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f03", R),
            new Def("telha", "Tipo de telha", Tipo.Texto, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f04", R),
            new Def("qtd_telhas", "Quantidade de telhas", Tipo.Inteiro, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f05", R),
            new Def("telhas_comp", "Telhas por comprimento", Tipo.Texto, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f06", R),
            new Def("cumeeira", "Comprimento da cumeeira", Tipo.Comprimento, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f07", R),
            new Def("pecas_cumeeira", "Peças de cumeeira", Tipo.Inteiro, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f08", R),
            new Def("terca_sec", "Seção das terças", Tipo.Texto, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f09", R),
            new Def("terca_comp", "Comprimento das terças", Tipo.Comprimento, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0a", R),
            new Def("qtd_tesouras", "Quantidade de tesouras", Tipo.Inteiro, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0b", R),
            new Def("tes_vao", "Vão da tesoura", Tipo.Comprimento, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0c", G),
            new Def("tes_altura", "Altura da tesoura", Tipo.Comprimento, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0d", G),
            new Def("tes_sec", "Seção da tesoura", Tipo.Texto, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0e", G),
            new Def("tes_volume", "Volume de madeira", Tipo.Volume, "6b1f6c2a-3d41-4e8b-9a52-0c7e1a9d4f0f", G),
        };

#if REVIT2021
        static ParameterType Spec(Tipo t)
        {
            switch (t)
            {
                case Tipo.Area: return ParameterType.Area;
                case Tipo.Comprimento: return ParameterType.Length;
                case Tipo.Volume: return ParameterType.Volume;
                case Tipo.Inteiro: return ParameterType.Integer;
                default: return ParameterType.Text;
            }
        }
#else
        static ForgeTypeId Spec(Tipo t)
        {
            switch (t)
            {
                case Tipo.Area: return SpecTypeId.Area;
                case Tipo.Comprimento: return SpecTypeId.Length;
                case Tipo.Volume: return SpecTypeId.Volume;
                case Tipo.Inteiro: return SpecTypeId.Int.Integer;
                default: return SpecTypeId.String.Text;
            }
        }
#endif

        static void Vincular(Document doc, Definition df, ElementBinding b, bool novo)
        {
#if REVIT2024_OR_GREATER
            if (novo) doc.ParameterBindings.Insert(df, b, GroupTypeId.Data);
            else doc.ParameterBindings.ReInsert(df, b, GroupTypeId.Data);
#else
            if (novo) doc.ParameterBindings.Insert(df, b, BuiltInParameterGroup.PG_DATA);
            else doc.ParameterBindings.ReInsert(df, b, BuiltInParameterGroup.PG_DATA);
#endif
        }

        /// <summary>Cria/vincula os parâmetros. Precisa de transação aberta.</summary>
        public static void Garantir(Document doc)
        {
            var app = doc.Application;
            var falta = Todos.Where(d => SharedParameterElement.Lookup(doc, d.Guid) == null).ToList();
            if (falta.Count > 0)
            {
                string old = app.SharedParametersFilename;
                string path = Path.Combine(Path.GetTempPath(), "Telhado_parametros.txt");
                File.WriteAllText(path, "");
                try
                {
                    app.SharedParametersFilename = path;
                    DefinitionGroup grp = app.OpenSharedParameterFile().Groups.Create("Telhado");
                    foreach (var d in falta)
                    {
                        var op = new ExternalDefinitionCreationOptions(d.Nome, Spec(d.Tipo)) { GUID = d.Guid };
                        Definition df = grp.Definitions.Create(op);
                        CategorySet cs = app.Create.NewCategorySet();
                        cs.Insert(Category.GetCategory(doc, d.Cat));
                        Vincular(doc, df, app.Create.NewInstanceBinding(cs), true);
                    }
                }
                finally
                {
                    try { app.SharedParametersFilename = old ?? ""; } catch { }
                }
            }
            // parâmetro que já existe mas perdeu o vínculo com a categoria
            foreach (var d in Todos)
            {
                var spe = SharedParameterElement.Lookup(doc, d.Guid);
                if (spe == null) continue;
                Definition df = spe.GetDefinition();
                Category cat = Category.GetCategory(doc, d.Cat);
                if (!(doc.ParameterBindings.get_Item(df) is ElementBinding b))
                {
                    CategorySet cs = app.Create.NewCategorySet();
                    cs.Insert(cat);
                    Vincular(doc, df, app.Create.NewInstanceBinding(cs), true);
                }
                else if (!b.Categories.Contains(cat))
                {
                    b.Categories.Insert(cat);
                    Vincular(doc, df, b, false);
                }
            }
        }

        /// <summary>Grava os valores (unidades internas: pés, pés², pés³).</summary>
        public static void Gravar(Element el, IDictionary<string, object> valores)
        {
            if (el == null) return;
            foreach (var d in Todos)
            {
                if (!valores.TryGetValue(d.Chave, out object v) || v == null) continue;
                Parameter p = el.get_Parameter(d.Guid);
                if (p == null || p.IsReadOnly) continue;
                switch (d.Tipo)
                {
                    case Tipo.Inteiro: p.Set(Convert.ToInt32(v)); break;
                    case Tipo.Texto: p.Set(Convert.ToString(v)); break;
                    default: p.Set(Convert.ToDouble(v)); break;
                }
            }
        }

        public static Dictionary<string, object> So(Dictionary<string, object> src, params string[] chaves)
        {
            var d = new Dictionary<string, object>();
            foreach (var k in chaves)
                if (src.TryGetValue(k, out object v)) d[k] = v;
            return d;
        }

        /// <summary>Soma dos comprimentos dos montantes (terças) da vidraça.</summary>
        public static double ComprimentoTercas(FootPrintRoof roof)
        {
            double total = 0.0;
            CurtainGridSet grids;
            try { grids = roof.CurtainGrids; } catch { return 0.0; }
            if (grids == null) return 0.0;
            foreach (CurtainGrid g in grids)
                foreach (ElementId mid in g.GetMullionIds())
                {
                    try
                    {
                        if (roof.Document.GetElement(mid) is Mullion m && m.LocationCurve != null)
                            total += m.LocationCurve.Length;
                    }
                    catch { }
                }
            return total;
        }

        public static double VolumeTesoura(Truss tr, double b) => tr.Polys.Sum(p => Tesouras.Area(p)) * b;

        public static string Inclinacao(FootPrintRoof roof)
        {
            var vals = new List<string>();
            foreach (double s in Leitura.RoofSlopes(roof))
            {
                string t = U.F(s * 100.0, 1).Replace(".", ",");
                if (t.EndsWith(",0")) t = t.Substring(0, t.Length - 2);
                t += "%";
                if (!vals.Contains(t)) vals.Add(t);
            }
            return string.Join(" / ", vals);
        }
    }
}
