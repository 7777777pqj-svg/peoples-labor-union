$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime] | Out-Null
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml('<toast duration="short"><visual><binding template="ToastGeneric"><text>&#x6709;&#x65B0;&#x8D44;&#x6599;&#x9700;&#x6838;&#x5BF9;</text><text>&#x8BF7;&#x5728;&#x5B89;&#x5168;&#x65F6;&#x67E5;&#x770B;&#x52A9;&#x624B;&#x3002;</text></binding></visual><audio silent="true"/></toast>')
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id)
if ([string]$notifier.Setting -ne 'Enabled') {exit 3}
$toast = [Windows.UI.Notifications.ToastNotification]::new($doc)
$toast.ExpirationTime = [DateTimeOffset]::Now.AddMinutes(5)
$notifier.Show($toast)
