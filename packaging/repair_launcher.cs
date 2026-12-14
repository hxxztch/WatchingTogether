using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;

internal static class RepairLauncher
{
    // Quote Windows argv without invoking cmd.exe or interpreting shell syntax.
    private static string Quote(string value)
    {
        return "\"" + Regex.Replace(value, "(\\\\*)\"", "$1$1\\\"")
            .TrimEnd('\\') + new string('\\', value.Reverse().TakeWhile(c => c == '\\').Count() * 2) + "\"";
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string work = null;
        try
        {
            var assembly = Assembly.GetExecutingAssembly();
            var root = Path.GetDirectoryName(assembly.Location);
            work = Path.Combine(Path.GetTempPath(), "wt-repair-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(work);
            foreach (var name in new[] { "repair_current.ps1", "repair_core.ps1", "apply_update.ps1" })
            {
                using (var source = assembly.GetManifestResourceStream(name))
                using (var target = File.Create(Path.Combine(work, name)))
                {
                    if (source == null) throw new InvalidDataException("Missing repair component: " + name);
                    source.CopyTo(target);
                }
            }
            var command = new StringBuilder("-NoProfile -STA -ExecutionPolicy Bypass -File ");
            command.Append(Quote(Path.Combine(work, "repair_current.ps1")));
            command.Append(" -LauncherProcessId ").Append(Process.GetCurrentProcess().Id);
            if (!args.Any(a => a.Equals("-ClientExe", StringComparison.OrdinalIgnoreCase)))
            {
                var clients = Directory.GetFiles(root, "*.exe").Where(p =>
                    Regex.IsMatch(Path.GetFileName(p), @"^超时空会夜机(beta|test|v)\d+\.\d+\.\d+\.exe$" )).ToArray();
                if (clients.Length == 1) command.Append(" -ClientExe ").Append(Quote(clients[0]));
            }
            foreach (var arg in args) command.Append(" ").Append(Quote(arg));
            var powershell = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),
                @"WindowsPowerShell\v1.0\powershell.exe");
            Process.Start(new ProcessStartInfo(powershell, command.ToString()) {
                UseShellExecute = false, WorkingDirectory = work
            });
            // The worker waits for this process to exit, so it can replace this EXE too.
            return 0;
        }
        catch (Exception error)
        {
            if (work != null)
            {
                foreach (var name in new[] { "repair_current.ps1", "repair_core.ps1", "apply_update.ps1" })
                    try { File.Delete(Path.Combine(work, name)); } catch { }
                try { Directory.Delete(work); } catch { }
            }
            MessageBox.Show(error.Message, "更新修复助手", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
