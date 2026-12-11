using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows.Interop;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Selection;
using TelhadoCompleto.Core;
using TelhadoCompleto.Revit;
using TelhadoCompleto.UI;

namespace TelhadoCompleto
{
    [Transaction(TransactionMode.Manual)]
    public class TelhadoCommand : IExternalCommand
    {
        const string TITLE = "Telhado completo";

        class RoofFilter : ISelectionFilter
        {
            public bool AllowElement(Element el) => el is FootPrintRoof;
            public bool AllowReference(Reference r, XYZ p) => false;
        }

        static List<FootPrintRoof> GetRoofs(UIDocument uidoc)
        {
            Document doc = uidoc.Document;
            var roofs = uidoc.Selection.GetElementIds().Select(doc.GetElement).OfType<FootPrintRoof>().ToList();
            if (roofs.Count > 0) return roofs;
            try
            {
                var r = uidoc.Selection.PickObject(ObjectType.Element, new RoofFilter(), "Selecione o telhado (desenhado por perímetro)");
                return new List<FootPrintRoof> { (FootPrintRoof)doc.GetElement(r.ElementId) };
            }
            catch (Autodesk.Revit.Exceptions.OperationCanceledException)
            {
                return new List<FootPrintRoof>();
            }
        }

        static string M2(double v) => U.F(v, 2).Replace(".", ",");

        public Result Execute(ExternalCommandData data, ref string message, ElementSet elements)
        {
            UIDocument uidoc = data.Application.ActiveUIDocument;
            if (uidoc == null || uidoc.Document.IsFamilyDocument)
            {
                TaskDialog.Show(TITLE, "Abra um projeto (não uma família) para usar o Telhado completo.");
                return Result.Cancelled;
            }
            Document doc = uidoc.Document;
            var roofs = GetRoofs(uidoc);
            if (roofs.Count == 0) return Result.Cancelled;

            var dlg = new TelhadoWindow();
            new WindowInteropHelper(dlg).Owner = data.Application.MainWindowHandle;
            if (dlg.ShowDialog() != true || dlg.Params == null) return Result.Cancelled;
            Params prm = dlg.Params;

            var lines = new List<string>();
            foreach (var roof in roofs)
            {
                long id = RU.IdVal(roof.Id);
                Resultado r;
                try
                {
                    r = Motor.Run(doc, roof, prm);
                }
                catch (Exception ex)
                {
                    Log(ex);
                    lines.Add($"Telhado {id}: não alterado ({ex.Message}).");
                    continue;
                }
                lines.Add($"Telhado {id}:");
                if (r.Area > 0)
                    lines.Add($"   Área do telhado: {M2(r.Area * 0.3048 * 0.3048)} m² (em planta {M2(r.AreaPlanta * 0.3048 * 0.3048)} m²).");
                lines.Add($"   Terças: vidraça inclinada \"{r.Tipo}\", {U.F(r.TercaComp * 0.3048, 1).Replace(".", ",")} m no total.");
                if (!string.IsNullOrEmpty(r.Telha))
                {
                    string q = string.Join(", ", r.Telhas.Select(kv => $"{kv.Value} un. de {M2(kv.Key)} m"));
                    lines.Add($"   Telhas: {r.Telha} (aprox. {q}).");
                    if (r.Cumeeira.HasValue)
                        lines.Add($"   Cumeeira/espigão: {M2(r.Cumeeira.Value.comp * 0.3048)} m, aprox. {r.Cumeeira.Value.pecas} peça(s).");
                    else if (prm.Cumeeira)
                        lines.Add("   Cumeeira: nenhuma cumeeira encontrada (telhado de 1 água?).");
                }
                if (prm.TesOn)
                {
                    string t = $"   Tesouras: {r.Tesouras} colocada(s)";
                    if (r.Madeira > 0) t += $", {M2(r.Madeira * Math.Pow(0.3048, 3))} m³ de madeira";
                    if (r.Removidas > 0) t += $", {r.Removidas} antiga(s) trocada(s)";
                    lines.Add(t + ".");
                }
                if (r.Subiu > 0)
                    lines.Add($"   Havia laje embaixo: o telhado subiu {U.F(r.Subiu * 30.48, 1).Replace(".", ",")} cm para a tesoura ficar apoiada nela.");
                if (r.Familias.Count > 0)
                    lines.Add("   Famílias criadas: " + string.Join(", ", r.Familias));
                foreach (var a in r.Avisos)
                    lines.Add("   Atenção: " + a);
            }
            lines.Add("");
            lines.Add("Os dados (área, inclinação, telhas, terças, cumeeira, tesouras) ficam nas propriedades do telhado, das telhas e de cada tesoura, no grupo Dados, prontos para tabela.");
            lines.Add("Para refazer com outros valores, selecione o telhado e rode de novo: telhas e tesouras antigas são trocadas. Ctrl+Z desfaz.");

            var td = new TaskDialog(TITLE) { MainInstruction = "Telhado completo", MainContent = string.Join("\n", lines) };
            td.Show();
            return Result.Succeeded;
        }

        static void Log(Exception ex)
        {
            try
            {
                Directory.CreateDirectory(Config.Pasta);
                File.AppendAllText(Path.Combine(Config.Pasta, "erros.log"), $"{DateTime.Now:yyyy-MM-dd HH:mm:ss}\n{ex}\n\n");
            }
            catch { }
        }
    }
}
