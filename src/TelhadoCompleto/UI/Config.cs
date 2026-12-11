using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace TelhadoCompleto.UI
{
    /// <summary>Últimos valores da janela, em %APPDATA%\TelhadoCompleto\config.txt (chave=valor).</summary>
    internal class Config
    {
        public static readonly string Pasta = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "TelhadoCompleto");
        static readonly string Arquivo = Path.Combine(Pasta, "config.txt");

        readonly Dictionary<string, string> v = new Dictionary<string, string>();

        public static Config Load()
        {
            var c = new Config();
            try
            {
                if (File.Exists(Arquivo))
                    foreach (var line in File.ReadAllLines(Arquivo, Encoding.UTF8))
                    {
                        int i = line.IndexOf('=');
                        if (i > 0) c.v[line.Substring(0, i)] = line.Substring(i + 1);
                    }
            }
            catch { }
            return c;
        }

        public string Get(string k, string def) => v.TryGetValue(k, out var s) ? s : def;
        public bool GetBool(string k, bool def) => v.TryGetValue(k, out var s) ? s == "1" : def;

        public int GetInt(string k, int def, int max)
        {
            if (v.TryGetValue(k, out var s) && int.TryParse(s, out int n) && n >= 0 && n <= max) return n;
            return def;
        }

        public void Set(string k, string s) => v[k] = (s ?? "").Replace("\r", "").Replace("\n", " ");
        public void Set(string k, bool b) => v[k] = b ? "1" : "0";
        public void Set(string k, int n) => v[k] = n.ToString();

        public void Save()
        {
            try
            {
                Directory.CreateDirectory(Pasta);
                var sb = new StringBuilder();
                foreach (var kv in v) sb.Append(kv.Key).Append('=').Append(kv.Value).Append('\n');
                File.WriteAllText(Arquivo, sb.ToString(), Encoding.UTF8);
            }
            catch { }
        }
    }
}
