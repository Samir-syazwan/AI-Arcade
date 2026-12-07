// AI-Arcade.exe: the Windows start file of the Player bundle.
//
// It does exactly what AI-Arcade.cmd does: start the bundled Python on app\player\launcher.py in this window and
// pass any arguments through. It has no other logic, so the launcher stays the one place that starts the games.
// Built by player/build.py with the C# compiler that ships with Windows (.NET Framework 4), no downloads.
using System;
using System.Diagnostics;
using System.IO;
using System.Text;

internal static class AIArcade
{
    private static int Main(string[] args)
    {
        Console.Title = "AI Arcade";
        string here = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(here, "runtime", "core", "python.exe");
        string launcher = Path.Combine(here, "app", "player", "launcher.py");
        bool selfTest = Array.IndexOf(args, "--self-test") >= 0;

        if (!File.Exists(python) || !File.Exists(launcher))
        {
            Console.Error.WriteLine("AI Arcade files are missing next to AI-Arcade.exe.");
            Console.Error.WriteLine("Unpack the whole download (Extract All...) and start AI-Arcade.exe from that folder.");
            Pause(selfTest);
            return 2;
        }

        var line = new StringBuilder("-u ").Append(Quote(launcher));
        foreach (string a in args) line.Append(' ').Append(Quote(a));

        var info = new ProcessStartInfo(python, line.ToString())
        {
            UseShellExecute = false,   // same console window, as with AI-Arcade.cmd
            WorkingDirectory = here,
        };
        // Ctrl+C reaches the launcher too; this program waits so the launcher can stop every game cleanly.
        Console.CancelKeyPress += (sender, e) => { e.Cancel = true; };

        int code;
        try
        {
            using (Process p = Process.Start(info))
            {
                p.WaitForExit();
                code = p.ExitCode;
            }
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("Could not start AI Arcade: " + ex.Message);
            code = 1;
        }
        if (code != 0) Pause(selfTest);
        return code;
    }

    // Keep the window open after an error so the message can be read (as "pause" does in AI-Arcade.cmd).
    private static void Pause(bool selfTest)
    {
        if (selfTest || Console.IsInputRedirected) return;
        Console.Error.WriteLine();
        Console.Error.Write("Press Enter to close this window.");
        Console.ReadLine();
    }

    // Windows command-line quoting (the rules CommandLineToArgvW and the C runtime use).
    internal static string Quote(string arg)
    {
        if (arg.Length > 0 && arg.IndexOfAny(new[] { ' ', '\t', '\n', '\v', '"' }) < 0) return arg;
        var sb = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in arg)
        {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') sb.Append('\\', slashes * 2 + 1);
            else sb.Append('\\', slashes);
            slashes = 0;
            sb.Append(c);
        }
        sb.Append('\\', slashes * 2).Append('"');
        return sb.ToString();
    }
}
