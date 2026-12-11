using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.Revit.DB;
using TelhadoCompleto.Core;

namespace TelhadoCompleto.Revit
{
    /// <summary>Terças: o telhado vira vidraça inclinada só com montantes.</summary>
    internal static class Tercas
    {
        static MullionType RectMullionBase(Document doc)
        {
            foreach (MullionType m in new FilteredElementCollector(doc).OfClass(typeof(MullionType)))
                if (m.get_Parameter(BuiltInParameter.RECT_MULLION_THICK) != null)
                    return m;
            throw new Exception("O projeto não tem nenhum tipo de 'Montante retangular' para gerar as terças.");
        }

        static MullionType TercaType(Document doc, Params prm)
        {
            string name = $"Terça {U.FmtCm(prm.TercaB)}x{U.FmtCm(prm.TercaH)} cm";
            var mt = RU.ByName<MullionType>(doc, name, e => e.get_Parameter(BuiltInParameter.RECT_MULLION_THICK) != null)
                     ?? (MullionType)RectMullionBase(doc).Duplicate(name);
            RU.SetP(mt, BuiltInParameter.RECT_MULLION_THICK, prm.TercaH);
            RU.SetP(mt, BuiltInParameter.RECT_MULLION_WIDTH1, prm.TercaB / 2.0);
            RU.SetP(mt, BuiltInParameter.RECT_MULLION_WIDTH2, prm.TercaB / 2.0);
            RU.SetP(mt, BuiltInParameter.MULLION_OFFSET, -prm.TercaH / 2.0);
            RU.SetP(mt, BuiltInParameter.MATERIAL_ID_PARAM, RU.Mat(doc, RU.MAT_MADEIRA, new byte[] { 170, 122, 74 }));
            return mt;
        }

        /// <summary>Painel de sistema fino e transparente, escondido sob as terças (só nas células não
        /// retangulares, onde o Revit não aceita a família de painel vazio).</summary>
        public static PanelType HiddenPanel(Document doc)
        {
            var pt = RU.ByName<PanelType>(doc, RU.PANEL_OCULTO);
            if (pt == null)
            {
                PanelType b = new FilteredElementCollector(doc).OfClass(typeof(PanelType)).Cast<PanelType>()
                    .FirstOrDefault(p => p.get_Parameter(BuiltInParameter.CURTAIN_WALL_SYSPANEL_THICKNESS) != null);
                if (b == null) throw new Exception("O projeto não tem nenhum 'Painel do sistema'.");
                pt = (PanelType)b.Duplicate(RU.PANEL_OCULTO);
            }
            RU.SetP(pt, BuiltInParameter.CURTAIN_WALL_SYSPANEL_THICKNESS, 0.0);
            RU.SetP(pt, BuiltInParameter.CURTAIN_WALL_SYSPANEL_OFFSET, -1 * U.MM);
            RU.SetP(pt, BuiltInParameter.MATERIAL_ID_PARAM, RU.Mat(doc, RU.MAT_OCULTO, new byte[] { 200, 200, 200 }, 100));
            return pt;
        }

        public static RoofType GlazingType(Document doc, Params prm, ElementId panelId)
        {
            RoofType b = new FilteredElementCollector(doc).OfClass(typeof(RoofType)).Cast<RoofType>().FirstOrDefault(RU.IsGlazing);
            if (b == null) throw new Exception("O projeto não tem o tipo de sistema 'Vidraça inclinada'.");
            string name = $"Terças {U.FmtCm(prm.TercaB)}x{U.FmtCm(prm.TercaH)} a cada {U.Fmt(prm.TercaEsp)} m{(prm.TercaMax ? "" : " (fixo)")}";
            var gt = RU.ByName<RoofType>(doc, name, RU.IsGlazing) ?? (RoofType)b.Duplicate(name);
            var mt = TercaType(doc, prm);
            var nada = ElementId.InvalidElementId;
            RU.SetP(gt, BuiltInParameter.AUTO_PANEL, panelId);
            RU.SetP(gt, BuiltInParameter.SPACING_LAYOUT_1, 0);
            RU.SetP(gt, BuiltInParameter.SPACING_LAYOUT_2, prm.TercaMax ? 3 : 1);
            RU.SetP(gt, BuiltInParameter.SPACING_LENGTH_2, prm.TercaEsp);
            foreach (var bip in new[] { BuiltInParameter.AUTO_MULLION_INTERIOR_GRID1, BuiltInParameter.AUTO_MULLION_BORDER1_GRID1, BuiltInParameter.AUTO_MULLION_BORDER2_GRID1 })
                RU.SetP(gt, bip, nada);
            RU.SetP(gt, BuiltInParameter.AUTO_MULLION_INTERIOR_GRID2, mt.Id);
            foreach (var bip in new[] { BuiltInParameter.AUTO_MULLION_BORDER1_GRID2, BuiltInParameter.AUTO_MULLION_BORDER2_GRID2 })
                RU.SetP(gt, bip, prm.TercaBordas ? mt.Id : nada);
            return gt;
        }

        static List<XYZ> CellPts(CurtainCell cell)
        {
            var pts = new List<XYZ>();
            foreach (CurveArray arr in cell.CurveLoops)
                foreach (Curve c in arr)
                    pts.Add(c.GetEndPoint(0));
            return pts;
        }

        static bool IsRect(List<XYZ> pts)
        {
            if (pts.Count != 4) return false;
            for (int i = 0; i < 4; i++)
            {
                XYZ a = pts[(i + 3) % 4] - pts[i];
                XYZ b = pts[(i + 1) % 4] - pts[i];
                if (a.GetLength() < 1e-6 || b.GetLength() < 1e-6) return false;
                if (Math.Abs(a.Normalize().DotProduct(b.Normalize())) > 1e-3) return false;
            }
            return true;
        }

        /// <summary>Passa linhas de grade (sem montante) ao longo da água pelos cantos das células não
        /// retangulares (recortes do perímetro, espigões), para sobrar o mínimo de célula não retangular.</summary>
        public static int SplitCells(Document doc, FootPrintRoof roof)
        {
            int n = 0;
            foreach (CurtainGrid cg in roof.CurtainGrids)
            {
                var pts = new List<(XYZ p, XYZ h)>();
                foreach (CurtainCell cell in cg.GetCurtainCells())
                {
                    var cp = CellPts(cell);
                    if (cp.Count >= 3 && !IsRect(cp))
                    {
                        XYZ nv = (cp[1] - cp[0]).CrossProduct(cp[2] - cp[0]);
                        XYZ h = new XYZ(nv.X, nv.Y, 0);
                        h = h.GetLength() > 1e-9 ? h.Normalize() : XYZ.BasisX;
                        foreach (var p in cp) pts.Add((p, h));
                    }
                }
                var done = new List<XYZ>();
                foreach (var (p, h) in pts)
                {
                    if (done.Any(q => p.DistanceTo(q) < 1 * U.CM)) continue;
                    done.Add(p);
                    foreach (double k in new[] { 0.0, 2 * U.CM, -2 * U.CM })
                    {
                        try
                        {
                            cg.AddGridLine(false, p + h * k, false);
                            n++;
                            break;
                        }
                        catch { }
                    }
                }
            }
            if (n > 0) doc.Regenerate();
            return n;
        }

        /// <summary>Troca os painéis retangulares pela família de painel vazio.</summary>
        public static int EmptyRectPanels(Document doc, FootPrintRoof roof, FamilySymbol sym)
        {
            int n = 0;
            foreach (CurtainGrid cg in roof.CurtainGrids)
            {
                foreach (ElementId pid in cg.GetPanelIds())
                {
                    if (!(doc.GetElement(pid) is Panel p)) continue;
                    var w = p.get_Parameter(BuiltInParameter.CURTAIN_WALL_PANELS_WIDTH);
                    var h = p.get_Parameter(BuiltInParameter.CURTAIN_WALL_PANELS_HEIGHT);
                    var a = p.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED);
                    if (w == null || h == null || a == null || a.AsDouble() <= 0) continue;
                    if (Math.Abs(w.AsDouble() * h.AsDouble() - a.AsDouble()) > 0.01 * a.AsDouble()) continue;
                    try
                    {
                        if (p.Pinned) p.Pinned = false;
                        p.ChangeTypeId(sym.Id);
                        n++;
                    }
                    catch { }
                }
            }
            return n;
        }
    }
}
