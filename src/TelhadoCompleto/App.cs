using System;
using System.Reflection;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Autodesk.Revit.UI;

namespace TelhadoCompleto
{
    /// <summary>Ponto de entrada do add-in: cria a aba "Telhado" e o botão na ribbon.</summary>
    public class App : IExternalApplication
    {
        public const string NomeAba = "Telhado";

        public Result OnStartup(UIControlledApplication app)
        {
            try { app.CreateRibbonTab(NomeAba); }
            catch (Autodesk.Revit.Exceptions.ArgumentException) { /* aba já existe */ }

            RibbonPanel painel = app.CreateRibbonPanel(NomeAba, "Telhado");
            var botao = new PushButtonData(
                "TelhadoCompleto",
                "Telhado\nCompleto",
                Assembly.GetExecutingAssembly().Location,
                typeof(TelhadoCommand).FullName)
            {
                ToolTip = "Selecione o telhado desenhado por perímetro. Gera as telhas, as terças (vidraça inclinada) e as tesouras (família).",
                LongDescription = "Espaçamentos, seções, tipo de telha, beiral e avanço da telha são escolhidos na janela. " +
                                  "Rodar de novo no mesmo telhado troca as telhas e tesouras antigas.",
                LargeImage = Icone(32),
                Image = Icone(16)
            };
            painel.AddItem(botao);
            return Result.Succeeded;
        }

        public Result OnShutdown(UIControlledApplication app) => Result.Succeeded;

        static BitmapSource Icone(int tamanho)
        {
            try
            {
                using (var st = Assembly.GetExecutingAssembly().GetManifestResourceStream("TelhadoCompleto.icon.png"))
                {
                    var dec = new PngBitmapDecoder(st, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
                    BitmapSource src = dec.Frames[0];
                    double k = tamanho / (double)src.PixelWidth;
                    var bmp = new TransformedBitmap(src, new ScaleTransform(k, k));
                    bmp.Freeze();
                    return bmp;
                }
            }
            catch
            {
                return null;
            }
        }
    }
}
