using System;
using System.Collections.Generic;
using System.Linq;

namespace TelhadoCompleto.Core
{
    public enum Perfil { Onda, Trapezoidal, Sanduiche }

    /// <summary>Telha do fabricante. Medidas guardadas em pés.</summary>
    public class Telha
    {
        public string Nome;
        public Perfil Perfil;
        public double Passo, Altura, Esp, Util, Larg, Recob, IMin;
        public List<double> Comps;      // comprimentos comerciais; null = sob medida
        public byte[] Cor;
        public string Obs;
        public double CapAba, CapEsp, CapUtil;

        public Telha(string nome, Perfil perfil, double passo, double altura, double esp, double util, double larg,
                     double[] comps, double recob, byte[] cor, double imin, string obs = "")
        {
            Nome = nome;
            Perfil = perfil;
            Passo = passo * U.MM;
            Altura = altura * U.MM;     // altura total da onda (externa)
            Esp = esp * U.MM;
            Util = util * U.MM;         // largura útil
            Larg = larg * U.MM;
            Comps = comps?.Select(c => c * U.M).ToList();
            Recob = recob * U.M;        // recobrimento longitudinal
            Cor = cor;
            IMin = imin;
            Obs = obs;
            CapAba = 0.30 * U.M;
            CapEsp = Math.Max(esp, 1.5) * U.MM;
            CapUtil = util * U.MM;
        }

        /// <summary>Altura do topo da onda acima do apoio (topo das terças).</summary>
        public double Topo()
        {
            if (Perfil == Perfil.Onda) return Altura;
            return Altura + Esp;
        }

        public Telha Cap(double aba, double esp, double util)
        {
            CapAba = aba * U.M;
            CapEsp = esp * U.MM;
            CapUtil = util * U.M;
            return this;
        }

        public static readonly List<Telha> Todas = new List<Telha>
        {
            new Telha("Fibrocimento ondulada 6 mm", Perfil.Onda, 177, 51, 6, 1050, 1100,
                new[] { 1.22, 1.53, 1.83, 2.13, 2.44, 3.05, 3.66 }, 0.14, new byte[] { 175, 177, 172 }, 15.0).Cap(0.30, 6, 1.05),
            new Telha("Metálica trapezoidal TP40", Perfil.Trapezoidal, 245, 40, 1.5, 980, 1035, null, 0.20,
                new byte[] { 196, 202, 208 }, 5.0, "chapa de 0,5 mm desenhada com 1,5 mm").Cap(0.25, 1.5, 1.00),
            new Telha("Termoacústica TP40 + 30 mm", Perfil.Sanduiche, 245, 40, 30, 980, 1035, null, 0.20,
                new byte[] { 226, 226, 222 }, 5.0).Cap(0.25, 1.5, 1.00),
            new Telha("Cerâmica colonial", Perfil.Onda, 180, 70, 15, 180, 180, null, 0.0, new byte[] { 176, 92, 56 }, 25.0,
                "perfil aproximado; a telha cerâmica apoia em ripas e caibros (não gerados)").Cap(0.13, 15, 0.33),
            new Telha("Cerâmica portuguesa / romana", Perfil.Onda, 200, 60, 12, 200, 200, null, 0.0, new byte[] { 180, 86, 50 }, 30.0,
                "perfil aproximado; a telha cerâmica apoia em ripas e caibros (não gerados)").Cap(0.13, 15, 0.33),
            new Telha("Concreto", Perfil.Onda, 300, 50, 12, 300, 300, null, 0.0, new byte[] { 128, 128, 124 }, 30.0,
                "perfil aproximado; a telha de concreto apoia em ripas e caibros (não gerados)").Cap(0.15, 12, 0.33),
        };
    }

    /// <summary>Escolhas da janela. Medidas em pés.</summary>
    public class Params
    {
        public int Telha = 0;                  // índice em Telha.Todas
        public bool TelhaOn = true;
        public double TercaB = 6 * U.CM;
        public double TercaH = 12 * U.CM;
        public double TercaEsp = 1.20 * U.M;   // medido ao longo da inclinação
        public bool TercaMax = true;           // true: espaçamento máximo (distribui igual); false: distância fixa
        public bool TercaBordas = true;        // terça no beiral e na cumeeira
        public bool TesOn = true;
        public double TesEsp = 3.00 * U.M;
        public double TesB = 6 * U.CM;
        public double TesH = 12 * U.CM;
        public double Painel = 1.50 * U.M;     // comprimento máximo de painel da tesoura
        public bool Embutido = false;          // telhado embutido em platibanda (sem beiral)
        public double Beiral = 0.0;            // da borda do telhado até o apoio da tesoura
        public bool Extremidades = true;
        public bool Girar = false;
        public bool ApoiarLaje = true;
        public double Avanco = 0.10 * U.M;     // quanto a telha passa da borda baixa (para cair na calha)
        public bool Cumeeira = true;           // peças de cumeeira na cumeeira e nos espigões
    }
}
