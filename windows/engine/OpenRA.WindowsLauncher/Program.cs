#region Copyright & License Information
/*
 * Copyright (c) The OpenRA Developers and Contributors
 * This file is part of OpenRA, which is free software. It is made
 * available to you under the terms of the GNU General Public License
 * as published by the Free Software Foundation, either version 3 of
 * the License, or (at your option) any later version. For more
 * information, see COPYING.
 * Modified 2026-12-29 for NUKE HOUR Windows portable launch and profile isolation.
 */
#endregion

using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using SDL2;

namespace OpenRA.WindowsLauncher
{
	sealed class WindowsLauncher
	{
		[DllImport("user32.dll")]
		static extern bool SetForegroundWindow(IntPtr hWnd);

		[DllImport("user32.dll")]
		static extern bool AllowSetForegroundWindow(int dwProcessId);

		[DllImport("user32.dll", CharSet = CharSet.Unicode)]
		static extern int MessageBox(IntPtr window, string text, string caption, uint type);

		const string ParentVariable = "NUKEHOUR_WINDOWS_LAUNCHER_PARENT";
#if NUKE_HOUR_WINDOWS_QA
		const string ProfileName = "NUKE HOUR QA";
#else
		const string ProfileName = "NUKE HOUR";
#endif
		static readonly string[] OwnedKeys =
		{
			"Engine.LaunchPath", "Engine.LaunchWrapper", "Engine.EngineDir",
			"Engine.ModSearchPaths", "Engine.SupportDir", "Game.Mod"
		};

		static string supportDirectory;
		static string modID;
		static string displayName;
		static string faqUrl;
		static string build;

		[STAThread]
		static int Main(string[] args)
		{
			if (!OperatingSystem.IsWindows())
				return (int)RunStatus.Error;

			// The modID, displayName, and faqUrl variables are embedded in the assembly metadata by defining
			// -p:ModID="mymod", -p:DisplayName="My Mod", -p:FaqUrl="https://my.tld/faq" when compiling the project
			var attributes = Assembly.GetExecutingAssembly().GetCustomAttributes();
			foreach (var a in attributes)
			{
				if (a is AssemblyMetadataAttribute metadata)
				{
					switch (metadata.Key)
					{
						case "ModID": modID = metadata.Value; break;
						case "DisplayName": displayName = metadata.Value; break;
						case "FaqUrl": faqUrl = metadata.Value; break;
						case "NukeHourWindowsBuild": build = metadata.Value; break;
					}
				}
			}

			// Do not use Engine.LaunchPath as a child sentinel. dotnet.exe is not a mod launcher.
			var child = int.TryParse(Environment.GetEnvironmentVariable(ParentVariable),
				NumberStyles.None, CultureInfo.InvariantCulture, out var parentId) && parentId > 0;
			Environment.SetEnvironmentVariable(ParentVariable, null);
			var exitCode = (int)RunStatus.Error;
			try
			{
				var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
				if (!Path.IsPathFullyQualified(local))
					throw new DirectoryNotFoundException("Local application data is unavailable.");

				supportDirectory = Path.Combine(local, ProfileName);
				if (child)
					return RunGame(args, parentId);

				exitCode = RunInnerLauncher(args);
			}
			catch (Exception e)
			{
				if (supportDirectory != null)
					ExceptionHandler.HandleFatalError((object)e, supportDirectory);
				else
					Console.Error.WriteLine(e.Message);
			}

			if (!child && exitCode != (int)RunStatus.Success)
				ReportFailure();

			return exitCode;
		}

		static int RunGame(string[] args, int parentId)
		{
			AppDomain.CurrentDomain.UnhandledException += (_, e) =>
				ExceptionHandler.HandleFatalError(e.ExceptionObject, supportDirectory);

			try
			{
				// The portable root holds engine/bin, engine/mods and mods. Relative search
				// paths keep commas in the installation directory out of the engine's CSV parser.
				var engine = Path.GetFullPath("..", AppContext.BaseDirectory);
				Directory.SetCurrentDirectory(engine);
				Directory.CreateDirectory(supportDirectory);
				AppContext.SetSwitch("NukeHour.Windows.IsolateSupport", true);
				Platform.OverrideEngineDir(engine);
				Platform.OverrideSupportDir(supportDirectory);
				if (Platform.GetSupportDir(SupportDirType.LegacyUser) != Platform.SupportDir ||
					Platform.GetSupportDir(SupportDirType.ModernUser) != Platform.SupportDir ||
					Platform.GetSupportDir(SupportDirType.System) != Platform.SupportDir)
					throw new InvalidOperationException("The Windows profile isolation patch is missing.");

				Environment.SetEnvironmentVariable("NUKEHOUR_WINDOW_TITLE", displayName);
				if (!string.IsNullOrWhiteSpace(build))
					ReleaseEditionPolicy.Configure("com.nukehour.windows.publicclean", false, build);

				var gameArgs = args.Where(arg => !OwnedKeys.Any(new Arguments(arg).Contains)).ToList();
				gameArgs.Add("Game.Mod=" + modID);
				gameArgs.Add("Engine.ModSearchPaths=../mods,./mods");
				if (!IsDotnetHost(Environment.ProcessPath))
					gameArgs.Add("Engine.LaunchPath=" + Environment.ProcessPath);

				return (int)Game.InitializeAndRun(gameArgs.ToArray());
			}
			catch (Exception e)
			{
				AllowSetForegroundWindow(parentId);
				ExceptionHandler.HandleFatalError((object)e, supportDirectory);
				return (int)RunStatus.Error;
			}
			finally
			{
				// Flushing logs in finally block is okay here, as the catch block handles the exception.
				Log.Dispose();
			}
		}

		static bool IsDotnetHost(string path) =>
			string.Equals(Path.GetFileNameWithoutExtension(path), "dotnet", StringComparison.OrdinalIgnoreCase);

		static int RunInnerLauncher(string[] args)
		{
			var host = Environment.ProcessPath ?? throw new InvalidOperationException("Missing process path.");
			var psi = new ProcessStartInfo(host)
			{
				UseShellExecute = false,
				WorkingDirectory = AppContext.BaseDirectory
			};
			if (IsDotnetHost(host))
				psi.ArgumentList.Add(Assembly.GetExecutingAssembly().Location);

			foreach (var arg in args)
				psi.ArgumentList.Add(arg);
			psi.Environment[ParentVariable] = Environment.ProcessId.ToString(CultureInfo.InvariantCulture);
			using var process = Process.Start(psi) ?? throw new InvalidOperationException("Failed to start the game.");
			process.WaitForExit();
			return process.ExitCode;
		}

		static void ReportFailure()
		{
			try
			{
				ShowErrorDialog();
			}
			catch (Exception)
			{
				// Missing or incompatible SDL must not replace the game's exit code.
				MessageBox(IntPtr.Zero, "Unable to start the game. Check the installation and logs.",
					displayName, 0x10);
			}
		}

		static void ShowErrorDialog()
		{
			var viewLogs = new SDL.SDL_MessageBoxButtonData
			{
				buttonid = 2,
				text = "View Logs",
				flags = SDL.SDL_MessageBoxButtonFlags.SDL_MESSAGEBOX_BUTTON_RETURNKEY_DEFAULT
			};

			var viewFaq = new SDL.SDL_MessageBoxButtonData
			{
				buttonid = 1,
				text = "View FAQ"
			};

			var quit = new SDL.SDL_MessageBoxButtonData
			{
				buttonid = 0,
				text = "Quit",
				flags = SDL.SDL_MessageBoxButtonFlags.SDL_MESSAGEBOX_BUTTON_ESCAPEKEY_DEFAULT
			};

			var dialog = new SDL.SDL_MessageBoxData
			{
				flags = SDL.SDL_MessageBoxFlags.SDL_MESSAGEBOX_ERROR,
				title = "Fatal Error",
				message = displayName + " has encountered a fatal error and must close.\nRefer to the crash logs and FAQ for more information.",
				buttons = new[] { quit, viewFaq, viewLogs },
				numbuttons = 3
			};

			// SDL_ShowMessageBox may create the error dialog behind other windows.
			// We want to bring it to the foreground, but can't do it from the main thread
			// because SDL_ShowMessageBox blocks until the user presses a button.
			// HACK: Spawn a thread to raise it to the foreground after a short delay.
			Task.Run(() =>
			{
				Thread.Sleep(1000);
				using var current = Process.GetCurrentProcess();
				SetForegroundWindow(current.MainWindowHandle);
			});

			if (SDL.SDL_ShowMessageBox(ref dialog, out var buttonid) < 0)
				throw new InvalidOperationException("SDL failed to display the error dialog.");

			switch (buttonid)
			{
				case 0: break;
				case 1:
				{
					try
					{
						SDL.SDL_OpenURL(faqUrl);
					}
					catch { }
					break;
				}

				case 2:
				{
					try
					{
						var logs = Path.Combine(supportDirectory, "Logs");
						if (Directory.Exists(logs))
							SDL.SDL_OpenURL(new Uri(logs).AbsoluteUri);
					}
					catch { }
					break;
				}
			}
		}

	}
}
