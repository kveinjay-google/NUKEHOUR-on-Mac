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
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;

namespace OpenRA.Launcher
{
	static class Program
	{
		const string CoreFoundation = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation";
		const uint Utf8 = 0x08000100;

		[DllImport(CoreFoundation)]
		static extern IntPtr CFBundleGetMainBundle();

		[DllImport(CoreFoundation)]
		static extern IntPtr CFBundleGetIdentifier(IntPtr bundle);

		[DllImport(CoreFoundation)]
		static extern IntPtr CFBundleGetValueForInfoDictionaryKey(IntPtr bundle, IntPtr key);

		[DllImport(CoreFoundation)]
		static extern IntPtr CFStringCreateWithCString(IntPtr allocator, string value, uint encoding);

		[DllImport(CoreFoundation)]
		[return: MarshalAs(UnmanagedType.I1)]
		static extern bool CFStringGetCString(IntPtr value, byte[] buffer, IntPtr length, uint encoding);

		[DllImport(CoreFoundation)]
		static extern UIntPtr CFGetTypeID(IntPtr value);

		[DllImport(CoreFoundation)]
		static extern UIntPtr CFStringGetTypeID();

		[DllImport(CoreFoundation)]
		static extern void CFRelease(IntPtr value);

		static string BundleString(IntPtr value)
		{
			if (value == IntPtr.Zero || CFGetTypeID(value) != CFStringGetTypeID())
				return null;

			var buffer = new byte[256];
			return CFStringGetCString(value, buffer, (IntPtr)buffer.Length, Utf8)
				? System.Text.Encoding.UTF8.GetString(buffer, 0, Array.IndexOf(buffer, (byte)0))
				: null;
		}

		static void ConfigureMacReleaseIdentity()
		{
			var bundle = CFBundleGetMainBundle();
			if (bundle == IntPtr.Zero)
				return;

			var identifier = BundleString(CFBundleGetIdentifier(bundle));
			if (string.IsNullOrEmpty(identifier))
				return;

			var versionKey = CFStringCreateWithCString(IntPtr.Zero, "CFBundleVersion", Utf8);
			if (versionKey == IntPtr.Zero)
				return;

			try
			{
				var build = BundleString(CFBundleGetValueForInfoDictionaryKey(bundle, versionKey));
				ReleaseEditionPolicy.Configure(identifier, false, build);
			}
			finally
			{
				CFRelease(versionKey);
			}
		}

		[STAThread]
		static int Main(string[] args)
		{
			if (RuntimeInformation.IsOSPlatform(OSPlatform.OSX))
				ConfigureMacReleaseIdentity();

			if (Debugger.IsAttached || args.Contains("--just-die"))
			{
				try
				{
					return (int)Game.InitializeAndRun(args);
				}
				catch
				{
					// Flush logs before rethrowing, i.e. allowing the exception to go unhandled.
					// try-finally won't work - an unhandled exception kills our process without running the finally block!
					Log.Dispose();
					throw;
				}
				finally
				{
					Log.Dispose();
				}
			}

			AppDomain.CurrentDomain.UnhandledException += (_, e) => ExceptionHandler.HandleFatalError((Exception)e.ExceptionObject);

			try
			{
				return (int)Game.InitializeAndRun(args);
			}
			catch (Exception e)
			{
				ExceptionHandler.HandleFatalError(e);
				return (int)RunStatus.Error;
			}
			finally
			{
				// Flushing logs in finally block is okay here, as the catch block handles the exception.
				Log.Dispose();
			}
		}
	}
}
