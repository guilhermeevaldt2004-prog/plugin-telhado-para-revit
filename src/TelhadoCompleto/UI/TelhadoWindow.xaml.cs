using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using TelhadoCompleto.Core;

namespace TelhadoCompleto.UI
{
    public partial class TelhadoWindow : Window
    {
        public Params Params { get; private set; }
        readonly Config cfg = Config.Load();

        public TelhadoWindow()
        {
            InitializeComponent();
            foreach (var t in Telha.Todas) cb_telha.Items.Add(t.Nome);
            var nomes = Telha.Todas.Select(t => t.Nome).ToList();
            int it = nomes.IndexOf(cfg.Get("telha", nomes[0]));
            cb_telha.SelectedIndex = it >= 0 ? it : 0;
            cb_telha.SelectionChanged += (s, e) => OnTelha();
            OnTelha();
            cb_tipo.SelectedIndex = cfg.GetInt("tipo", 0, 1);
            cb_tipo.SelectionChanged += (s, e) => OnTipo();
            chk_laje.IsChecked = cfg.GetBool("laje", true);
            chk_telha.IsChecked = cfg.GetBool("telha_on", true);
            tb_avanco.Text = cfg.Get("avanco", "10");
            chk_cumeeira.IsChecked = cfg.GetBool("cumeeira", true);
            cb_terca.Text = cfg.Get("terca", "6x12");
            tb_terca_esp.Text = cfg.Get("terca_esp", "1,20");
            cb_terca_dist.SelectedIndex = cfg.GetInt("terca_dist", 0, 1);
            chk_bordas.IsChecked = cfg.GetBool("bordas", true);
            chk_tes.IsChecked = cfg.GetBool("tes_on", true);
            tb_tes_esp.Text = cfg.Get("tes_esp", "3,00");
            cb_tes.Text = cfg.Get("tes_sec", "6x12");
            tb_painel.Text = cfg.Get("painel", "1,50");
            tb_beiral.Text = cfg.Get("beiral", "0,60");
            chk_ext.IsChecked = cfg.GetBool("ext", true);
            chk_girar.IsChecked = false;
            OnTipo();
        }

        static string Mm(double vPes)
        {
            string s = U.F(vPes * 304.8, 1).Replace(".", ",");
            return s.EndsWith(",0") ? s.Substring(0, s.Length - 2) : s;
        }

        void OnTipo()
        {
            bool emb = cb_tipo.SelectedIndex == 1;
            tb_beiral.IsEnabled = !emb;
            tx_tipo.Text = emb
                ? "Desenhe o perímetro pela face interna da platibanda. As tesouras vão de borda a borda, apoiadas nas paredes, sem beiral; a calha fica entre o telhado e a platibanda."
                : "Desenhe o perímetro pela ponta do beiral. As tesouras apoiam a distância do \"Beiral\" para dentro da borda e o banzo superior continua até a ponta.";
        }

        void OnTelha()
        {
            var t = Telha.Todas[Math.Max(0, cb_telha.SelectedIndex)];
            string txt = $"Onda {Mm(t.Passo)} mm x altura {Mm(t.Altura)} mm, largura útil {Mm(t.Util)} mm. Inclinação mínima recomendada: {U.F(t.IMin, 0)}%.";
            if (!string.IsNullOrEmpty(t.Obs)) txt += " Obs.: " + t.Obs + ".";
            tx_telha.Text = txt;
        }

        static double Num(string text, string name, double lo, double hi)
        {
            if (!double.TryParse((text ?? "").Trim().Replace(",", "."), System.Globalization.NumberStyles.Float, U.Inv, out double v))
                throw new ArgumentException($"Valor inválido em \"{name}\": {text}");
            if (v < lo - 1e-9 || v > hi + 1e-9)
                throw new ArgumentException($"\"{name}\" deve estar entre {U.F(lo, 2).Replace(".", ",")} e {U.F(hi, 2).Replace(".", ",")}.");
            return v;
        }

        static (double b, double h) Section(string text, string name)
        {
            string t = (text ?? "").ToLowerInvariant().Replace(" ", "").Replace(",", ".").Replace("cm", "");
            var parts = t.Replace("*", "x").Split('x');
            if (parts.Length < 2
                || !double.TryParse(parts[0], System.Globalization.NumberStyles.Float, U.Inv, out double b)
                || !double.TryParse(parts[1], System.Globalization.NumberStyles.Float, U.Inv, out double h))
                throw new ArgumentException($"Seção inválida em \"{name}\": use largura x altura em cm, ex. 6x12.");
            if (!(2 <= b && b <= 30 && 4 <= h && h <= 60))
                throw new ArgumentException($"Seção fora do comum em \"{name}\": {b}x{h} cm.");
            return (b * U.CM, h * U.CM);
        }

        void OnOk(object sender, RoutedEventArgs e)
        {
            var prm = new Params();
            try
            {
                prm.Telha = cb_telha.SelectedIndex;
                prm.TelhaOn = chk_telha.IsChecked == true;
                prm.Embutido = cb_tipo.SelectedIndex == 1;
                prm.ApoiarLaje = chk_laje.IsChecked == true;
                prm.Avanco = Num(tb_avanco.Text, "avanço da telha", 0, 60) * U.CM;
                prm.Cumeeira = chk_cumeeira.IsChecked == true;
                (prm.TercaB, prm.TercaH) = Section(cb_terca.Text, "terças");
                prm.TercaEsp = Num(tb_terca_esp.Text, "espaçamento das terças", 0.3, 4.0) * U.M;
                prm.TercaMax = cb_terca_dist.SelectedIndex != 1;
                prm.TercaBordas = chk_bordas.IsChecked == true;
                prm.TesOn = chk_tes.IsChecked == true;
                prm.TesEsp = Num(tb_tes_esp.Text, "espaçamento das tesouras", 0.5, 8.0) * U.M;
                (prm.TesB, prm.TesH) = Section(cb_tes.Text, "tesouras");
                prm.Painel = Num(tb_painel.Text, "painel máximo", 0.5, 4.0) * U.M;
                prm.Beiral = prm.Embutido ? 0.0 : Num(tb_beiral.Text, "beiral", 0.0, 3.0) * U.M;
                prm.Extremidades = chk_ext.IsChecked == true;
                prm.Girar = chk_girar.IsChecked == true;
            }
            catch (ArgumentException ex)
            {
                MessageBox.Show(this, ex.Message, "Telhado completo", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            cfg.Set("telha", Telha.Todas[prm.Telha].Nome);
            cfg.Set("telha_on", prm.TelhaOn);
            cfg.Set("tipo", cb_tipo.SelectedIndex);
            cfg.Set("laje", prm.ApoiarLaje);
            cfg.Set("avanco", tb_avanco.Text);
            cfg.Set("cumeeira", prm.Cumeeira);
            cfg.Set("terca", cb_terca.Text);
            cfg.Set("terca_esp", tb_terca_esp.Text);
            cfg.Set("terca_dist", cb_terca_dist.SelectedIndex);
            cfg.Set("bordas", prm.TercaBordas);
            cfg.Set("tes_on", prm.TesOn);
            cfg.Set("tes_esp", tb_tes_esp.Text);
            cfg.Set("tes_sec", cb_tes.Text);
            cfg.Set("painel", tb_painel.Text);
            cfg.Set("beiral", tb_beiral.Text);
            cfg.Set("ext", prm.Extremidades);
            cfg.Save();
            Params = prm;
            DialogResult = true;
        }
    }
}
