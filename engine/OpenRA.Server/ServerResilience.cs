#region Copyright & License Information
/*
 * Copyright (c) The OpenRA Developers and Contributors
 * This file is part of OpenRA, which is free software. It is made
 * available to you under the terms of the GNU General Public License
 * as published by the Free Software Foundation, either version 3 of
 * the License, or (at your option) any later version. For more
 * information, see COPYING.
 */
#endregion

using System;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using OpenRA.Network;

namespace OpenRA.Server
{
	// Only the status snapshot is disposable. Ranked settlement and its spool stay strict.
	sealed class ServerStatusWriter
	{
		readonly Action<string> log;
		readonly Func<long> milliseconds;
		long retryAt;
		int retrySeconds;

		public ServerStatusWriter(Action<string> log, Func<long> milliseconds = null)
		{
			this.log = log;
			this.milliseconds = milliseconds ?? (() => Environment.TickCount64);
		}

		public void Write(string path, Func<string> serialize, bool force = false)
		{
			if (!force && retrySeconds != 0 && milliseconds() < retryAt)
				return;

			var document = serialize();
			try
			{
				var directory = Path.GetDirectoryName(path);
				if (!string.IsNullOrEmpty(directory))
					Directory.CreateDirectory(directory);

				var temporaryPath = path + ".tmp";
				File.WriteAllText(temporaryPath, document + Environment.NewLine, new UTF8Encoding(false));
				File.Move(temporaryPath, path, true);
			}
			catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
			{
				if (retrySeconds == 0)
					log($"Status file update failed ({ex.GetType().Name}, 0x{ex.HResult:X8}); retrying with backoff.");

				retrySeconds = retrySeconds == 0 ? 1 : Math.Min(8, retrySeconds * 2);
				retryAt = milliseconds() + retrySeconds * 1000;
				return;
			}

			if (retrySeconds != 0)
			{
				retrySeconds = 0;
				log("Status file updates recovered.");
			}
		}
	}

	static class RankedRegistration
	{
		static bool IsTransient(RankedLobbyException error) =>
			error.Error is RankedLobbyError.ServiceUnavailable or RankedLobbyError.RateLimited &&
			(int?)error.StatusCode is null or 408 or 429 or (>= 500 and < 600);

		public static bool Register(Func<CancellationToken, Task> register, CancellationToken stopping,
			Action<string> log, Func<TimeSpan, bool> wait = null)
		{
			var seconds = 2;
			wait ??= stopping.WaitHandle.WaitOne;
			while (!stopping.IsCancellationRequested)
			{
				try
				{
					register(stopping).GetAwaiter().GetResult();
					return !stopping.IsCancellationRequested;
				}
				catch (OperationCanceledException) when (stopping.IsCancellationRequested)
				{
					return false;
				}
				catch (RankedLobbyException ex) when (IsTransient(ex))
				{
					log($"Ranked registration unavailable ({ex.Error}, {ex.StatusCode?.ToString() ?? "transport"}); retrying in {seconds}s.");
					if (wait(TimeSpan.FromSeconds(seconds)))
						return false;

					seconds = Math.Min(60, seconds * 2);
				}
			}

			return false;
		}
	}
}
