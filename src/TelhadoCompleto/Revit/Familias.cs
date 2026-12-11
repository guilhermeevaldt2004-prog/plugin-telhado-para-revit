using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Autodesk.Revit.ApplicationServices;
using Autodesk.Revit.DB;
using TelhadoCompleto.Core;

namespace TelhadoCompleto.Revit
{
    /// <summary>Famílias geradas: tesouras (Modelo genérico) e painel vazio de parede cortina.</summary>
    internal static class Familias
    {
        static string FindTemplate(Application app, params string[] names)
        {
            string b = app.FamilyTemplatePath ?? "";
            var dirs = new List<string> { b };
            try
            {
                string parent = Path.GetDirectoryName(b.TrimEnd('\\', '/'));
                if (!string.IsNullOrEmpty(parent) && Directory.Exists(parent))
                    dirs.AddRange(Directory.GetDirectories(parent));
            }
            catch { }
            foreach (var nm in names)
                foreach (var d in dirs)
                {
                    string p = Path.Combine(d, nm);
                    if (File.Exists(p)) return p;
                }
            throw new Exception($"Não achei o template de família '{names[0]}' em {b}");
        }

        static Solid Extrude(List<P2> polySz, double b)
        {
            var loops = new List<CurveLoop> { RU.Loop(polySz.Select(p => new XYZ(p.S, -b / 2.0, p.Z)).ToList()) };
            return GeometryCreationUtilities.CreateExtrusionGeometry(loops, XYZ.BasisY, b);
        }

        static List<Solid> TrussSolids(Truss tr, double b, double zref)
        {
            var outp = new List<Solid>();
            foreach (var poly in tr.Polys)
            {
                try { outp.Add(Extrude(poly.Select(p => new P2(p.S - tr.SOff, p.Z - zref)).ToList(), b)); }
                catch { }
            }
            return outp;
        }

        class LoadOpts : IFamilyLoadOptions
        {
            public bool OnFamilyFound(bool familyInUse, out bool overwriteParameterValues)
            {
                overwriteParameterValues = true;
                return true;
            }

            public bool OnSharedFamilyFound(Family sharedFamily, bool familyInUse, out FamilySource source, out bool overwriteParameterValues)
            {
                source = FamilySource.Family;
                overwriteParameterValues = true;
                return true;
            }
        }

        static Family SaveLoad(Document doc, Document fdoc, string name)
        {
            string folder = Path.Combine(Path.GetTempPath(), "Telhado_familias");
            Directory.CreateDirectory(folder);
            try
            {
                fdoc.SaveAs(Path.Combine(folder, Sanitize(name) + ".rfa"), new SaveAsOptions { OverwriteExistingFile = true });
            }
            catch { }
            return fdoc.LoadFamily(doc, new LoadOpts());
        }

        static string Sanitize(string name)
        {
            foreach (char c in Path.GetInvalidFileNameChars()) name = name.Replace(c, '_');
            return name;
        }

        static void Rename(Document doc, Family fam, string name, string tname = null)
        {
            if (fam == null) return;
            if (fam.Name == name && tname == null) return;
            using (var t = new Transaction(doc, "Renomear família"))
            {
                t.Start();
                if (fam.Name != name) fam.Name = name;
                if (tname != null)
                    foreach (var sid in fam.GetFamilySymbolIds())
                    {
                        var s = doc.GetElement(sid);
                        if (s.Name != tname) s.Name = tname;
                    }
                t.Commit();
            }
        }

        public static string TrussFamilyName(Truss tr, Params prm)
            => $"{RU.FAM_PREFIX}vão {U.Fmt(tr.Vao)} m - {U.FmtCm(prm.TesB)}x{U.FmtCm(prm.TesH)} - {tr.Sig}";

        /// <summary>Gera a família da tesoura e carrega no projeto. Não pode haver transação aberta em doc.</summary>
        public static Family BuildTrussFamily(Document doc, Truss tr, Params prm, double zref)
        {
            string name = TrussFamilyName(tr, prm);
            Application app = doc.Application;
            Document fdoc = app.NewFamilyDocument(FindTemplate(app, "Modelo genérico métrico.rft", "Metric Generic Model.rft"));
            Family fam;
            try
            {
                using (var t = new Transaction(fdoc, "Tesoura"))
                {
                    t.Start();
                    ElementId mid = RU.Mat(fdoc, RU.MAT_MADEIRA, new byte[] { 170, 122, 74 });
                    foreach (var s in TrussSolids(tr, prm.TesB, zref))
                    {
                        var ff = FreeFormElement.Create(fdoc, s);
                        RU.SetP(ff, BuiltInParameter.MATERIAL_ID_PARAM, mid);
                    }
                    FamilyManager fm = fdoc.FamilyManager;
                    string tname = $"{U.FmtCm(prm.TesB)}x{U.FmtCm(prm.TesH)} cm";
                    if (fm.CurrentType == null) fm.NewType(tname);
                    else fm.RenameCurrentType(tname);
                    FamilyParameter fp = fm.get_Parameter(BuiltInParameter.ALL_MODEL_DESCRIPTION);
                    if (fp != null)
                        fm.Set(fp, $"Tesoura de madeira - vão {U.Fmt(tr.Vao)} m, altura {U.Fmt(tr.Altura)} m, seção {U.FmtCm(prm.TesB)}x{U.FmtCm(prm.TesH)} cm");
                    t.Commit();
                }
                fam = SaveLoad(doc, fdoc, name);
            }
            finally
            {
                fdoc.Close(false);
            }
            Rename(doc, fam, name);
            return fam;
        }

        /// <summary>Família de painel de parede cortina sem geometria (painel vazio). Sem transação aberta.</summary>
        public static FamilySymbol EmptyPanelSymbol(Document doc)
        {
            Family fam = RU.FindFamily(doc, RU.FAM_VAZIO);
            if (fam == null)
            {
                Application app = doc.Application;
                Document fdoc = app.NewFamilyDocument(FindTemplate(app, "Painel de parede cortina métrico.rft", "Metric Curtain Wall Panel.rft"));
                try { fam = SaveLoad(doc, fdoc, RU.FAM_VAZIO); }
                finally { fdoc.Close(false); }
                Rename(doc, fam, RU.FAM_VAZIO, "Vazio");
            }
            var sym = (FamilySymbol)doc.GetElement(fam.GetFamilySymbolIds().First());
            if (!sym.IsActive)
            {
                using (var t = new Transaction(doc, "Ativar painel vazio"))
                {
                    t.Start();
                    sym.Activate();
                    t.Commit();
                }
            }
            return sym;
        }
    }
}
