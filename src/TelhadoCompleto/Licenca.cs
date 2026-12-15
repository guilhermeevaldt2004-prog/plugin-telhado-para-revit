using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace TelhadoCompleto
{
    /// <summary>
    /// Licença offline: a chave é "TC1." + dados (nome|e-mail|data) + "." + assinatura ECDSA P-256.
    /// Só quem tem a chave PRIVADA (no Gerador de chaves, fora do repositório) cria chaves válidas;
    /// aqui fica só a chave PÚBLICA, que confere a assinatura. Não precisa de internet.
    /// </summary>
    internal static class Licenca
    {
        // Chave pública (SubjectPublicKeyInfo, base64) do par criado pelo Gerador de chaves.
        private const string ChavePublica = "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAESGVU1rrK6Hf/D8mi8DiteWZZxH1mrsGn8m5SsmpoMSfNU7aCaVfJXl7sF2/+JU73UJXsfQnemeVRCpPEuT88SA==";

        public const string SiteCompra = "https://guilhermeevaldt2004-prog.github.io/telhado-completo/";

        private static string Arquivo => Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "TelhadoCompleto", "licenca.txt");

        private static string _dono;    // nome do cliente, depois de conferida

        public static string Dono => _dono;

        /// <summary>True se já tem licença válida; senão abre a janela para colar a chave.</summary>
        public static bool Garantir()
        {
            if (_dono != null) return true;
            try
            {
                if (File.Exists(Arquivo) && Conferir(File.ReadAllText(Arquivo, Encoding.UTF8), out string nome, out _))
                {
                    _dono = nome;
                    return true;
                }
            }
            catch { /* arquivo ilegível: pede a chave de novo */ }
            var janela = new JanelaLicenca();
            try { new System.Windows.Interop.WindowInteropHelper(janela).Owner = Process.GetCurrentProcess().MainWindowHandle; }
            catch { }
            return janela.ShowDialog() == true && _dono != null;
        }

        /// <summary>Confere a chave. nome/email vêm de dentro da chave (assinados).</summary>
        public static bool Conferir(string chave, out string nome, out string email)
        {
            nome = email = null;
            if (string.IsNullOrWhiteSpace(chave)) return false;
            var sb = new StringBuilder();
            foreach (char c in chave)
                if (!char.IsWhiteSpace(c)) sb.Append(c);        // tolera quebra de linha e espaços ao colar
            string[] partes = sb.ToString().Split('.');
            if (partes.Length != 3 || partes[0] != "TC1") return false;
            try
            {
                byte[] dados = B64(partes[1]);
                byte[] assinatura = B64(partes[2]);
                using (var ec = ECDsa.Create())
                {
                    ec.ImportSubjectPublicKeyInfo(Convert.FromBase64String(ChavePublica), out _);
                    if (!ec.VerifyData(dados, assinatura, HashAlgorithmName.SHA256)) return false;
                }
                string[] campos = Encoding.UTF8.GetString(dados).Split('|');
                if (campos.Length < 3) return false;
                nome = campos[0];
                email = campos[1];
                return nome.Length > 0;
            }
            catch
            {
                return false;
            }
        }

        public static bool Ativar(string chave, out string nome)
        {
            if (!Conferir(chave, out nome, out _)) return false;
            Directory.CreateDirectory(Path.GetDirectoryName(Arquivo));
            File.WriteAllText(Arquivo, chave.Trim(), Encoding.UTF8);
            _dono = nome;
            return true;
        }

        private static byte[] B64(string s)
        {
            s = s.Replace('-', '+').Replace('_', '/');
            switch (s.Length % 4)
            {
                case 2: s += "=="; break;
                case 3: s += "="; break;
            }
            return Convert.FromBase64String(s);
        }

        public static void AbrirSite()
        {
            try { Process.Start(new ProcessStartInfo(SiteCompra) { UseShellExecute = true }); }
            catch { }
        }
    }

    /// <summary>Janela para colar a chave de licença (feita em código, sem XAML).</summary>
    internal sealed class JanelaLicenca : Window
    {
        private readonly TextBox _chave;
        private readonly TextBlock _erro;

        public JanelaLicenca()
        {
            Title = "Telhado Completo - Licença";
            Width = 520;
            SizeToContent = SizeToContent.Height;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            FontFamily = new FontFamily("Segoe UI");
            FontSize = 13;

            var raiz = new StackPanel { Margin = new Thickness(20) };
            raiz.Children.Add(new TextBlock
            {
                Text = "Ative o Telhado Completo",
                FontSize = 18,
                FontWeight = FontWeights.SemiBold,
                Margin = new Thickness(0, 0, 0, 8),
            });
            raiz.Children.Add(new TextBlock
            {
                Text = "Cole abaixo a chave de licença que você recebeu depois da compra. "
                     + "Ela é pedida só uma vez neste computador.",
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 10),
            });
            _chave = new TextBox
            {
                Height = 78,
                TextWrapping = TextWrapping.Wrap,
                AcceptsReturn = false,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                FontFamily = new FontFamily("Consolas"),
                FontSize = 12,
                Padding = new Thickness(4),
            };
            raiz.Children.Add(_chave);
            _erro = new TextBlock
            {
                Foreground = new SolidColorBrush(Color.FromRgb(0xB4, 0x23, 0x18)),
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 6, 0, 0),
                Visibility = Visibility.Collapsed,
            };
            raiz.Children.Add(_erro);

            var botoes = new DockPanel { Margin = new Thickness(0, 16, 0, 0), LastChildFill = false };
            var comprar = new Button { Content = "Comprar licença", Padding = new Thickness(12, 5, 12, 5) };
            comprar.Click += (s, e) => Licenca.AbrirSite();
            DockPanel.SetDock(comprar, Dock.Left);
            botoes.Children.Add(comprar);

            var cancelar = new Button { Content = "Cancelar", Padding = new Thickness(12, 5, 12, 5), IsCancel = true, Margin = new Thickness(8, 0, 0, 0) };
            DockPanel.SetDock(cancelar, Dock.Right);
            botoes.Children.Add(cancelar);
            var ativar = new Button { Content = "Ativar", Padding = new Thickness(18, 5, 18, 5), IsDefault = true };
            ativar.Click += (s, e) => Ativar();
            DockPanel.SetDock(ativar, Dock.Right);
            botoes.Children.Add(ativar);
            raiz.Children.Add(botoes);

            Content = raiz;
            Loaded += (s, e) => _chave.Focus();
        }

        private void Ativar()
        {
            if (Licenca.Ativar(_chave.Text, out string nome))
            {
                MessageBox.Show(this, "Licença ativada para " + nome + ".\n\nBom trabalho!",
                    "Telhado Completo", MessageBoxButton.OK, MessageBoxImage.Information);
                DialogResult = true;
                return;
            }
            _erro.Text = "Chave inválida. Copie a chave inteira, do \"TC1.\" até o final, e cole de novo.";
            _erro.Visibility = Visibility.Visible;
        }
    }
}
