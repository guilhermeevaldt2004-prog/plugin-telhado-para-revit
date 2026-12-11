using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using TelhadoCompleto.Core;

namespace TelhadoCompleto.Revit
{
    public class Resultado
    {
        public int Tesouras;
        public List<string> Familias = new List<string>();
        public List<string> Avisos = new List<string>();
        public string Tipo = "";
        public int Removidas;
        public double Subiu;
        public SortedDictionary<double, int> Telhas = new SortedDictionary<double, int>();
        public string Telha = "";
        public (double comp, int pecas)? Cumeeira;
        public double Area, AreaPlanta, TercaComp, Madeira;
    }

    public static class Motor
    {
        /// <summary>Faz tudo. Não pode haver transação aberta.</summary>
        public static Resultado Run(Document doc, FootPrintRoof roof, Params prm)
        {
            var res = new Resultado();
            if (prm.Embutido) prm.Beiral = 0.0;
            var level = (Level)doc.GetElement(roof.LevelId);
            double zref = level.Elevation;
            string rid = RU.IdVal(roof.Id).ToString();
            Telha tl = Telha.Todas[prm.Telha];
            string tagTelha = RU.TAG_TELHA + rid;

            using (var tg = new TransactionGroup(doc, "Telhado completo"))
            {
                tg.Start();
                try
                {
                    FamilySymbol empty = Familias.EmptyPanelSymbol(doc);
                    List<TrussPlan> plans;
                    using (var t = new Transaction(doc, "Telhado - telhas e terças"))
                    {
                        t.Start();
                        RU.Quiet(t);
                        var faces = Leitura.ReadRoofSurface(doc, roof);
                        plans = prm.TesOn ? Tesouras.PlanTrusses(faces, prm) : new List<TrussPlan>();
                        if (prm.TesOn && prm.ApoiarLaje && plans.Count > 0)
                        {
                            var tris = Leitura.SlabTris(doc, faces);
                            double lift = Tesouras.NeededLift(plans, tris);
                            if (lift > 1 * U.MM)
                            {
                                lift = Math.Ceiling(lift / (5 * U.MM)) * 5 * U.MM;
                                var p = roof.get_Parameter(BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM);
                                p.Set(p.AsDouble() + lift);
                                doc.Regenerate();
                                faces = Leitura.ReadRoofSurface(doc, roof);
                                res.Subiu = lift;
                                tris = Leitura.SlabTris(doc, faces);
                            }
                            plans = Tesouras.PlanTrusses(faces, prm, tris);
                        }
                        var gt = Tercas.GlazingType(doc, prm, Tercas.HiddenPanel(doc).Id);
                        roof.ChangeTypeId(gt.Id);
                        doc.Regenerate();
                        Tercas.SplitCells(doc, roof);
                        Tercas.EmptyRectPanels(doc, roof, empty);
                        res.Tipo = gt.Name;
                        var old = RU.Tagged(doc, tagTelha);
                        if (old.Count > 0) doc.Delete(old);
                        try { Dados.Garantir(doc); }
                        catch (Exception ex) { res.Avisos.Add($"Não consegui criar os parâmetros de dados ({ex.Message})."); }
                        res.Area = faces.Sum(f => f.Area);
                        res.AreaPlanta = faces.Sum(f => f.Area * f.Nz);
                        res.TercaComp = Dados.ComprimentoTercas(roof);
                        var dados = new Dictionary<string, object>
                        {
                            ["area"] = res.Area,
                            ["area_planta"] = res.AreaPlanta,
                            ["inclinacao"] = Dados.Inclinacao(roof),
                            ["terca_sec"] = $"{U.FmtCm(prm.TercaB)}x{U.FmtCm(prm.TercaH)} cm",
                            ["terca_comp"] = res.TercaComp,
                        };
                        Element dsEl = null, csEl = null;
                        if (prm.TelhaOn)
                        {
                            var (ds, qty) = TelhasGeo.BuildTiles(doc, faces, tl, tagTelha, prm.Avanco);
                            dsEl = ds;
                            res.Telha = tl.Nome;
                            res.Telhas = qty;
                            dados["telha"] = tl.Nome;
                            dados["qtd_telhas"] = qty.Values.Sum();
                            dados["telhas_comp"] = string.Join(", ", qty.Select(kv => $"{kv.Value} un. de {U.F(kv.Key, 2).Replace(".", ",")} m"));
                            if (ds == null) res.Avisos.Add("Não consegui gerar as telhas.");
                            if (prm.Cumeeira)
                            {
                                var (cs, L, pecas) = TelhasGeo.BuildCaps(doc, faces, tl, tagTelha);
                                csEl = cs;
                                if (cs != null)
                                {
                                    res.Cumeeira = (L, pecas);
                                    dados["cumeeira"] = L;
                                    dados["pecas_cumeeira"] = pecas;
                                }
                            }
                        }
                        if (prm.TesOn) dados["qtd_tesouras"] = plans.Count;
                        Dados.Gravar(roof, dados);
                        Dados.Gravar(dsEl, Dados.So(dados, "area", "area_planta", "inclinacao", "telha", "qtd_telhas", "telhas_comp"));
                        Dados.Gravar(csEl, Dados.So(dados, "telha", "cumeeira", "pecas_cumeeira"));
                        var sl = Leitura.RoofSlopes(roof).Select(s => s * 100.0).ToList();
                        if (prm.TelhaOn && sl.Count > 0 && sl.Min() < tl.IMin - 1e-6)
                            res.Avisos.Add($"Inclinação {U.F(sl.Min(), 0)}% abaixo da mínima recomendada para {tl.Nome} ({U.F(tl.IMin, 0)}%).");
                        if (prm.TelhaOn && !string.IsNullOrEmpty(tl.Obs))
                            res.Avisos.Add($"{tl.Nome}: {tl.Obs}.");
                        t.Commit();
                    }

                    if (prm.TesOn)
                    {
                        var syms = new Dictionary<string, FamilySymbol>();
                        foreach (var pl in plans)
                        {
                            string name = Familias.TrussFamilyName(pl.Tr, prm);
                            if (syms.ContainsKey(name)) continue;
                            Family fam = RU.FindFamily(doc, name);
                            if (fam == null)
                            {
                                fam = Familias.BuildTrussFamily(doc, pl.Tr, prm, zref);
                                res.Familias.Add(name);
                            }
                            syms[name] = (FamilySymbol)doc.GetElement(fam.GetFamilySymbolIds().First());
                        }
                        using (var t = new Transaction(doc, "Telhado - tesouras"))
                        {
                            t.Start();
                            RU.Quiet(t);
                            var old = RU.Tagged(doc, RU.TAG + rid);
                            if (old.Count > 0)
                            {
                                doc.Delete(old);
                                res.Removidas = old.Count;
                            }
                            foreach (var pl in plans)
                            {
                                V2 u = pl.P, v = pl.D;
                                double ang = Math.Atan2(v.Y, v.X);
                                var sym = syms[Familias.TrussFamilyName(pl.Tr, prm)];
                                if (!sym.IsActive) sym.Activate();
                                var pt = new XYZ(pl.O.X + pl.Uk * u.X + pl.Tr.SOff * v.X,
                                                 pl.O.Y + pl.Uk * u.Y + pl.Tr.SOff * v.Y, zref);
                                var fi = doc.Create.NewFamilyInstance(pt, sym, level, StructuralType.NonStructural);
                                if (Math.Abs(ang) > 1e-9)
                                    ElementTransformUtils.RotateElement(doc, fi.Id, Line.CreateBound(pt, pt + XYZ.BasisZ), ang);
                                RU.SetP(fi, BuiltInParameter.INSTANCE_ELEVATION_PARAM, 0.0);
                                RU.SetP(fi, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS, RU.TAG + rid);
                                double vol = Dados.VolumeTesoura(pl.Tr, prm.TesB);
                                Dados.Gravar(fi, new Dictionary<string, object>
                                {
                                    ["tes_vao"] = pl.Tr.Vao,
                                    ["tes_altura"] = pl.Tr.Altura,
                                    ["tes_sec"] = $"{U.FmtCm(prm.TesB)}x{U.FmtCm(prm.TesH)} cm",
                                    ["tes_volume"] = vol,
                                });
                                res.Madeira += vol;
                                res.Tesouras++;
                            }
                            t.Commit();
                        }
                    }
                    tg.Assimilate();
                }
                catch
                {
                    if (tg.HasStarted() && !tg.HasEnded()) tg.RollBack();
                    throw;
                }
            }
            return res;
        }
    }
}
