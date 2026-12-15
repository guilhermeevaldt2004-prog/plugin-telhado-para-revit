using System.Collections.Generic;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace TelhadoCompleto
{
    internal sealed class ButtonDef
    {
        public string Name;
        public string Script;
        public string CommandClass;

        public ButtonDef(string name, string script, System.Type command)
        {
            Name = name;
            Script = script;
            CommandClass = command.FullName;
        }
    }

    internal static class Buttons
    {
        /// <summary>Painéis (pasta .panel) e botões, na ordem em que aparecem na aba.</summary>
        public static readonly List<KeyValuePair<string, ButtonDef[]>> All = new List<KeyValuePair<string, ButtonDef[]>>
        {
            new KeyValuePair<string, ButtonDef[]>("Telhado.panel", new[]
            {
                new ButtonDef("TelhadoCompleto", CmdTelhadoCompleto.ScriptPath, typeof(CmdTelhadoCompleto)),
                new ButtonDef("Calha", CmdCalha.ScriptPath, typeof(CmdCalha)),
            }),
        };
    }

    [Transaction(TransactionMode.Manual)]
    [Regeneration(RegenerationOption.Manual)]
    public abstract class ScriptCommand : IExternalCommand
    {
        protected abstract string Name { get; }
        protected abstract string Script { get; }

        public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements)
            => Licenca.Garantir() ? ScriptHost.Run(Name, Script, commandData.Application) : Result.Cancelled;
    }

    public class CmdTelhadoCompleto : ScriptCommand
    {
        public const string ScriptPath = @"Telhado.tab\Telhado.panel\TelhadoCompleto.pushbutton\script.py";
        protected override string Name => "TelhadoCompleto";
        protected override string Script => ScriptPath;
    }

    public class CmdCalha : ScriptCommand
    {
        public const string ScriptPath = @"Telhado.tab\Telhado.panel\Calha.pushbutton\script.py";
        protected override string Name => "Calha";
        protected override string Script => ScriptPath;
    }
}
