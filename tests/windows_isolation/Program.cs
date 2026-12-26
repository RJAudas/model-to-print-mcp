// Only the trusted test supervisor supplies requests. Never expose this launcher as a tool.
using Microsoft.Mxc.Sdk.V1;
using System.Runtime.InteropServices;
using System.Text.Json;

if (!OperatingSystem.IsWindows() || !MxcPlatform.GetPlatformSupport()
        .AvailableMethods.Contains(ContainmentBackend.ProcessContainer))
    throw new PlatformNotSupportedException("Native MXC ProcessContainer required.");

// Keep the trusted plan separate from the MCP byte stream.
bool streaming = args.Length == 2;
var plan = JsonSerializer.Deserialize<Plan>(
    streaming ? File.ReadAllText(args[1]) : Console.In.ReadToEnd())!;
var desktop = Desktop.Current();
using var startup = new FileStream(args[0], FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
using var receipt = JsonDocument.Parse(startup);
if (receipt.RootElement.GetProperty("pid").GetInt32() != Environment.ProcessId ||
    receipt.RootElement.GetProperty("desktop").GetString() != desktop ||
    !desktop.StartsWith("ModelToPrint_", StringComparison.Ordinal))
    throw new InvalidOperationException("Private startup desktop required.");

plan.Env["MTP_DESKTOP"] = desktop;
var fs = new FilesystemPolicy { ReadwritePaths = { plan.Work } };
fs.ReadonlyPaths.AddRange(plan.Read);
if (plan.Handoff is not null)
    fs.ReadwritePaths.Add(plan.Handoff);
var request = new ContainerRequest(plan.Command)
{
    Containment = new Containment.ProcessContainer
    {
        Ui = new ProcessContainerUiPolicy
        {
            Isolation = ProcessContainerUiIsolation.Container,
            DesktopSystemControl = false,
            SystemSettings = ProcessContainerSystemSettings.None,
            Ime = false,
        },
    },
    Filesystem = fs,
    Network = new NetworkPolicy
    {
        Egress = new NetworkEgressPolicy { Default = NetworkAction.Deny },
        Ingress = new NetworkIngressPolicy
        {
            Default = NetworkAction.Deny,
            HostLoopback = NetworkAction.Deny,
        },
    },
    // Both applications load Win32k. Retain job isolation on the private desktop.
    Ui = new UiPolicy { Disable = false, Clipboard = ClipboardPolicy.None, AllowInputInjection = false },
    WorkingDirectory = plan.Work,
    InheritDefaultEnvironment = false,
    Environment = plan.Env,
    TimeoutMs = streaming ? 1800000u : 35000u,
};

var probe = MxcContainer.Probe(request);
Console.Error.WriteLine(JsonSerializer.Serialize(probe));
var ui = probe.Probes.UiCapabilities;
if (probe.Tier != IsolationTier.BaseContainer || probe.NeedsDaclAugmentation != false ||
    probe.Error != null || probe.Warnings.Count > 0 || ui is null ||
    !ui.CanBlockExternalUiObjects || !ui.CanBlockGlobalUiNamespace ||
    !ui.CanBlockDesktopSwitching || !ui.CanBlockLogoffOrShutdown ||
    !ui.CanBlockClipboardRead || !ui.CanBlockClipboardWrite ||
    !ui.CanBlockInputInjection || !ui.CanBlockInputMethodChanges ||
    !ui.CanBlockDisplaySettingsChanges || !ui.CanBlockSystemParameterChanges)
    return 78;

if (streaming)
{
    using var child = await MxcContainer.SpawnAsync(request);
    if (child.Warnings.Count != 0 || child.StandardInput is null ||
        child.StandardOutput is null || child.StandardError is null)
    {
        child.Kill();
        return 79;
    }
    // Pipe reads on Windows can block. Drain both directions independently.
    var output = Task.Run(() => child.StandardOutput.CopyToAsync(Console.OpenStandardOutput()));
    var error = Task.Run(() => child.StandardError.CopyToAsync(Console.OpenStandardError()));
    _ = Task.Run(async () =>
    {
        using var input = child.StandardInput;
        await Console.OpenStandardInput().CopyToAsync(input);
    });
    var status = await child.WaitAsync();
    await Task.WhenAll(output, error);
    return status.TimedOut ? 124 : status.ExitCode;
}

var result = await MxcContainer.RunAsync(request);
Console.Out.Write(result.Stdout);
Console.Error.Write(result.Stderr);
foreach (var warning in result.Warnings)
    Console.Error.WriteLine(warning);
if (result.TimedOut)
    return 124;
return result.Warnings.Count > 0 ? 79 : result.ExitCode;

record Plan(string Work, string[] Read, string Command, Dictionary<string,string> Env, string? Handoff = null);

static class Desktop
{
    [DllImport("kernel32.dll")]
    static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")]
    static extern IntPtr GetThreadDesktop(uint threadId);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern bool GetUserObjectInformationW(IntPtr handle, int index,
        [Out] char[] buffer, int length, out int needed);

    public static string Current()
    {
        var name = new char[256];
        var handle = GetThreadDesktop(GetCurrentThreadId());
        if (handle == IntPtr.Zero ||
            !GetUserObjectInformationW(handle, 2, name, name.Length * 2, out int bytes))
            throw new InvalidOperationException("Cannot confirm startup desktop.");
        return new string(name, 0, bytes / 2 - 1);
    }
}
