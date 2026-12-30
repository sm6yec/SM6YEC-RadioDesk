# Read-only discovery. The host sets $rootHandles and $program.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class SpotterAwardMenu {
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr SendMessageTimeout(
        IntPtr window, uint message, IntPtr index, string text,
        uint flags, uint timeout, out IntPtr result);

    public static int FindAward(IntPtr window, string program) {
        IntPtr result;
        return SendMessageTimeout(window, 0x0158, new IntPtr(-1), program,
                                  2, 200, out result) == IntPtr.Zero
            ? -1 : result.ToInt32();
    }
}
'@

$condition = [System.Windows.Automation.PropertyCondition]::new(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::ComboBox
)
$processIds = @{}
$roots = @{}
foreach ($handle in $rootHandles) {
    try {
        $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$handle)
        if ($root) {
            $roots[[long]$handle] = $root
            $processIds[$root.Current.ProcessId] = $true
        }
    } catch [System.Windows.Automation.ElementNotAvailableException] {}
}

$desktop = [System.Windows.Automation.AutomationElement]::RootElement
foreach ($root in $desktop.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)) {
    try {
        $info = $root.Current
        if ($info.NativeWindowHandle -and $processIds.ContainsKey($info.ProcessId)) {
            $roots[[long]$info.NativeWindowHandle] = $root
        }
    } catch [System.Windows.Automation.ElementNotAvailableException] {}
}

foreach ($handle in $roots.Keys) {
    try {
        foreach ($combo in $roots[$handle].FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)) {
            $info = $combo.Current
            if (-not $info.NativeWindowHandle -or -not $info.IsEnabled -or $info.IsOffscreen -or
                $info.ClassName -notlike 'WindowsForms10.COMBOBOX.*') { continue }
            $index = [SpotterAwardMenu]::FindAward([IntPtr]$info.NativeWindowHandle, $program)
            if ($index -ge 0) {
                Write-Output "$handle $($info.NativeWindowHandle) $index"
            }
        }
    } catch [System.Windows.Automation.ElementNotAvailableException] {}
}
