using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

internal static class LifeOSLauncher
{
    [STAThread]
    private static int Main(string[] args)
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string trayScript = Path.Combine(baseDir, "windows", "lifeos_tray.pyw");
        if (!File.Exists(trayScript))
        {
            MessageBox.Show(
                "Could not find windows\\lifeos_tray.pyw next to LifeOS.exe.",
                "Life OS",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }

        string pythonExe = ResolvePython(baseDir);
        if (string.IsNullOrEmpty(pythonExe))
        {
            MessageBox.Show(
                "Python runtime not found.\n\nReinstall Life OS from the Windows installer, or install Python 3.10+ from python.org.",
                "Life OS",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }

        var argBuilder = new StringBuilder();
        argBuilder.Append('"').Append(trayScript).Append('"');
        foreach (string a in args)
        {
            argBuilder.Append(' ');
            if (a.IndexOf(' ') >= 0 || a.IndexOf('"') >= 0)
            {
                argBuilder.Append('"').Append(a.Replace("\"", "\\\"")).Append('"');
            }
            else
            {
                argBuilder.Append(a);
            }
        }

        var psi = new ProcessStartInfo
        {
            FileName = pythonExe,
            Arguments = argBuilder.ToString(),
            WorkingDirectory = baseDir,
            UseShellExecute = false,
            CreateNoWindow = true,
        };

        try
        {
            Process.Start(psi);
            return 0;
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                "Failed to launch Life OS:\n" + ex.Message,
                "Life OS",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }
    }

    private static string ResolvePython(string baseDir)
    {
        string[] bundled =
        {
            Path.Combine(baseDir, "python", "pythonw.exe"),
            Path.Combine(baseDir, "python", "python.exe"),
        };
        foreach (string candidate in bundled)
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? string.Empty;
        string[] names = { "pythonw.exe", "python.exe" };
        foreach (string dir in pathEnv.Split(Path.PathSeparator))
        {
            if (string.IsNullOrWhiteSpace(dir)) continue;
            foreach (string name in names)
            {
                try
                {
                    string full = Path.Combine(dir.Trim(), name);
                    if (File.Exists(full))
                    {
                        return full;
                    }
                }
                catch
                {
                    // Ignore malformed PATH entries.
                }
            }
        }
        return null;
    }
}
