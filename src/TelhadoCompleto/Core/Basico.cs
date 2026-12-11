using System;
using System.Collections.Generic;
using System.Globalization;

namespace TelhadoCompleto.Core
{
    /// <summary>Unidades (internas do Revit em pés) e formatação em português.</summary>
    public static class U
    {
        public const double M = 1.0 / 0.3048;
        public const double CM = M / 100.0;
        public const double MM = M / 1000.0;

        public static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        public static string F(double v, int casas) => v.ToString("F" + casas, Inv);

        /// <summary>Pés para metros com vírgula.</summary>
        public static string Fmt(double vPes, int casas = 2) => F(vPes * 0.3048, casas).Replace(".", ",");

        /// <summary>Pés para centímetros, sem casa decimal quando for inteiro.</summary>
        public static string FmtCm(double vPes)
        {
            double v = vPes * 30.48;
            if (Math.Abs(v - Math.Round(v)) < 0.05)
                return ((int)Math.Round(v)).ToString(Inv);
            return F(v, 1).Replace(".", ",");
        }
    }

    public struct V2
    {
        public double X, Y;
        public V2(double x, double y) { X = x; Y = y; }
    }

    /// <summary>Ponto no plano da tesoura (s ao longo do vão, z = cota) ou no plano da água (x, t).</summary>
    public struct P2
    {
        public double S, Z;
        public P2(double s, double z) { S = s; Z = z; }
    }

    public struct P3
    {
        public double X, Y, Z;
        public P3(double x, double y, double z) { X = x; Y = y; Z = z; }

        public static P3 operator +(P3 a, P3 b) => new P3(a.X + b.X, a.Y + b.Y, a.Z + b.Z);
        public static P3 operator -(P3 a, P3 b) => new P3(a.X - b.X, a.Y - b.Y, a.Z - b.Z);
        public static P3 operator -(P3 a) => new P3(-a.X, -a.Y, -a.Z);
        public static P3 operator *(P3 a, double k) => new P3(a.X * k, a.Y * k, a.Z * k);

        public double Dot(P3 b) => X * b.X + Y * b.Y + Z * b.Z;
        public P3 Cross(P3 b) => new P3(Y * b.Z - Z * b.Y, Z * b.X - X * b.Z, X * b.Y - Y * b.X);
        public double Len => Math.Sqrt(X * X + Y * Y + Z * Z);
        public P3 Norm() { double l = Len; return new P3(X / l, Y / l, Z / l); }
    }

    /// <summary>Reta z = A + B*s.</summary>
    public struct Reta
    {
        public double A, B;
        public Reta(double a, double b) { A = a; B = b; }
    }

    /// <summary>Face de baixo de uma água do telhado (dados já lidos do Revit).</summary>
    public class RoofFace
    {
        public double Nz = 1.0;
        public List<P3[]> Tris = new List<P3[]>();
        public List<List<P3>> Loops = new List<List<P3>>();
        public P3 Normal;   // normal para cima
        public P3 Origin;
        public double Area;
    }

    /// <summary>Trecho do corte vertical: z = A + B*s entre S0 e S1.</summary>
    public class Piece
    {
        public double S0, S1, A, B, Nz;
    }

    /// <summary>Peças de uma tesoura no plano (s, z), já cortadas umas nas outras.</summary>
    public class Truss
    {
        public List<List<P2>> Polys = new List<List<P2>>();
        public double Vao, Altura, SOff, Zmin;
        public string Sig = "";
    }

    /// <summary>Tesoura posicionada: P = direção em que se repetem, D = plano da tesoura.</summary>
    public class TrussPlan
    {
        public Truss Tr;
        public double Uk;
        public V2 P, D;
        public P3 O;
    }
}
