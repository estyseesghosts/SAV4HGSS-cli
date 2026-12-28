using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using HgssSave.Core;
using Xunit;

namespace HgssSave.Tests;

/// <summary>
/// <c>container unwrap</c> runs the same strict open path (Preflight.Scan and
/// checksum validation) as every other command that reads a save.
/// </summary>
public sealed class ContainerUnwrapValidationTests
{
    private static readonly string CliDll = Path.Combine(AppContext.BaseDirectory, "hgss-save.dll");

    [Theory]
    [InlineData(0x100, "save-preflight")]
    [InlineData(0x23000 + 0x2AC0 - 2, "save-checksum")]
    public void CorruptedDsvUnwrapFailsValidationLikeRawSave(int offset, string diagnostic)
    {
        var dir = Directory.CreateTempSubdirectory("hgss-unwrap-validation-");
        try
        {
            var raw = SessionTests.BlankHgBytes();
            raw[offset] ^= 0xFF;
            var rawPath = Path.Combine(dir.FullName, "corrupt.sav");
            var dsvPath = Path.Combine(dir.FullName, "corrupt.dsv");
            var outPath = Path.Combine(dir.FullName, "unwrapped.sav");
            File.WriteAllBytes(rawPath, raw);
            File.WriteAllBytes(dsvPath, Dsv(raw));

            var validate = RunCli(dir.FullName, "validate", rawPath);
            Assert.Equal((int)ExitCode.StructuralFailure, validate.Code);
            Assert.Contains(diagnostic, validate.Err);

            var unwrap = RunCli(dir.FullName, "container", "unwrap", dsvPath, "--out", outPath);
            Assert.Equal((int)ExitCode.StructuralFailure, unwrap.Code);
            Assert.Contains(diagnostic, unwrap.Err);
            Assert.False(File.Exists(outPath));
        }
        finally
        {
            Directory.Delete(dir.FullName, recursive: true);
        }
    }

    [Fact]
    public void ValidDsvUnwrapProducesAValidSave()
    {
        var dir = Directory.CreateTempSubdirectory("hgss-unwrap-valid-");
        try
        {
            var raw = SessionTests.BlankHgBytes();
            var dsvPath = Path.Combine(dir.FullName, "valid.dsv");
            var outPath = Path.Combine(dir.FullName, "unwrapped.sav");
            File.WriteAllBytes(dsvPath, Dsv(raw));

            var unwrap = RunCli(dir.FullName, "container", "unwrap", dsvPath, "--out", outPath);
            Assert.Equal(0, unwrap.Code);
            Assert.Equal(raw, File.ReadAllBytes(outPath));

            var validate = RunCli(dir.FullName, "validate", outPath);
            Assert.Equal(0, validate.Code);
        }
        finally
        {
            Directory.Delete(dir.FullName, recursive: true);
        }
    }

    private static byte[] Dsv(byte[] raw)
    {
        var footer = Encoding.ASCII.GetBytes("|-DESMUME SAVE-|");
        var dsv = new byte[raw.Length + 0x7A];
        Array.Copy(raw, dsv, raw.Length);
        Array.Copy(footer, 0, dsv, dsv.Length - footer.Length, footer.Length);
        return dsv;
    }

    private static (int Code, string Out, string Err) RunCli(string workingDirectory, params string[] args)
    {
        var dotnet = Environment.GetEnvironmentVariable("DOTNET_HOST_PATH");
        if (string.IsNullOrEmpty(dotnet) || !File.Exists(dotnet))
        {
            var root = Environment.GetEnvironmentVariable("DOTNET_ROOT");
            var candidate = string.IsNullOrEmpty(root) ? null : Path.Combine(root, "dotnet");
            dotnet = candidate is not null && File.Exists(candidate) ? candidate : "dotnet";
        }
        var psi = new ProcessStartInfo(dotnet)
        {
            WorkingDirectory = workingDirectory,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        psi.ArgumentList.Add(CliDll);
        foreach (var arg in args)
        {
            psi.ArgumentList.Add(arg);
        }
        using var process = Process.Start(psi)!;
        var stdout = process.StandardOutput.ReadToEnd();
        var stderr = process.StandardError.ReadToEnd();
        process.WaitForExit();
        return (process.ExitCode, stdout, stderr);
    }
}
